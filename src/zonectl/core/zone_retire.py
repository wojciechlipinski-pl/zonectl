"""Gates, report and configuration cleanup for retiring a zone from service."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from .git_history import GitHistoryError, LocalGitHistory
from .models import Zone
from .runner import CommandResult, run
from .zone_disable_transaction import (
    ZoneDisableError,
    ZoneDisableResult,
    ZoneDisableStep,
    ZoneDisableTransaction,
)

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


_SECTION = re.compile(r"\s*\[([^\]]+)\]")


def remove_zones_conf_section(text: str, name: str) -> tuple[str, str]:
    """Drop the [name] section (text edit, comments of other sections stay)."""
    kept: list[str] = []
    removed: list[str] = []
    block: list[str] | None = None
    for line in text.splitlines(keepends=True):
        header = _SECTION.match(line)
        if header is not None:
            if block is not None:
                _close_section(block, kept, removed)
                block = None
            if header.group(1).strip().rstrip(".").casefold() == name:
                block = []
        (block if block is not None else kept).append(line)
    if block is not None:
        _close_section(block, kept, removed)
    return "".join(kept), "".join(removed)


def _close_section(block: list[str], kept: list[str], removed: list[str]) -> None:
    """Move a removed block aside; comments trailing it belong to the next section."""
    end = len(block)
    while end > 1 and (
        not block[end - 1].strip() or block[end - 1].lstrip().startswith(("#", ";"))
    ):
        end -= 1
    tail = block[end:]
    first_comment = next((i for i, line in enumerate(tail) if line.strip()), len(tail))
    removed.extend(block[:end])
    kept.extend(tail[first_comment:])


def remove_group_entries(text: str, name: str) -> tuple[str, int]:
    """Drop every `- name` list item from groups.yaml; return the new text and count."""
    kept: list[str] = []
    count = 0
    for line in text.splitlines(keepends=True):
        item = line.strip()
        if item.startswith("- "):
            value = item[2:].split(" #")[0].strip().strip("'\"")
            if value.rstrip(".").casefold() == name:
                count += 1
                continue
        kept.append(line)
    return "".join(kept), count


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8") if path.is_file() else None
    except OSError:
        return None


def config_cleanup_notes(
    name: str, zones_conf: Path, groups_conf: Path, backup_directory: Path
) -> tuple[str, ...]:
    """Describe the configuration entries retire will remove (read-only)."""
    notes: list[str] = []
    text = _read(zones_conf)
    if text is not None and remove_zones_conf_section(text, name)[1]:
        notes.append(f"{zones_conf}: usunę sekcję [{name}]")
    text = _read(groups_conf)
    if text is not None and (count := remove_group_entries(text, name)[1]):
        notes.append(f"{groups_conf}: usunę wpisy w grupach: {count}")
    if notes:
        notes.append(f"kopie zapasowe plików konfiguracyjnych: {backup_directory}")
    return tuple(notes)


def cleanup_zone_config(
    name: str,
    *,
    zones_conf: Path,
    groups_conf: Path,
    backup_directory: Path,
) -> list[ZoneDisableStep]:
    """Remove the zone's leftover entries, keeping a backup of each edited file."""
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_directory / f"{stamp}-{name}"
    steps: list[ZoneDisableStep] = []
    removed: dict[str, object] = {"zone": name}
    for label, path, edit in (
        ("zones-conf", zones_conf, remove_zones_conf_section),
        ("groups-yaml", groups_conf, remove_group_entries),
    ):
        text = _read(path)
        if text is None:
            steps.append(ZoneDisableStep(label, True, f"Brak pliku {path}"))
            continue
        new_text, dropped = edit(text, name)
        if not dropped:
            steps.append(ZoneDisableStep(label, True, "Brak wpisu strefy"))
            continue
        try:
            target.mkdir(parents=True, exist_ok=True, mode=0o750)
            shutil.copy2(path, target / path.name)
            info = path.stat()
            ZoneDisableTransaction._atomic_write(
                path,
                new_text.encode("utf-8"),
                info.st_mode & 0o777,
                info.st_uid,
                info.st_gid,
            )
            removed[label] = dropped
            (target / "removed.json").write_text(
                json.dumps(removed, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError as exc:
            steps.append(ZoneDisableStep(label, False, f"{path}: {exc}"))
            continue
        steps.append(
            ZoneDisableStep(label, True, f"Wpis usunięty z {path}; kopia: {target}")
        )
    return steps


def build_retire_report(
    zone: Zone,
    *,
    zone_directory: Path,
    zones_conf: Path,
    groups_conf: Path,
    backup_directory: Path,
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
        notes.append(
            "dns2: usuń strefę z serwera wtórnego ręcznie (poza zasięgiem zctl)"
        )
    if zone.he:
        notes.append("he.net: usuń strefę w panelu usługodawcy (poza zasięgiem zctl)")
    notes.extend(config_cleanup_notes(name, zones_conf, groups_conf, backup_directory))
    notes.append(
        f"dalej (osobno): zctl zone quarantine {name} --reason ..., potem "
        f"zctl zone dnssec-cleanup {name} --reason ..., na końcu purge"
    )
    return ZoneRetireReport(name, tuple(checks), tuple(notes))


def retire_plan_lines(report: ZoneRetireReport) -> list[str]:
    """Format gates and notes for display (CLI-independent, used by the TUI)."""
    return [
        *(
            f"[{'OK' if check.ok else 'BLOKADA'}] {check.name}: {check.message}"
            for check in report.checks
        ),
        "",
        *(f"- {note}" for note in report.notes),
    ]


@dataclass(frozen=True, slots=True)
class RetirePaths:
    """Filesystem locations used by one retire run (CLI and TUI share them)."""

    zone_directory: Path = Path("/var/lib/bind/Primary")
    managed_config: Path = Path("/etc/bind/zonectl-zones.conf")
    managed_zone_directory: Path = Path("/etc/bind/zonectl-zones.d")
    disabled_root: Path = Path("/var/lib/zonectl/disabled-zones")
    root_config: Path = Path("/etc/bind/named.conf")
    manifest_directory: Path = Path("/var/backups/zonectl-zone-disable/manifests")
    backup_directory: Path = Path("/var/backups/zonectl-zone-retire")
    zones_conf: Path = Path("/etc/zonectl/zones.conf")
    groups_conf: Path = Path("/etc/zonectl/groups.yaml")


def execute_retire(
    zone: Zone,
    *,
    reason: str,
    commit: bool,
    paths: RetirePaths,
    history: LocalGitHistory | None = None,
) -> ZoneDisableResult:
    """Run snapshot, disable and config cleanup; gates are the caller's job."""
    name = zone.name.rstrip(".").casefold()
    plan = ZoneDisableTransaction.plan(
        name,
        zone_file=paths.zone_directory / name,
        declaration_file=paths.managed_zone_directory / f"{name}.conf",
        managed_index=paths.managed_config,
        root_config=paths.root_config,
        disabled_root=paths.disabled_root,
        reason=reason,
    )
    before: list[ZoneDisableStep] = []
    if commit and history is not None and zone.file is not None:
        try:
            snapshot = history.snapshot(
                zone.name,
                zone.file,
                profile=zone.health_profile,
                commit=True,
            )
        except (GitHistoryError, OSError) as exc:
            raise ZoneDisableError(f"snapshot Git strefy: {exc}") from exc
        before.append(
            ZoneDisableStep(
                "git-history",
                True,
                f"Snapshot strefy: {snapshot.commit or 'bez zmian'}",
            )
        )
    result = ZoneDisableTransaction(paths.manifest_directory).apply(plan, commit=commit)
    result.steps[:0] = before
    if result.status == "DISABLED":
        result.steps.extend(
            cleanup_zone_config(
                name,
                zones_conf=paths.zones_conf,
                groups_conf=paths.groups_conf,
                backup_directory=paths.backup_directory,
            )
        )
    return result
