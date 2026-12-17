#!/usr/bin/env python3
"""Run an isolated ZoneCTL TUI suitable for public screenshots.

The demo deliberately exposes only the main read-only view.  All displayed
state is deterministic and held in memory; no system configuration, zone file,
network service or host-specific context is consulted.
"""

from __future__ import annotations

import curses
import time
from pathlib import Path

from zonectl.core.models import Health, Zone, ZoneStatus
from zonectl.core.audit_store import (
    AuditRecord,
    AuditResource,
    AuditRollback,
    Outcome,
    RecordKind,
    ResourceKind,
)
from zonectl.core.transaction import StepResult, TransactionResult
from zonectl.core.dnssec_policy_inventory import (
    DnssecPolicy,
    DnssecPolicyInventory,
    PolicyKey,
    PolicyTiming,
)
from zonectl.core.zone_parser import DNSRecord
from zonectl.core.zone_retire import RetireCheck, ZoneRetireReport, retire_plan_lines
from zonectl.ui.curses_app import CursesApp
from zonectl.ui.audit_view import AuditViewState
from zonectl.ui.dnssec_status_view import DnssecStatusView
from zonectl.ui.dnssec_policy_view import dnssec_policy_lines
from zonectl.ui.records.new_record import NewRecordDialog
from zonectl.ui.zone_lifecycle_screen import LifecyclePaths, ZoneLifecycleScreen
from zonectl.ui.zone_create_dialog import ZoneCreateDialog, ZoneCreateForm


DEMO_ZONES = [
    Zone("alpha.example.test", None, group="Examples", dnssec_policy="default"),
    Zone("bravo.example.test", None, group="Examples", dnssec_policy="default"),
    Zone("mail.demo.example", None, group="Services"),
    Zone("sample.invalid", None, group="Services", dnssec_policy="default"),
    Zone("2.0.192.in-addr.arpa", None, group="Reverse"),
]


class MemoryHealthProvider:
    """Return synthetic health without touching BIND or the network."""

    def quick_status(self, zone: Zone) -> ZoneStatus:
        """Build a stable status and briefly expose the real wait overlay."""
        time.sleep(0.35)
        warning = zone.name == "sample.invalid"
        return ZoneStatus(
            zone=zone,
            health=Health.WARN if warning else Health.PASS,
            local_serial="2026082701",
            dns2_serial="2026082701",
            dnssec=zone.dnssec_policy is not None,
            file_exists=True,
            message="Kontrola demonstracyjna"
            if not warning
            else "Przykładowe ostrzeżenie",
        )


