"""Remove leftover DNSSEC signing artefacts of a retired, quarantined zone."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable

from .zone_disable_transaction import ZoneDisableStep
from .zone_retire import CommandRunner, RetireCheck, parent_delegation_check
from .runner import run

ZONE_ARTIFACT_SUFFIXES = (".jbk", ".jnl", ".signed", ".signed.jnl", ".signed.jbk")
_NAME = re.compile(r"^[a-z0-9_]([a-z0-9_.-]*[a-z0-9_])?$")


class DnssecCleanupError(RuntimeError):
    """Raised when the cleanup cannot be planned safely."""


@dataclass(frozen=True, slots=True)
class DnssecCleanupPlan:
    """Gates and the exact files that a cleanup would back up and delete."""

    zone: str
    files: tuple[Path, ...]
    checks: tuple[RetireCheck, ...]

    @property
    def blocked(self) -> bool:
        """Whether any gate failed or there is nothing to remove."""
        return not self.files or any(not check.ok for check in self.checks)


@dataclass(slots=True)
class DnssecCleanupResult:
    """Outcome of a cleanup attempt."""

    transaction_id: str
    zone: str
    status: str
    committed: bool = False
    rolled_back: bool = False
    backup: str | None = None
    steps: list[ZoneDisableStep] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """True when every recorded step succeeded."""
        return all(step.ok for step in self.steps)


def plan_dnssec_cleanup(
    zone: str,
    *,
    zone_directory: Path,
    key_directory: Path,
    quarantine_root: Path,
    active_zones: Iterable[str],
    runner: CommandRunner = run,
) -> DnssecCleanupPlan:
    """Read-only plan: the zone must be quarantined, inactive and undelegated."""
    name = zone.strip().rstrip(".").casefold()
    if not _NAME.match(name) or ".." in name:
        raise DnssecCleanupError(f"nieprawidłowa nazwa strefy: {zone!r}")
    checks: list[RetireCheck] = []
    active = {item.rstrip(".").casefold() for item in active_zones}
    checks.append(
        RetireCheck(
            "strefa-nieaktywna",
            name not in active and not (zone_directory / name).exists(),
            "Strefa nie jest aktywna w BIND i nie ma pliku roboczego"
            if name not in active and not (zone_directory / name).exists()
            else "Strefa jest aktywna albo ma plik roboczy; najpierw wycofaj i "
            "skarantannuj",
        )
    )
    package_dir = quarantine_root / name
    quarantined = package_dir.is_dir() and any(
        item.is_dir() for item in package_dir.iterdir()
    )
    checks.append(
        RetireCheck(
            "kwarantanna",
            quarantined,
            "Pakiet kwarantanny istnieje"
            if quarantined
            else "Brak pakietu kwarantanny; najpierw zctl zone quarantine",
        )
    )
    checks.append(parent_delegation_check(name, runner))
    return DnssecCleanupPlan(
        name, _artifact_files(name, zone_directory, key_directory), tuple(checks)
    )


def _artifact_files(
    name: str, zone_directory: Path, key_directory: Path
) -> tuple[Path, ...]:
    """Allow-listed regular files only; symlinks and directories are ignored."""
    files: list[Path] = [
        zone_directory / f"{name}{suffix}" for suffix in ZONE_ARTIFACT_SUFFIXES
    ]
    key_pattern = re.compile(
        rf"^K{re.escape(name)}\.\+\d{{3}}\+\d{{5}}\.(key|private|state)$"
    )
    if key_directory.is_dir():
        files += [
            item
            for item in sorted(key_directory.iterdir())
            if key_pattern.match(item.name)
        ]
    return tuple(item for item in files if item.is_file() and not item.is_symlink())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def apply_dnssec_cleanup(
    plan: DnssecCleanupPlan,
    *,
    reason: str,
    commit: bool,
    confirmation: str | None,
    backup_directory: Path,
) -> DnssecCleanupResult:
    """Back up every file (root-only), verify the copies, then delete originals."""
    stamp = datetime.now().astimezone().strftime("%Y%m%d-%H%M%S")
    result = DnssecCleanupResult(
        f"{stamp}-dnssec-cleanup-{plan.zone}", plan.zone, "BLOCKED"
    )
    if plan.blocked or not reason.strip():
        result.steps.append(
            ZoneDisableStep(
                "gates",
                False,
                "bramki nie są spełnione, brak plików albo brak przyczyny",
            )
        )
        return result
    if not commit:
        result.status = "DRY-RUN"
        result.steps.append(
            ZoneDisableStep("dry-run", True, f"Do usunięcia: {len(plan.files)} plików")
        )
        return result
    if (confirmation or "").strip().rstrip(".").casefold() != plan.zone:
        result.status = "CONFIRMATION-REQUIRED"
        result.steps.append(
            ZoneDisableStep(
                "zone-confirmation", False, "potwierdzenie strefy jest niezgodne"
            )
        )
        return result

    target = backup_directory / f"{stamp}-{plan.zone}"
    manifest: list[dict[str, object]] = []
    try:
        backup_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        target.mkdir(mode=0o700)
        for source in plan.files:
            copy = target / source.name
            shutil.copy2(source, copy)
            os.chmod(copy, 0o600)
            digest = _sha256(source)
            if _sha256(copy) != digest:
                raise OSError(f"kopia {source.name} nie zgadza się z oryginałem")
            manifest.append(
                {"name": source.name, "path": str(source), "sha256": digest}
            )
        (target / "manifest.json").write_text(
            json.dumps(
                {"zone": plan.zone, "reason": reason.strip(), "files": manifest},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        os.chmod(target / "manifest.json", 0o600)
    except OSError as exc:
        result.status = "FAILED"
        result.steps.append(ZoneDisableStep("backup", False, str(exc)))
        return result
    result.backup = str(target)
    result.steps.append(
        ZoneDisableStep("backup", True, f"{len(plan.files)} plików w {target}")
    )
    removed = 0
    for source in plan.files:
        try:
            source.unlink()
            removed += 1
        except OSError as exc:
            result.status = "FAILED"
            result.steps.append(ZoneDisableStep("delete", False, f"{source}: {exc}"))
            return result
    result.status = "CLEANED"
    result.committed = True
    result.steps.append(ZoneDisableStep("delete", True, f"Usunięto {removed} plików"))
    return result
