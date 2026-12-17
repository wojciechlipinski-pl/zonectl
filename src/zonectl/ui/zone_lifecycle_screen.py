"""TUI counterpart of `zctl zone disable/restore/quarantine/purge/inventory`."""

from __future__ import annotations

import curses
import json
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..core.models import Zone
from ..core.zone_disable_transaction import ZoneDisableError, ZoneDisableTransaction
from ..core.zone_dnssec_cleanup import (
    DnssecCleanupError,
    apply_dnssec_cleanup,
    plan_dnssec_cleanup,
)
from ..core.zone_inventory import InactiveZone, ZoneInventory
from ..core.zone_lifecycle import ZoneLifecycleError, ZoneLifecyclePlanner
from ..core.zone_quarantine import ZoneQuarantineError, ZoneQuarantineTransaction
from ..core.zone_quarantine_purge import (
    QuarantinePurgeError,
    QuarantinePurgeTransaction,
)
from ..core.zone_quarantine_restore import (
    QuarantineRestoreError,
    QuarantineRestoreTransaction,
)
from ..core.zone_quarantine_retention import QuarantineRetentionAuditor
from ..core.zone_restore_transaction import ZoneRestoreError, ZoneRestoreTransaction
from .dialogs import CursesDialogs

if TYPE_CHECKING:
    from .curses_app import CursesApp

LIFECYCLE_ERRORS = (
    ZoneDisableError,
    ZoneRestoreError,
    ZoneQuarantineError,
    QuarantineRestoreError,
    QuarantinePurgeError,
    ZoneLifecycleError,
    DnssecCleanupError,
    ValueError,
    OSError,
    json.JSONDecodeError,
)


@dataclass(frozen=True, slots=True)
class LifecyclePaths:
    """Same defaults as the `zctl zone ...` commands."""

    zone_directory: Path = Path("/var/lib/bind/Primary")
    managed_config: Path = Path("/etc/bind/zonectl-zones.conf")
    managed_zone_directory: Path = Path("/etc/bind/zonectl-zones.d")
    disabled_root: Path = Path("/var/lib/zonectl/disabled-zones")
    quarantine_root: Path = Path("/var/lib/zonectl/quarantine")
    root_config: Path = Path("/etc/bind/named.conf")
    disable_manifests: Path = Path("/var/backups/zonectl-zone-disable/manifests")
    restore_manifests: Path = Path("/var/backups/zonectl-zone-restore/manifests")
    purge_audit: Path = Path("/var/backups/zonectl-quarantine-purge/manifests")
    purge_staging: Path = Path("/var/lib/zonectl/purge-staging")
    key_directory: Path = Path("/var/lib/bind/keys")
    cleanup_backup: Path = Path("/var/backups/zonectl-dnssec-cleanup")
    retention_days: int = 90


def result_lines(result: Any) -> list[str]:
    """Format any lifecycle transaction result like the CLI does."""
    lines = [f"Status: {result.status}"]
    for label, attribute in (("Commit", "committed"), ("Rollback", "rolled_back")):
        value = getattr(result, attribute, None)
        if value is not None:
            lines.append(f"{label}: {'TAK' if value else 'NIE'}")
    lines.append("")
    lines.extend(
        f"[{'OK' if step.ok else 'BŁĄD'}] {step.name}: {step.message}"
        for step in result.steps
    )
    return lines


def safety_lines(zones: list[Zone]) -> list[str]:
    """Lifecycle safety profile per zone (same data as `zctl zone safety`)."""
    lines = [
        f"{'STREFA':<32} {'PROFIL':<14} {'DNSSEC-POLICY':<16} CYKL ŻYCIA / WYCOFANIE"
    ]
    for zone in zones:
        rpz = zone.health_profile.casefold() == "rpz"
        signed = bool(zone.dnssec_policy or zone.inline_signing)
        lines.append(
            f"{zone.name:<32} {zone.health_profile:<14} "
            f"{(zone.dnssec_policy or '-'):<16} "
            f"{'BLOKADA' if rpz or signed else 'DOZWOLONY'} / "
            f"{'BLOKADA' if rpz else 'DOZWOLONY'}"
        )
    return lines


