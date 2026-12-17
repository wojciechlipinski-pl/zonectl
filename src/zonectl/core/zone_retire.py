"""Read-only gates and report for retiring a zone from service."""

from __future__ import annotations

import configparser
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from .config import load_groups_yaml
from .models import Zone
from .runner import CommandResult, run

CommandRunner = Callable[[list[str], int], CommandResult]

_MAX_PARENT_SERVERS = 6


@dataclass(frozen=True, slots=True)
class RetireCheck:
    """One gate that must pass before a zone may be retired."""

    name: str
    ok: bool
    message: str


@dataclass(frozen=True, slots=True)
class ZoneRetireReport:
    """Gates plus the follow-up work that ZoneCTL leaves to the operator."""

    zone: str
    checks: tuple[RetireCheck, ...]
    notes: tuple[str, ...]

    @property
    def blocked(self) -> bool:
        """Return whether any gate failed."""
        return any(not check.ok for check in self.checks)

    def to_dict(self) -> dict[str, object]:
        """Return a JSON-serialisable view of the report."""
        payload = asdict(self)
        payload["blocked"] = self.blocked
        return payload


def parent_delegation_check(zone: str, runner: CommandRunner = run) -> RetireCheck:
    """Fail closed unless every parent server confirms there is no delegation."""
    name = "delegacja-rodzica"
    labels = zone.split(".")
    parent = ""
    servers: list[str] = []
    for index in range(1, len(labels)):
        parent = ".".join(labels[index:])
        found = runner(["dig", "+short", "NS", parent, "+time=3", "+tries=1"], 10)
        servers = [
            line.strip()
            for line in found.stdout.splitlines()
            if line.strip() and not line.startswith(";")
        ]
        if found.returncode == 0 and servers:
            break
    else:
        return RetireCheck(name, False, "Nie ustalono serwerów strefy nadrzędnej")

    delegated: list[str] = []
    unknown: list[str] = []
    for server in sorted(servers)[:_MAX_PARENT_SERVERS]:
        answer = runner(
            [
                "dig",
                f"@{server}",
                zone,
                "NS",
                "+norec",
                "+noall",
                "+comments",
                "+answer",
                "+authority",
                "+time=3",
                "+tries=1",
            ],
            10,
        )
        status = re.search(r"status: (\w+)", answer.stdout)
        if (
            answer.returncode != 0
            or status is None
            or status.group(1) not in {"NOERROR", "NXDOMAIN"}
        ):
            unknown.append(server)
            continue
        for line in answer.stdout.splitlines():
            parts = line.split()
            if (
                not line.startswith(";")
                and len(parts) >= 5
                and parts[0].rstrip(".").casefold() == zone
                and parts[3].upper() == "NS"
            ):
                delegated.append(server)
                break

    if delegated:
        return RetireCheck(
            name,
            False,
            f"Strefa {parent} nadal deleguje {zone} (serwery: "
            f"{', '.join(delegated)}); usuń delegację i DS u operatora",
        )
    if unknown:
        return RetireCheck(
            name,
            False,
            f"Nie potwierdzono braku delegacji w {parent} (serwery: "
            f"{', '.join(unknown)})",
        )
    return RetireCheck(
        name,
        True,
        f"Brak delegacji {zone} w {parent} (serwery: {len(servers[:_MAX_PARENT_SERVERS])})",
    )


def _leftover_notes(name: str, zones_conf: Path, groups_conf: Path) -> tuple[str, ...]:
    notes: list[str] = []
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(zones_conf, encoding="utf-8")
    except (configparser.Error, OSError):
        pass
    if any(section.rstrip(".").casefold() == name for section in parser.sections()):
        notes.append(f"{zones_conf}: sekcja [{name}] zostaje (nie wpływa na BIND)")
    try:
        _, mapping = load_groups_yaml(groups_conf)
    except (RuntimeError, OSError):
        mapping = {}
    if name in mapping:
        notes.append(
            f"{groups_conf}: wpis w grupie {mapping[name]} zostaje "
            "(zdejmij ręcznie przy purge)"
        )
    return tuple(notes)


def build_retire_report(
    zone: Zone,
    *,
    zone_directory: Path,
    zones_conf: Path,
    groups_conf: Path,
    runner: CommandRunner = run,
) -> ZoneRetireReport:
    """Collect gates and notes for retiring a zone without changing anything."""
    name = zone.name.rstrip(".").casefold()
    checks: list[RetireCheck] = []
    notes: list[str] = []

    if zone.health_profile.casefold() == "rpz":
        checks.append(
            RetireCheck("typ-strefy", False, "Automatyczna strefa RPZ nie podlega temu")
        )
    else:
        checks.append(parent_delegation_check(name, runner))

    if zone.dnssec_policy or zone.inline_signing:
        artifacts = sorted(path.name for path in zone_directory.glob(f"{name}.*"))
        if zone.key_directory is not None:
            artifacts += sorted(
                str(path) for path in zone.key_directory.glob(f"K{name}.+*")
            )
        notes.append(
            f"DNSSEC ({zone.dnssec_policy or 'inline-signing'}): rodzic nie deleguje "
            "strefy, więc nie jest potrzebna procedura wycofania DS; klucze i "
            f"artefakty podpisywania zostają na dysku: {', '.join(artifacts) or '-'}"
        )
    if zone.dns2:
        notes.append("dns2: usuń strefę z serwera wtórnego ręcznie")
    if zone.he:
        notes.append("he.net: usuń strefę w panelu usługodawcy")
    notes.extend(_leftover_notes(name, zones_conf, groups_conf))
    notes.append(
        f"dalej (osobno): zctl zone quarantine {name} --reason ..., na końcu purge"
    )
    return ZoneRetireReport(name, tuple(checks), tuple(notes))
