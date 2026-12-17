from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from zonectl.core.models import Zone
from zonectl.core.zone_inventory import InactiveZone
from zonectl.ui import zone_lifecycle_screen as screen
from zonectl.ui.dialogs import CursesDialogs
from zonectl.ui.zone_lifecycle_screen import (
    LifecyclePaths,
    ZoneLifecycleScreen,
    result_lines,
    safety_lines,
)


class StubApp:
    def __init__(self, zones=None, read_only=False):
        self.read_only = read_only
        self.all_zones = list(zones or [])
        self.messages: list[dict] = []

    def _message_view(self, win, **kw):
        self.messages.append(kw)

    def _run_with_wait_indicator(self, win, *, title, label, operation):
        return operation()

    def _rebuild_rows(self, keep_zone=None):
        pass


def result(status, ok=True, **kw):
    step = SimpleNamespace(name="krok", ok=ok, message="m")
    return SimpleNamespace(status=status, steps=[step], committed=True, **kw)


def record(state="DISABLED", zone="a.example.pl", location="/q/a.example.pl/pkg"):
    return InactiveZone(zone, state, "2026-12-17", "op", "powód", "tx", location)


def test_result_and_safety_lines() -> None:
    assert result_lines(result("DISABLED"))[0] == "Status: DISABLED"
    signed = Zone("s.example.pl", None, dnssec_policy="default")
    plain = Zone("p.example.pl", None)
    rows = safety_lines([signed, plain])
    assert "BLOKADA / DOZWOLONY" in rows[1]
    assert "DOZWOLONY / DOZWOLONY" in rows[2]


def test_read_only_blocks_every_mutation(monkeypatch) -> None:
    app = StubApp(read_only=True)
    ui = ZoneLifecycleScreen(app)
    monkeypatch.setattr(ui, "_ask", lambda *a: (_ for _ in ()).throw(AssertionError))
    for call in (
        lambda: ui.disable_zone(None, Zone("a.example.pl", None)),
        lambda: ui.restore_zone(None, record()),
        lambda: ui.quarantine_zone(None, record()),
        lambda: ui.restore_quarantined(None, record("QUARANTINED")),
        lambda: ui.purge_package(None, record("QUARANTINED")),
        lambda: ui.cleanup_dnssec(None, record("QUARANTINED")),
    ):
        call()
    assert len(app.messages) == 6 and all(m["error"] for m in app.messages)


def test_disable_is_refused_for_dnssec_zone(monkeypatch) -> None:
    zone = Zone("s.example.pl", None, dnssec_policy="default", inline_signing=True)
    app = StubApp([zone])
    monkeypatch.setattr(
        screen.ZoneDisableTransaction,
        "plan",
        staticmethod(lambda *a, **k: (_ for _ in ()).throw(AssertionError)),
    )
    ZoneLifecycleScreen(app).disable_zone(None, zone)
    assert app.messages[-1]["error"] is True
    assert app.all_zones == [zone]


def test_restore_applies_after_dry_run_and_confirmation(monkeypatch) -> None:
    calls = []

    class Engine:
        def __init__(self, directory):
            pass

        plan = staticmethod(lambda *a, **k: object())

        def apply(self, plan, *, commit):
            calls.append(commit)
            return result("RESTORED" if commit else "DRY-RUN")

    monkeypatch.setattr(screen, "ZoneRestoreTransaction", Engine)
    monkeypatch.setattr(CursesDialogs, "confirm", lambda *a, **k: True)
    app = StubApp()
    ZoneLifecycleScreen(app).restore_zone(None, record())
    assert calls == [False, True]
    assert [z.name for z in app.all_zones] == ["a.example.pl"]


def test_quarantine_shows_dry_run_then_cancels_on_wrong_name(monkeypatch) -> None:
    calls = []

    class Engine:
        plan = staticmethod(lambda *a, **k: object())

        def apply(self, plan, *, commit, confirmation=None):
            calls.append(commit)
            return result("DRY-RUN")

    monkeypatch.setattr(screen, "ZoneQuarantineTransaction", Engine)
    app = StubApp()
    ui = ZoneLifecycleScreen(app)
    answers = iter(["powód", "inna.example.pl"])
    monkeypatch.setattr(ui, "_ask", lambda *a: next(answers))
    ui.quarantine_zone(None, record())
    assert calls == [False]
    assert app.messages[0]["title"].endswith("(dry-run)")
    assert app.messages[-1]["title"] == "Operacja anulowana"


def test_dnssec_cleanup_flow(monkeypatch) -> None:
    applied = []
    check = SimpleNamespace(ok=True, name="kwarantanna", message="ok")
    plan = SimpleNamespace(checks=(check,), files=(Path("/k/Kx.key"),), blocked=False)
    monkeypatch.setattr(screen, "plan_dnssec_cleanup", lambda *a, **k: plan)
    monkeypatch.setattr(
        screen,
        "apply_dnssec_cleanup",
        lambda p, **kw: applied.append(kw) or result("CLEANED"),
    )
    app = StubApp()
    ui = ZoneLifecycleScreen(app)
    monkeypatch.setattr(CursesDialogs, "confirm", lambda *a, **k: True)

    answers = iter(["powód", "zła.example.pl"])
    monkeypatch.setattr(ui, "_ask", lambda *a: next(answers))
    ui.cleanup_dnssec(None, record("QUARANTINED"))
    assert applied == []

    answers = iter(["powód", "a.example.pl"])
    ui.cleanup_dnssec(None, record("QUARANTINED"))
    assert applied[0]["commit"] is True and applied[0]["confirmation"] == "a.example.pl"

    plan.blocked = True
    applied.clear()
    answers = iter(["powód", "a.example.pl"])
    ui.cleanup_dnssec(None, record("QUARANTINED"))
    assert applied == [] and app.messages[-1]["error"] is True


def test_purge_needs_zone_name_package_id_and_confirm(monkeypatch) -> None:
    applied = []

    class Engine:
        def __init__(self, **kw):
            pass

        def plan(self, name, package, *, reason):
            return SimpleNamespace(
                zone=name,
                package=package,
                package_id="pkg",
                age_days=100,
                retention_days=90,
            )

        def apply(self, plan, **kw):
            applied.append(kw)
            return result("PURGED")

    monkeypatch.setattr(screen, "QuarantinePurgeTransaction", Engine)
    app = StubApp()
    ui = ZoneLifecycleScreen(app, LifecyclePaths())
    answers = iter(["retencja", "a.example.pl", "pkg"])
    monkeypatch.setattr(ui, "_ask", lambda *a: next(answers))
    monkeypatch.setattr(CursesDialogs, "confirm", lambda *a, **k: False)
    ui.purge_package(None, record("QUARANTINED"))
    assert applied == []

    answers = iter(["retencja", "a.example.pl", "pkg"])
    monkeypatch.setattr(CursesDialogs, "confirm", lambda *a, **k: True)
    ui.purge_package(None, record("QUARANTINED"))
    assert applied == [
        {"commit": True, "confirmation": "a.example.pl", "package_confirmation": "pkg"}
    ]