class ZoneLifecycleScreen:
    """Disabled and quarantined zones with the operations CLI offers for them."""

    def __init__(self, app: CursesApp, paths: LifecyclePaths | None = None) -> None:
        self.app = app
        self.paths = paths or LifecyclePaths()

    # --- helpers -----------------------------------------------------------

    def _records(self) -> list[InactiveZone]:
        return ZoneInventory(
            disabled_root=self.paths.disabled_root,
            quarantine_root=self.paths.quarantine_root,
            disable_manifest_directory=self.paths.disable_manifests,
        ).records()

    def _blocked(self, win: curses.window) -> bool:
        if self.app.read_only:
            self.app._message_view(
                win,
                title="Tryb tylko do odczytu",
                lines=["Operacje cyklu życia stref są zablokowane."],
                error=True,
            )
            return True
        return False

    def _ask(self, win: curses.window, prompt: str) -> str:
        return (CursesDialogs.text_input(win, prompt, initial="") or "").strip()

    def _confirm_name(self, win: curses.window, zone: str, action: str) -> bool:
        typed = self._ask(win, f" Wpisz pełną nazwę strefy, aby {action}: ")
        if typed.rstrip(".").casefold() != zone:
            self.app._message_view(
                win,
                title="Operacja anulowana",
                lines=["Potwierdzenie nie odpowiada nazwie strefy."],
            )
            return False
        return True

    def _show_result(
        self, win: curses.window, title: str, result: Any, success: str
    ) -> bool:
        ok = result.status == success and all(step.ok for step in result.steps)
        self.app._message_view(
            win, title=title, lines=result_lines(result), error=not ok
        )
        return ok

    def _run(self, win: curses.window, title: str, label: str, operation: Any) -> Any:
        return self.app._run_with_wait_indicator(
            win, title=title, label=label, operation=operation
        )

    def _error(self, win: curses.window, title: str, exc: Exception) -> None:
        self.app._message_view(win, title=title, lines=[f"BŁĄD: {exc}"], error=True)

    # --- operations on an active zone (main screen) -------------------------

    def disable_zone(self, win: curses.window, zone: Zone) -> None:
        """Reversible disable of one active zone (`zctl zone disable`)."""
        if self._blocked(win):
            return
        title = f"Wyłączenie strefy: {zone.name}"
        try:
            ZoneLifecyclePlanner.ensure_lifecycle_allowed(zone.name, [zone], "disable")
        except ZoneLifecycleError as exc:
            self._error(win, title, exc)
            return
        reason = self._ask(win, f" Przyczyna wyłączenia strefy {zone.name}: ")
        if not reason:
            return
        name = zone.name.rstrip(".").casefold()
        try:
            plan = ZoneDisableTransaction.plan(
                name,
                zone_file=self.paths.zone_directory / name,
                declaration_file=self.paths.managed_zone_directory / f"{name}.conf",
                managed_index=self.paths.managed_config,
                root_config=self.paths.root_config,
                disabled_root=self.paths.disabled_root,
                reason=reason,
            )
            engine = ZoneDisableTransaction(self.paths.disable_manifests)
            dry_run = engine.apply(plan, commit=False)
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        self._show_result(win, f"{title} (dry-run)", dry_run, "DRY-RUN")
        if not CursesDialogs.confirm(
            win, f"Wyłączyć {zone.name}? (odwracalne przez Przywróć)"
        ):
            return
        try:
            result = self._run(
                win,
                title,
                "Archiwizacja deklaracji i przeładowanie BIND",
                lambda: engine.apply(plan, commit=True),
            )
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        if self._show_result(win, title, result, "DISABLED"):
            self.app.all_zones = [z for z in self.app.all_zones if z is not zone]
            self.app._rebuild_rows()

    # --- the lifecycle screen ------------------------------------------------

    def run(self, win: curses.window) -> None:
        """Browse disabled/quarantined zones and run operations on them."""
        selected = 0
        while True:
            try:
                records = self._records()
            except OSError as exc:
                self._error(win, "Cykl życia stref", exc)
                return
            selected = min(selected, max(0, len(records) - 1))
            self._draw(win, records, selected)
            win.timeout(-1)
            key = win.getch()
            if key in (ord("q"), 27, curses.KEY_F10):
                return
            if key in (curses.KEY_DOWN, ord("j")) and selected + 1 < len(records):
                selected += 1
            elif key in (curses.KEY_UP, ord("k")) and selected > 0:
                selected -= 1
            elif key == ord("t"):
                self.retention_report(win)
            elif key == ord("s"):
                self.app._message_view(
                    win,
                    title="Bezpieczeństwo cyklu życia stref",
                    lines=safety_lines(self.app.all_zones),
                )
            elif records:
                self._operate(win, records[selected], key)

    def _operate(self, win: curses.window, record: InactiveZone, key: int) -> None:
        if record.state == "DISABLED" and key in (ord("r"), ord("R")):
            self.restore_zone(win, record)
        elif record.state == "DISABLED" and key in (ord("n"), ord("N")):
            self.quarantine_zone(win, record)
        elif record.state == "QUARANTINED" and key in (ord("o"), ord("O")):
            self.restore_quarantined(win, record)
        elif record.state == "QUARANTINED" and key in (ord("p"), ord("P")):
            self.purge_package(win, record)
        elif record.state == "QUARANTINED" and key in (ord("c"), ord("C")):
            self.cleanup_dnssec(win, record)

    def _draw(
        self, win: curses.window, records: list[InactiveZone], selected: int
    ) -> None:
        win.erase()
        height, width = win.getmaxyx()
        win.addnstr(
            0,
            0,
            " Cykl życia stref — wyłączone i kwarantanna ".ljust(width),
            width - 1,
            curses.A_REVERSE | curses.A_BOLD,
        )
        header = curses.color_pair(4) | curses.A_BOLD
        win.addnstr(
            2,
            1,
            f"{'Stan':<13}{'Strefa':<32}{'Data':<27}Operator   Przyczyna",
            width - 2,
            header,
        )
        win.hline(3, 0, curses.ACS_HLINE, width)
        if not records:
            win.addnstr(5, 2, "Brak wyłączonych i skarantannowanych stref.", width - 3)
        rows = max(1, height - 11)
        top = max(0, selected - rows + 1)
        for row, record in enumerate(records[top : top + rows]):
            state_color = curses.color_pair(2 if record.state == "DISABLED" else 4)
            attr = curses.A_REVERSE if top + row == selected else 0
            y = 4 + row
            win.addnstr(y, 0, " " * width, width - 1, attr)
            win.addnstr(y, 1, f"{record.state:<13}", 13, attr or state_color)
            rest = (
                f"{record.zone:<32}{record.timestamp[:25]:<27}"
                f"{record.operator:<11}{record.reason}"
            )
            win.addnstr(y, 14, rest, max(0, width - 15), attr)
        win.hline(height - 6, 0, curses.ACS_HLINE, width)
        win.addnstr(height - 5, 1, "Szczegóły", width - 2, header)
        actions: tuple[tuple[str, str], ...] = (
            ("t", "Retencja"),
            ("s", "Bezpieczeństwo"),
        )
        if records:
            chosen = records[selected]
            win.addnstr(
                height - 4, 2, f"Transakcja:  {chosen.transaction_id}", width - 3
            )
            win.addnstr(height - 3, 2, f"Lokalizacja: {chosen.location}", width - 3)
            actions = (
                (("r", "Przywróć"), ("n", "Kwarantanna"))
                if chosen.state == "DISABLED"
                else (("o", "Odtwórz"), ("p", "Usuń trwale"), ("c", "Klucze DNSSEC"))
            ) + actions
        self.app._draw_main_footer(
            win, height - 1, width, actions + (("q/F10", "Powrót"),)
        )
        win.refresh()

    def retention_report(self, win: curses.window) -> None:
        """Read-only retention plan (`zctl zone quarantine-retention`)."""
        try:
            records = QuarantineRetentionAuditor(
                quarantine_root=self.paths.quarantine_root,
                retention_days=self.paths.retention_days,
            ).records()
        except LIFECYCLE_ERRORS as exc:
            self._error(win, "Retencja kwarantanny", exc)
            return
        lines = [
            f"{r.state:<12} {r.zone:<30} wiek: {r.age_days if r.age_days is not None else '?'} dni "
            f"(retencja {r.retention_days}) — {r.reason}"
            for r in records
        ] or ["Brak pakietów kwarantanny."]
        self.app._message_view(win, title="Retencja kwarantanny", lines=lines)

    # --- operations on inventory records ------------------------------------

    def restore_zone(self, win: curses.window, record: InactiveZone) -> None:
        """Re-activate a disabled zone (`zctl zone restore`)."""
        if self._blocked(win):
            return
        name = record.zone
        title = f"Przywrócenie strefy: {name}"
        try:
            plan = ZoneRestoreTransaction.plan(
                name,
                zone_file=self.paths.zone_directory / name,
                declaration_file=self.paths.managed_zone_directory / f"{name}.conf",
                managed_index=self.paths.managed_config,
                disabled_root=self.paths.disabled_root,
                root_config=self.paths.root_config,
            )
            engine = ZoneRestoreTransaction(self.paths.restore_manifests)
            self._show_result(
                win, f"{title} (dry-run)", engine.apply(plan, commit=False), "DRY-RUN"
            )
            if not CursesDialogs.confirm(win, f"Przywrócić i aktywować {name}?"):
                return
            result = self._run(
                win,
                title,
                "Przywracanie deklaracji i przeładowanie BIND",
                lambda: engine.apply(plan, commit=True),
            )
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        if self._show_result(win, title, result, "RESTORED"):
            self._add_active(name)

    def quarantine_zone(self, win: curses.window, record: InactiveZone) -> None:
        """Package a disabled zone (`zctl zone quarantine`)."""
        if self._blocked(win):
            return
        name = record.zone
        title = f"Kwarantanna strefy: {name}"
        reason = self._ask(win, f" Przyczyna kwarantanny strefy {name}: ")
        if not reason:
            return
        try:
            plan = ZoneQuarantineTransaction.plan(
                name,
                zone_file=self.paths.zone_directory / name,
                archived_declaration=self.paths.disabled_root / name / f"{name}.conf",
                active_declaration=self.paths.managed_zone_directory / f"{name}.conf",
                managed_index=self.paths.managed_config,
                quarantine_root=self.paths.quarantine_root,
                reason=reason,
            )
            engine = ZoneQuarantineTransaction()
            self._show_result(
                win, f"{title} (dry-run)", engine.apply(plan, commit=False), "DRY-RUN"
            )
            if not self._confirm_name(win, name, "przenieść do kwarantanny"):
                return
            result = self._run(
                win,
                title,
                "Budowa i weryfikacja pakietu kwarantanny",
                lambda: engine.apply(plan, commit=True, confirmation=name),
            )
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        self._show_result(win, title, result, "QUARANTINED")

    def cleanup_dnssec(self, win: curses.window, record: InactiveZone) -> None:
        """Delete leftover DNSSEC files of a quarantined zone (`zone dnssec-cleanup`)."""
        if self._blocked(win):
            return
        name = record.zone
        title = f"Artefakty DNSSEC: {name}"
        reason = self._ask(win, f" Przyczyna usunięcia artefaktów DNSSEC {name}: ")
        if not reason:
            return
        try:
            plan = self._run(
                win,
                title,
                "Kontrola delegacji w strefie nadrzędnej",
                lambda: plan_dnssec_cleanup(
                    name,
                    zone_directory=self.paths.zone_directory,
                    key_directory=self.paths.key_directory,
                    quarantine_root=self.paths.quarantine_root,
                    active_zones=[z.name for z in self.app.all_zones],
                ),
            )
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        self.app._message_view(
            win,
            title=f"Plan: {title}",
            lines=[
                *(
                    f"[{'OK' if c.ok else 'BLOKADA'}] {c.name}: {c.message}"
                    for c in plan.checks
                ),
                "",
                "Pliki do usunięcia (kopia w katalogu tylko dla roota):",
                *(f"- {item}" for item in plan.files),
                *(["", "Brak plików do usunięcia."] if not plan.files else []),
            ],
            error=plan.blocked,
        )
        if plan.blocked or not self._confirm_name(win, name, "usunąć klucze DNSSEC"):
            return
        if not CursesDialogs.confirm(
            win, f"Usunąć {len(plan.files)} plików DNSSEC strefy {name}?"
        ):
            return
        try:
            result = self._run(
                win,
                title,
                "Kopia zapasowa i usunięcie artefaktów",
                lambda: apply_dnssec_cleanup(
                    plan,
                    reason=reason,
                    commit=True,
                    confirmation=name,
                    backup_directory=self.paths.cleanup_backup,
                ),
            )
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        self._show_result(win, title, result, "CLEANED")

    def restore_quarantined(self, win: curses.window, record: InactiveZone) -> None:
        """Restore from a chosen package (`zctl zone quarantine-restore`)."""
        if self._blocked(win):
            return
        name = record.zone
        title = f"Odtworzenie z kwarantanny: {name}"
        try:
            plan = QuarantineRestoreTransaction.plan(
                name,
                package_directory=Path(record.location),
                zone_file=self.paths.zone_directory / name,
                active_declaration=self.paths.managed_zone_directory / f"{name}.conf",
                managed_index=self.paths.managed_config,
                root_config=self.paths.root_config,
            )
            engine = QuarantineRestoreTransaction()
            self._show_result(
                win, f"{title} (dry-run)", engine.apply(plan, commit=False), "DRY-RUN"
            )
            if not CursesDialogs.confirm(
                win, f"Odtworzyć {name} z pakietu {Path(record.location).name}?"
            ):
                return
            result = self._run(
                win,
                title,
                "Weryfikacja pakietu, odtworzenie i aktywacja",
                lambda: engine.apply(plan, commit=True),
            )
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        if self._show_result(win, title, result, "RESTORED"):
            self._add_active(name)

    def purge_package(self, win: curses.window, record: InactiveZone) -> None:
        """Permanently remove one package (`zctl zone quarantine-purge`)."""
        if self._blocked(win):
            return
        name = record.zone
        package = Path(record.location)
        title = f"Trwałe usunięcie pakietu: {name}"
        engine = QuarantinePurgeTransaction(
            quarantine_root=self.paths.quarantine_root,
            audit_directory=self.paths.purge_audit,
            staging_root=self.paths.purge_staging,
            retention_days=self.paths.retention_days,
        )
        reason = self._ask(win, f" Przyczyna trwałego usunięcia pakietu {name}: ")
        if not reason:
            return
        try:
            plan = engine.plan(name, package, reason=reason)
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        self.app._message_view(
            win,
            title=f"Plan: {title}",
            lines=[
                f"Strefa:   {plan.zone}",
                f"Pakiet:   {plan.package}",
                f"Wiek:     {plan.age_days} dni (retencja {plan.retention_days})",
                "",
                "Usunięcie jest NIEODWRACALNE.",
            ],
        )
        if not self._confirm_name(win, name, "usunąć pakiet trwale"):
            return
        package_id = self._ask(win, " Wpisz identyfikator pakietu: ")
        if not CursesDialogs.confirm(win, f"Trwale usunąć pakiet {plan.package_id}?"):
            return
        try:
            result = self._run(
                win,
                title,
                "Weryfikacja i trwałe usunięcie pakietu",
                lambda: engine.apply(
                    plan,
                    commit=True,
                    confirmation=name,
                    package_confirmation=package_id,
                ),
            )
        except LIFECYCLE_ERRORS as exc:
            self._error(win, title, exc)
            return
        self._show_result(win, title, result, "PURGED")

    def _add_active(self, name: str) -> None:
        """Show a just-restored zone in the main list without a full rescan."""
        if all(z.name.rstrip(".").casefold() != name for z in self.app.all_zones):
            self.app.all_zones.append(
                Zone(name=name, file=self.paths.zone_directory / name)
            )
            self.app._rebuild_rows(keep_zone=name)