class ScreenshotDemoApp(CursesApp):
    """Restricted main-screen renderer for isolated screenshot sessions."""

    def __init__(self) -> None:
        super().__init__(  # type: ignore[arg-type]
            DEMO_ZONES,
            MemoryHealthProvider(),
            ["Examples", "Services", "Reverse"],
        )

    def _main(self, stdscr: curses.window) -> None:
        curses.curs_set(0)
        stdscr.keypad(True)
        stdscr.timeout(150)
        self._init_colors()
        self._start_refresh()
        while not self.stop_event.is_set():
            self._consume_results()
            self._draw(stdscr)
            stdscr.timeout(150)
            key = stdscr.getch()
            if self.refresh_indicator is not None:
                continue
            if key in (ord("q"), 27, curses.KEY_F10):
                break
            if key == ord("r"):
                self._start_refresh(force=True)
            elif key == ord("a"):
                self._show_add_record(stdscr)
            elif key == ord("z"):
                self._show_create_zone(stdscr)
            elif key == ord("b"):
                self._show_bind_report(stdscr)
            elif key == ord("d"):
                self._show_dnssec_report(stdscr)
            elif key == ord("l"):
                self._show_record_list(stdscr)
            elif key == ord("c"):
                self._show_access_report(stdscr)
            elif key == ord("t"):
                self._show_transaction_result(stdscr)
            elif key == ord("x"):
                self._show_rollback_result(stdscr)
            elif key == ord("u"):
                self._show_audit_browser(stdscr)
            elif key == ord("p"):
                self._show_dnssec_policies(stdscr)
            elif key == ord("e"):
                self._show_dnssec_enable_plan(stdscr)
            elif key == ord("w"):
                self._show_retire_plan(stdscr)
            elif key == ord("y"):
                self._show_lifecycle_screen(stdscr)
        self.stop_event.set()

    def _show_lifecycle_screen(self, win: curses.window) -> None:
        """Open the production lifecycle screen over synthetic disabled zones."""
        root = Path("/tmp/zonectl-demo/lifecycle")
        for name in ("old.example.test", "retired.demo.example"):
            archive = root / "disabled" / name
            archive.mkdir(parents=True, exist_ok=True)
            (archive / f"{name}.conf").write_text(
                f'zone "{name}" {{ type master; }};\n'
            )
        paths = LifecyclePaths(
            disabled_root=root / "disabled",
            quarantine_root=root / "quarantine",
            disable_manifests=root / "manifests",
        )
        ZoneLifecycleScreen(self, paths).run(win)

    def _show_retire_plan(self, win: curses.window) -> None:
        """Show the production retire plan for a synthetic, delegation-free zone."""
        zone = DEMO_ZONES[3]
        report = ZoneRetireReport(
            zone.name,
            (
                RetireCheck(
                    "delegacja-rodzica",
                    True,
                    "Brak delegacji sample.invalid w invalid (serwery: 2)",
                ),
            ),
            (
                "DNSSEC (default): rodzic nie deleguje strefy, więc nie jest "
                "potrzebna procedura wycofania DS; klucze i artefakty podpisywania "
                "zostają na dysku: sample.invalid.signed, "
                "Ksample.invalid.+013+00001.key",
                "dns2: usuń strefę z serwera wtórnego ręcznie (poza zasięgiem zctl)",
                "/tmp/zonectl-demo/zones.conf: usunę sekcję [sample.invalid]",
                "/tmp/zonectl-demo/groups.yaml: usunę wpisy w grupach: 1",
                "kopie zapasowe plików konfiguracyjnych: /tmp/zonectl-demo/zone-retire",
                "dalej (osobno): zctl zone quarantine sample.invalid --reason ..., "
                "na końcu purge",
            ),
        )
        self._message_view(
            win,
            title=f"Plan wycofania: {zone.name}",
            lines=retire_plan_lines(report),
        )

    def _show_bind_report(self, win: curses.window) -> None:
        self._message_view(
            win,
            title="Środowisko BIND — demonstracja",
            lines=[
                "WYKRYTE ŚRODOWISKO",
                "Konfiguracja        /tmp/zonectl-demo/named.conf",
                "Pliki konfiguracji  8",
                "Strefy              5",
                "Strefy DNSSEC       3",
                "",
                "KLASYFIKACJA",
                "MANAGED             5  demonstracyjne strefy ZoneCTL",
                "LEGACY              0",
                "EXTERNAL            0",
                "RPZ                 0",
                "",
                "Wynik: raport syntetyczny — niczego nie zmieniono",
            ],
        )

    def _show_dnssec_report(self, win: curses.window) -> None:
        view = DnssecStatusView(
            zone="alpha.example.test",
            stage="ACTIVE",
            title="łańcuch zaufania DNSSEC jest aktywny",
            lines=(
                "Status raportu       PASS",
                "dnssec-policy        default",
                "inline-signing       TAK",
                "Podpisywanie BIND    TAK",
                "",
                "STAN KASP",
                "- goal:           omnipresent",
                "- dnskey:         omnipresent",
                "- ds:             omnipresent",
                "- zone rrsig:     omnipresent",
                "- key rrsig:      omnipresent",
                "",
                "DS DO PUBLIKACJI U REJESTRATORA",
                "  12345 13 2 " + "A1" * 32,
                "",
                "DS PUBLICZNY",
                "  12345 13 2 " + "A1" * 32,
                "",
                "KONTROLA DELEGACJI: PASS",
                "Resolvery:",
                "  [MATCH] 192.0.2.53 — DS jest zgodny",
                "Serwery autorytatywne:",
                "  [MATCH] ns1.example.test — DNSKEY i RRSIG są zgodne",
                "",
                "Postęp              4/4 warunków gotowych",
                "Następny krok        Monitoruj DNSSEC",
                "Publikacja DS        DOZWOLONA",
            ),
            publication_allowed=True,
            operation="WITHDRAWAL",
            operation_label="wycofanie",
        )
        win.erase()
        height, width = win.getmaxyx()
        win.addnstr(
            0,
            0,
            " DNSSEC: alpha.example.test ".ljust(width),
            width - 1,
            curses.A_REVERSE | curses.A_BOLD,
        )
        self._draw_dnssec_status_48(win, DEMO_ZONES[0], view, None, view.stage)
        win.addnstr(
            height - 1,
            0,
            " q/Esc/F10 Powrót ".ljust(width),
            width - 1,
            curses.A_REVERSE,
        )
        win.refresh()
        while win.getch() not in (ord("q"), ord("Q"), 27, curses.KEY_F10):
            pass

    def _show_dnssec_policies(self, win: curses.window) -> None:
        policy = DnssecPolicy(
            name="modern-example",
            built_in=False,
            keys=(PolicyKey("CSK", "ED25519", "P1Y"),),
            inline_signing=True,
            nsec3=False,
            nsec3_iterations=None,
            nsec3_optout=None,
            timing=PolicyTiming(
                dnskey_ttl="1h",
                parent_ds_ttl="1d",
                publish_safety="PT1H",
                retire_safety="PT1H",
                zone_propagation_delay="5m",
                parent_propagation_delay="2h",
                signatures_refresh="5d",
                signatures_validity="14d",
                signatures_validity_dnskey="14d",
                max_zone_ttl="1d",
            ),
            cds_digest_types=("SHA-256",),
            cdnskey=True,
            offline_ksk=False,
            status="PASS",
            warnings=(),
            zones=("alpha.example.test",),
        )
        inventory = DnssecPolicyInventory(
            Path("/tmp/zonectl-demo/named.conf"), (policy,), ()
        )
        self._message_view(
            win,
            title="Polityki DNSSEC/KASP — demonstracja",
            lines=dnssec_policy_lines(inventory, zone_name="alpha.example.test"),
        )

    def _show_dnssec_enable_plan(self, win: curses.window) -> None:
        """Show the 4.16 policy-selection plan using synthetic facts only."""

        self._message_view(
            win,
            title="Plan włączenia DNSSEC 4.16 — demonstracja",
            lines=[
                "STREFA I WYBÓR",
                "Strefa               alpha.example.test",
                "Polityka             modern-example",
                "Bezpieczeństwo       PASS",
                "Zgodność BIND        COMPATIBLE",
                "Walidacja kandydata  PASS (syntetyczna)",
                "",
                "KLUCZE I ROLLOVER",
                "Model                CSK",
                "Algorytm             ED25519",
                "Rollover             CSK: lifetime=P1Y",
                "DNSKEY TTL           1h",
                "Parent DS TTL        1d",
                "Publish safety       PT1H",
                "",
                "DS: oblicz SHA-256 po publikacji DNSKEY i przekaż ręcznie",
                "do rejestratora. ZoneCTL nie zmienia delegacji ani DS.",
                "",
                "Wynik: DRY-RUN — niczego nie zmieniono",
            ],
        )

    def _show_record_list(self, win: curses.window) -> None:
        self._message_view(
            win,
            title="Rekordy DNS: alpha.example.test",
            lines=[
                "NAZWA                 TYP    TTL    WARTOŚĆ",
                "@                     A      3600   192.0.2.10",
                "@                     AAAA   3600   2001:db8::10",
                "@                     MX     3600   10 mail.demo.example.",
                "@                     NS     3600   ns1.example.test.",
                "@                     NS     3600   ns2.example.test.",
                "www                   CNAME  3600   alpha.example.test.",
                '_service              TXT    3600   "synthetic fixture"',
                "",
                "Status: BEZ ZMIAN — dane wyłącznie demonstracyjne",
            ],
        )

    def _show_access_report(self, win: curses.window) -> None:
        self._message_view(
            win,
            title="ACL i secondary — demonstracja",
            lines=[
                "KONTROLA DOSTĘPU BIND",
                "ACL trusted-dns       PASS   192.0.2.0/24; 2001:db8::/32",
                "ACL transfer-partners PASS   198.51.100.53; 2001:db8:1::53",
                "",
                "PARY SECONDARY",
                "edge-eu      PASS  notify=192.0.2.53 transfer=192.0.2.53",
                "edge-backup  PASS  notify=198.51.100.53 transfer=198.51.100.53",
                "",
                "PRZYPISANIE STREFY",
                "alpha.example.test  edge-eu, edge-backup",
                "",
                "Wynik: PASS — konfiguracja wyłącznie demonstracyjna",
            ],
        )

    def _show_transaction_result(self, win: curses.window) -> None:
        self._transaction_result_view(
            win,
            TransactionResult(
                transaction_id="demo-transaction-001",
                zone="alpha.example.test",
                committed=True,
                status="COMMITTED",
                backup="/tmp/zonectl-demo/backups/alpha.example.test",
                steps=[
                    StepResult("named-checkzone", True, "Kandydat poprawny"),
                    StepResult("backup", True, "Utworzono chroniony backup"),
                    StepResult("atomic-install", True, "Zainstalowano atomowo"),
                    StepResult("rndc-reload", True, "Strefa przeładowana"),
                    StepResult("serial-check", True, "Załadowano oczekiwany SOA"),
                ],
            ),
        )

    def _show_rollback_result(self, win: curses.window) -> None:
        self._transaction_result_view(
            win,
            TransactionResult(
                transaction_id="demo-rollback-001",
                zone="alpha.example.test",
                committed=True,
                status="ROLLED-BACK",
                rolled_back=True,
                backup="/tmp/zonectl-demo/backups/alpha.example.test",
                steps=[
                    StepResult("named-checkzone", True, "Kandydat poprawny"),
                    StepResult("backup", True, "Utworzono chroniony backup"),
                    StepResult(
                        "activation-check",
                        False,
                        "Kontrolowana awaria demonstracyjna",
                    ),
                    StepResult("rollback", True, "Przywrócono poprzedni plik"),
                    StepResult("rndc-reload", True, "Poprzednia strefa aktywna"),
                ],
            ),
        )

    def _show_audit_browser(self, win: curses.window) -> None:
        records = (
            self._audit_record(
                "11111111-1111-4111-8111-111111111111",
                "demo-transaction-003",
                "2026-09-01T12:03:11Z",
                "zone.records.save",
                "alpha.example.test",
                Outcome.COMMITTED,
            ),
            self._audit_record(
                "22222222-2222-4222-8222-222222222222",
                "demo-transaction-002",
                "2026-09-01T11:42:07Z",
                "dnssec.enable",
                "bravo.example.test",
                Outcome.DRY_RUN,
            ),
            self._audit_record(
                "33333333-3333-4333-8333-333333333333",
                "demo-transaction-001",
                "2026-09-01T10:18:42Z",
                "zone.disable",
                "sample.invalid",
                Outcome.BLOCKED,
            ),
        )
        self._audit_browser_view(win, AuditViewState(records))

    @staticmethod
    def _audit_record(
        record_id: str,
        transaction_id: str,
        recorded_at: str,
        operation: str,
        zone: str,
        outcome: Outcome,
    ) -> AuditRecord:
        return AuditRecord(
            record_id=record_id,
            transaction_id=transaction_id,
            recorded_at=recorded_at,
            record_kind=RecordKind.RESULT,
            operation=operation,
            resource=AuditResource(ResourceKind.ZONE, zone),
            outcome=outcome,
            committed=outcome is Outcome.COMMITTED,
            rollback=AuditRollback(),
        )

    @staticmethod
    def _show_add_record(win: curses.window) -> None:
        zone = Zone("alpha.example.test", None, group="Examples")
        records = (
            DNSRecord(
                owner="alpha.example.test.",
                ttl=3600,
                rrclass="IN",
                rtype="SOA",
                rdata="ns1.example.test. hostmaster.example.test. 2026082701 3600 900 1209600 3600",
                raw="",
            ),
        )
        NewRecordDialog().create_record_dialog(win, zone, records)

    @staticmethod
    def _show_create_zone(win: curses.window) -> None:
        initial = ZoneCreateForm(
            name="new-zone.example.test",
            primary_ns="ns1.example.test.",
            admin="hostmaster.example.test.",
            nameservers="ns1.example.test., ns2.example.test.",
            ipv4="192.0.2.10",
            group="Examples",
        )
        ZoneCreateDialog().collect(
            win,
            primary_ns=initial.primary_ns,
            admin=initial.admin,
            nameservers=initial.nameservers,
            groups=("Examples", "Services", "Reverse"),
            initial=initial,
        )


def main() -> None:
    """Launch the isolated documentation renderer."""
    ScreenshotDemoApp().run()


if __name__ == "__main__":
    main()
