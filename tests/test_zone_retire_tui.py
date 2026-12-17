from __future__ import annotations

from pathlib import Path

from zonectl.core.models import Zone
from zonectl.core.zone_disable_transaction import ZoneDisableResult, ZoneDisableStep
from zonectl.core.zone_retire import RetireCheck, ZoneRetireReport
from zonectl.ui.curses_app import CursesApp
from zonectl.ui.dialogs import CursesDialogs


class FakeWindow:
    def getmaxyx(self):
        return (30, 120)


class FakeConfig:
    read_only = False
    zones_path = Path("/nonexistent/zones.conf")
    groups_path = Path("/nonexistent/groups.yaml")
    git_history_enabled = False
    git_history_directory = Path("/nonexistent")


def make_app(monkeypatch, *, blocked: bool = False):
    zone = Zone(name="gone.example.pl", file=Path("/zones/gone.example.pl"))
    app = CursesApp([zone], bind=object())
    app.config = FakeConfig()  # type: ignore[assignment]
    app.grouped = False
    app._rebuild_rows()
    messages: list[dict] = []
    monkeypatch.setattr(app, "_message_view", lambda *a, **kw: messages.append(kw))
    monkeypatch.setattr(
        app,
        "_run_with_wait_indicator",
        lambda win, *, title, label, operation: operation(),
    )
    report = ZoneRetireReport(
        "gone.example.pl",
        (RetireCheck("delegacja-rodzica", not blocked, "x"),),
        ("uwaga",),
    )
    monkeypatch.setattr(
        "zonectl.ui.curses_app.build_retire_report", lambda *a, **kw: report
    )
    return app, zone, messages


def test_tui_retire_disables_zone_and_removes_it_from_list(monkeypatch) -> None:
    app, zone, messages = make_app(monkeypatch)
    answers = iter(["rezygnacja", "gone.example.pl"])
    monkeypatch.setattr(CursesDialogs, "text_input", lambda *a, **k: next(answers))
    monkeypatch.setattr(CursesDialogs, "confirm", lambda *a, **k: True)
    calls = []

    def execute(zone_arg, *, reason, commit, paths, history):
        calls.append((zone_arg.name, reason, commit, history))
        return ZoneDisableResult(
            "tx",
            zone_arg.name,
            "DISABLED",
            reason,
            committed=True,
            steps=[ZoneDisableStep("managed-index", True, "ok")],
        )

    monkeypatch.setattr("zonectl.ui.curses_app.execute_retire", execute)

    app._retire_zone_wizard(FakeWindow())

    assert calls == [("gone.example.pl", "rezygnacja", True, None)]
    assert app.all_zones == []
    assert len(messages) == 2


def test_tui_retire_blocked_gate_stops_before_confirmation(monkeypatch) -> None:
    app, zone, messages = make_app(monkeypatch, blocked=True)
    monkeypatch.setattr(CursesDialogs, "text_input", lambda *a, **k: "powód")
    monkeypatch.setattr(
        "zonectl.ui.curses_app.execute_retire",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("nie wolno")),
    )

    app._retire_zone_wizard(FakeWindow())

    assert app.all_zones == [zone]
    assert messages[0]["error"] is True


def test_tui_retire_wrong_confirmation_cancels(monkeypatch) -> None:
    app, zone, messages = make_app(monkeypatch)
    answers = iter(["powód", "inna.example.pl"])
    monkeypatch.setattr(CursesDialogs, "text_input", lambda *a, **k: next(answers))
    monkeypatch.setattr(
        "zonectl.ui.curses_app.execute_retire",
        lambda *a, **kw: (_ for _ in ()).throw(AssertionError("nie wolno")),
    )

    app._retire_zone_wizard(FakeWindow())

    assert app.all_zones == [zone]
    assert "anulowane" in messages[-1]["title"]


def test_tui_retire_is_blocked_in_read_only_mode(monkeypatch) -> None:
    app, zone, messages = make_app(monkeypatch)
    app.read_only = True

    app._retire_zone_wizard(FakeWindow())

    assert app.all_zones == [zone]
    assert messages[0]["error"] is True
