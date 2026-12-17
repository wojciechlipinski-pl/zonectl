from __future__ import annotations

from pathlib import Path

from zonectl import cli
from zonectl.core.models import Zone
from zonectl.core.runner import CommandResult
from zonectl.core.zone_disable_transaction import (
    ZoneDisableResult,
    ZoneDisableStep,
)
from zonectl.core.zone_retire import build_retire_report, parent_delegation_check

NXDOMAIN = ";; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 1\n"
DELEGATION = (
    ";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1\n"
    "gone.example.pl.\t3600\tIN\tNS\tns1.example.net.\n"
)


def fake_dig(answer: str, *, ns_servers: str = "a-dns.pl.\nb-dns.pl.\n", code: int = 0):
    def runner(command: list[str], timeout: int) -> CommandResult:
        if "+short" in command:
            return CommandResult(0, ns_servers, "")
        return CommandResult(code, answer, "")

    return runner


def test_no_delegation_at_parent_passes() -> None:
    check = parent_delegation_check("gone.example.pl", fake_dig(NXDOMAIN))

    assert check.ok
    assert "example.pl" in check.message


def test_delegation_at_parent_blocks() -> None:
    check = parent_delegation_check("gone.example.pl", fake_dig(DELEGATION))

    assert not check.ok
    assert "nadal deleguje" in check.message


def test_unreachable_parent_fails_closed() -> None:
    check = parent_delegation_check("gone.example.pl", fake_dig("", code=9))

    assert not check.ok
    assert "Nie potwierdzono" in check.message


def test_unknown_parent_servers_fail_closed() -> None:
    check = parent_delegation_check(
        "gone.example.pl", fake_dig(NXDOMAIN, ns_servers="")
    )

    assert not check.ok
    assert "Nie ustalono" in check.message


def test_refused_answer_is_not_treated_as_missing_delegation() -> None:
    refused = ";; ->>HEADER<<- opcode: QUERY, status: REFUSED, id: 1\n"

    assert not parent_delegation_check("gone.example.pl", fake_dig(refused)).ok


def test_report_lists_signing_artifacts_secondaries_and_leftovers(
    tmp_path: Path,
) -> None:
    zones_dir = tmp_path / "zones"
    keys = tmp_path / "keys"
    zones_dir.mkdir()
    keys.mkdir()
    (zones_dir / "gone.example.pl").write_text("x")
    (zones_dir / "gone.example.pl.signed").write_text("x")
    (keys / "Kgone.example.pl.+013+12345.key").write_text("x")
    zones_conf = tmp_path / "zones.conf"
    zones_conf.write_text("[gone.example.pl]\ndns2 = yes\n")
    groups = tmp_path / "groups.yaml"
    groups.write_text("groups:\n  Urząd:\n    - gone.example.pl\n")
    zone = Zone(
        name="gone.example.pl",
        file=zones_dir / "gone.example.pl",
        dns2=True,
        he=True,
        dnssec_policy="default",
        inline_signing=True,
        key_directory=keys,
    )

    report = build_retire_report(
        zone,
        zone_directory=zones_dir,
        zones_conf=zones_conf,
        groups_conf=groups,
        runner=fake_dig(NXDOMAIN),
    )

    text = "\n".join(report.notes)
    assert not report.blocked
    assert "gone.example.pl.signed" in text
    assert "Kgone.example.pl.+013+12345.key" in text
    assert "dns2" in text and "he.net" in text
    assert "sekcja [gone.example.pl]" in text
    assert "grupie Urząd" in text


def test_rpz_zone_is_blocked() -> None:
    zone = Zone(name="cert-rpz.local", file=None, health_profile="rpz")

    report = build_retire_report(
        zone,
        zone_directory=Path("/nonexistent"),
        zones_conf=Path("/nonexistent"),
        groups_conf=Path("/nonexistent"),
        runner=fake_dig(NXDOMAIN),
    )

    assert report.blocked


class FakeSignedConfig:
    def zones(self):
        return [
            Zone(
                name="gone.example.pl",
                file=Path("/zones/gone.example.pl"),
                dnssec_policy="default",
                inline_signing=True,
            )
        ]


def retire_args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "zone",
        "retire",
        "gone.example.pl",
        "--reason",
        "test",
        "--zone-directory",
        str(tmp_path / "zones"),
        "--managed-config",
        str(tmp_path / "zones.conf"),
        "--managed-zone-directory",
        str(tmp_path / "zones.d"),
        "--disabled-root",
        str(tmp_path / "disabled"),
        *extra,
    ]


def test_retire_cli_disables_signed_zone_when_parent_is_clean(
    monkeypatch, capsys, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli.ToolkitConfig, "load", lambda self: FakeSignedConfig())
    monkeypatch.setattr(cli, "build_retire_report", _with_fake_runner())
    (tmp_path / "zones").mkdir()
    (tmp_path / "zones.d").mkdir()
    (tmp_path / "zones/gone.example.pl").write_text("data\n")
    declaration = tmp_path / "zones.d/gone.example.pl.conf"
    declaration.write_text("zone declaration\n")
    (tmp_path / "zones.conf").write_text(f'include "{declaration}";\n')
    calls = []

    def apply(self, plan, *, commit=False):
        calls.append((commit, plan.zone_name))
        return ZoneDisableResult(
            "tx",
            plan.zone_name,
            "DRY-RUN",
            plan.reason,
            steps=[ZoneDisableStep("dry-run", True, "bez zmian")],
        )

    monkeypatch.setattr(cli.ZoneDisableTransaction, "apply", apply)

    code = cli.main(retire_args(tmp_path))

    out = capsys.readouterr().out
    assert code == 0
    assert calls == [(False, "gone.example.pl")]
    assert "[OK] delegacja-rodzica" in out
    assert "Status:     DRY-RUN" in out


def test_retire_cli_refuses_when_parent_still_delegates(
    monkeypatch, capsys, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli.ToolkitConfig, "load", lambda self: FakeSignedConfig())
    monkeypatch.setattr(cli, "build_retire_report", _with_fake_runner(DELEGATION))
    called = []
    monkeypatch.setattr(
        cli.ZoneDisableTransaction,
        "apply",
        lambda self, plan, *, commit=False: called.append(commit),
    )

    code = cli.main(retire_args(tmp_path, "--commit"))

    assert code == 2
    assert called == []
    assert "[BLOKADA] delegacja-rodzica" in capsys.readouterr().out


def test_retire_cli_rejects_inactive_zone(monkeypatch, capsys, tmp_path: Path) -> None:
    class Empty:
        def zones(self):
            return []

    monkeypatch.setattr(cli.ToolkitConfig, "load", lambda self: Empty())

    code = cli.main(retire_args(tmp_path))

    assert code == 2
    assert "nie jest aktywna" in capsys.readouterr().err


def _with_fake_runner(answer: str = NXDOMAIN):
    def build(zone, **kwargs):
        return build_retire_report(zone, runner=fake_dig(answer), **kwargs)

    return build
