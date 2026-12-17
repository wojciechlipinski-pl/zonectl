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
        backup_directory=tmp_path / "backup",
        runner=fake_dig(NXDOMAIN),
    )

    text = "\n".join(report.notes)
    assert not report.blocked
    assert "gone.example.pl.signed" in text
    assert "Kgone.example.pl.+013+12345.key" in text
    assert "dns2" in text and "he.net" in text
    assert "usunę sekcję [gone.example.pl]" in text
    assert "usunę wpisy w grupach: 1" in text


def test_rpz_zone_is_blocked() -> None:
    zone = Zone(name="cert-rpz.local", file=None, health_profile="rpz")

    report = build_retire_report(
        zone,
        zone_directory=Path("/nonexistent"),
        zones_conf=Path("/nonexistent"),
        groups_conf=Path("/nonexistent"),
        backup_directory=Path("/nonexistent"),
        runner=fake_dig(NXDOMAIN),
    )

    assert report.blocked


class FakeSignedConfig:
    git_history_enabled = False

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


ZONES_CONF = (
    "[toolkit]\nx = 1\n\n"
    "# --- gone ---\n[gone.example.pl]\nfile = /z/gone\ndns2 = yes\n\n"
    "# --- other ---\n[other.example.pl]\nfile = /z/other\n"
)
GROUPS = (
    "groups:\n  A:\n    - gone.example.pl\n    - keep.example.pl\n"
    "  B:\n    - gone.example.pl.  # dup\n"
)


def test_remove_zones_conf_section_keeps_neighbours_and_comments() -> None:
    from zonectl.core.zone_retire import remove_zones_conf_section

    text, removed = remove_zones_conf_section(ZONES_CONF, "gone.example.pl")

    assert "gone.example.pl" not in text.replace("# --- gone ---", "")
    assert "[toolkit]" in text and "[other.example.pl]" in text
    assert "# --- other ---" in text
    assert removed.startswith("# --- gone ---") is False
    assert "[gone.example.pl]" in removed


def test_remove_group_entries_drops_all_occurrences() -> None:
    from zonectl.core.zone_retire import remove_group_entries

    text, count = remove_group_entries(GROUPS, "gone.example.pl")

    assert count == 2
    assert "keep.example.pl" in text and "gone" not in text


def test_cleanup_backs_up_then_edits(tmp_path: Path) -> None:
    from zonectl.core.zone_retire import cleanup_zone_config

    zones_conf = tmp_path / "zones.conf"
    groups = tmp_path / "groups.yaml"
    zones_conf.write_text(ZONES_CONF)
    groups.write_text(GROUPS)

    steps = cleanup_zone_config(
        "gone.example.pl",
        zones_conf=zones_conf,
        groups_conf=groups,
        backup_directory=tmp_path / "backup",
    )

    assert all(step.ok for step in steps)
    assert "[gone.example.pl]" not in zones_conf.read_text()
    assert "gone.example.pl" not in groups.read_text()
    (target,) = (tmp_path / "backup").iterdir()
    assert (target / "zones.conf").read_text() == ZONES_CONF
    assert (target / "groups.yaml").read_text() == GROUPS
    assert "gone.example.pl" in (target / "removed.json").read_text()


def test_cleanup_without_entries_changes_nothing(tmp_path: Path) -> None:
    from zonectl.core.zone_retire import cleanup_zone_config

    zones_conf = tmp_path / "zones.conf"
    zones_conf.write_text("[other.example.pl]\nfile = x\n")

    steps = cleanup_zone_config(
        "gone.example.pl",
        zones_conf=zones_conf,
        groups_conf=tmp_path / "missing.yaml",
        backup_directory=tmp_path / "backup",
    )

    assert all(step.ok for step in steps)
    assert not (tmp_path / "backup").exists()


def test_retire_cli_commit_cleans_config_after_disable(
    monkeypatch, capsys, tmp_path: Path
) -> None:
    monkeypatch.setattr(cli.ToolkitConfig, "load", lambda self: FakeSignedConfig())
    monkeypatch.setattr(cli, "build_retire_report", _with_fake_runner())
    (tmp_path / "zones").mkdir()
    (tmp_path / "zones/gone.example.pl").write_text("data\n")
    zones_conf = tmp_path / "zctl-zones.conf"
    zones_conf.write_text(ZONES_CONF)
    groups = tmp_path / "groups.yaml"
    groups.write_text(GROUPS)

    def apply(self, plan, *, commit=False):
        return ZoneDisableResult(
            "tx",
            plan.zone_name,
            "DISABLED",
            plan.reason,
            committed=True,
            steps=[ZoneDisableStep("managed-index", True, "ok")],
        )

    monkeypatch.setattr(cli.ZoneDisableTransaction, "apply", apply)
    monkeypatch.setattr(
        cli.ZoneDisableTransaction,
        "plan",
        staticmethod(
            lambda name, **kwargs: type("P", (), {"zone_name": name, "reason": "t"})()
        ),
    )

    code = cli.main(
        [
            "--zones",
            str(zones_conf),
            "--groups",
            str(groups),
            *retire_args(
                tmp_path,
                "--commit",
                "--config-backup-directory",
                str(tmp_path / "backup"),
            ),
        ]
    )

    assert code == 0
    assert "[gone.example.pl]" not in zones_conf.read_text()
    assert "gone.example.pl" not in groups.read_text()
    assert "[OK] zones-conf" in capsys.readouterr().out


class FakeHistoryConfig(FakeSignedConfig):
    git_history_enabled = True
    git_history_directory = Path("/unused")


def test_retire_commit_snapshots_zone_before_disable(
    monkeypatch, capsys, tmp_path: Path
) -> None:
    from zonectl.core.git_history import GitSnapshot

    monkeypatch.setattr(cli.ToolkitConfig, "load", lambda self: FakeHistoryConfig())
    monkeypatch.setattr(cli, "build_retire_report", _with_fake_runner())
    order: list[str] = []

    class FakeHistory:
        def __init__(self, repository):
            pass

        def snapshot(self, zone, source, *, profile, commit):
            order.append("snapshot")
            return GitSnapshot(zone, "abc123", True, False)

    monkeypatch.setattr(cli, "LocalGitHistory", FakeHistory)
    (tmp_path / "zones").mkdir()
    (tmp_path / "zones/gone.example.pl").write_text("data\n")

    def apply(self, plan, *, commit=False):
        order.append("disable")
        return ZoneDisableResult("tx", plan.zone_name, "ROLLED-BACK", plan.reason)

    monkeypatch.setattr(cli.ZoneDisableTransaction, "apply", apply)
    monkeypatch.setattr(
        cli.ZoneDisableTransaction,
        "plan",
        staticmethod(
            lambda name, **kwargs: type("P", (), {"zone_name": name, "reason": "t"})()
        ),
    )

    cli.main(retire_args(tmp_path, "--commit"))

    assert order == ["snapshot", "disable"]
    assert "Snapshot strefy: abc123" in capsys.readouterr().out
