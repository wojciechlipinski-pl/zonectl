from __future__ import annotations

from pathlib import Path

import pytest

from zonectl.core.runner import CommandResult
from zonectl.core.zone_dnssec_cleanup import (
    DnssecCleanupError,
    apply_dnssec_cleanup,
    plan_dnssec_cleanup,
)

NXDOMAIN = ";; ->>HEADER<<- opcode: QUERY, status: NXDOMAIN, id: 1\n"
DELEGATION = (
    ";; ->>HEADER<<- opcode: QUERY, status: NOERROR, id: 1\n"
    "gone.example.pl.\t3600\tIN\tNS\tns1.example.net.\n"
)


def dig(answer: str):
    def runner(command: list[str], timeout: int) -> CommandResult:
        if "+short" in command:
            return CommandResult(0, "a-dns.pl.\n", "")
        return CommandResult(0, answer, "")

    return runner


@pytest.fixture
def tree(tmp_path: Path) -> dict[str, Path]:
    zones, keys, quarantine = tmp_path / "zones", tmp_path / "keys", tmp_path / "q"
    for directory in (zones, keys, quarantine / "gone.example.pl" / "pkg"):
        directory.mkdir(parents=True)
    for suffix in (".jbk", ".jnl", ".signed", ".signed.jnl"):
        (zones / f"gone.example.pl{suffix}").write_text("x" + suffix)
    for ext in ("key", "private", "state"):
        (keys / f"Kgone.example.pl.+013+30385.{ext}").write_text(ext)
    (keys / "Kother.example.pl.+013+11111.key").write_text("keep")
    (zones / "gone.example.pl.keep").write_text("keep")
    return {"zones": zones, "keys": keys, "q": quarantine, "b": tmp_path / "backup"}


def plan(tree, active=(), answer=NXDOMAIN):
    return plan_dnssec_cleanup(
        "gone.example.pl",
        zone_directory=tree["zones"],
        key_directory=tree["keys"],
        quarantine_root=tree["q"],
        active_zones=active,
        runner=dig(answer),
    )


def test_plan_lists_only_allow_listed_files(tree) -> None:
    result = plan(tree)
    assert not result.blocked
    assert sorted(p.name for p in result.files) == sorted(
        [
            "gone.example.pl.jbk",
            "gone.example.pl.jnl",
            "gone.example.pl.signed",
            "gone.example.pl.signed.jnl",
            "Kgone.example.pl.+013+30385.key",
            "Kgone.example.pl.+013+30385.private",
            "Kgone.example.pl.+013+30385.state",
        ]
    )


@pytest.mark.parametrize("case", ["delegation", "active", "workfile", "no-package"])
def test_plan_is_blocked_by_every_gate(tree, case) -> None:
    kwargs = {}
    if case == "delegation":
        kwargs["answer"] = DELEGATION
    elif case == "active":
        kwargs["active"] = ["gone.example.pl"]
    elif case == "workfile":
        (tree["zones"] / "gone.example.pl").write_text("zone")
    else:
        (tree["q"] / "gone.example.pl" / "pkg").rmdir()
    assert plan(tree, **kwargs).blocked


def test_invalid_name_is_rejected(tree) -> None:
    with pytest.raises(DnssecCleanupError):
        plan_dnssec_cleanup(
            "../etc",
            zone_directory=tree["zones"],
            key_directory=tree["keys"],
            quarantine_root=tree["q"],
            active_zones=[],
            runner=dig(NXDOMAIN),
        )


def test_dry_run_and_missing_confirmation_change_nothing(tree) -> None:
    p = plan(tree)
    dry = apply_dnssec_cleanup(
        p, reason="r", commit=False, confirmation=None, backup_directory=tree["b"]
    )
    wrong = apply_dnssec_cleanup(
        p, reason="r", commit=True, confirmation="x", backup_directory=tree["b"]
    )
    assert (dry.status, wrong.status) == ("DRY-RUN", "CONFIRMATION-REQUIRED")
    assert all(f.exists() for f in p.files) and not tree["b"].exists()


def test_commit_backs_up_then_deletes(tree) -> None:
    p = plan(tree)
    result = apply_dnssec_cleanup(
        p,
        reason="rezygnacja",
        commit=True,
        confirmation="gone.example.pl",
        backup_directory=tree["b"],
    )
    assert result.status == "CLEANED" and result.ok and result.committed
    assert not any(f.exists() for f in p.files)
    assert (tree["keys"] / "Kother.example.pl.+013+11111.key").exists()
    assert (tree["zones"] / "gone.example.pl.keep").exists()
    backup = Path(result.backup)
    assert (backup.stat().st_mode & 0o777) == 0o700
    assert (backup / "manifest.json").exists()
    assert (backup / "Kgone.example.pl.+013+30385.private").read_text() == "private"


class NoZonesConfig:
    git_history_enabled = False

    def zones(self):
        return []


def test_cli_dry_run_never_deletes_and_commit_requires_confirm(
    tree, monkeypatch, capsys
) -> None:
    from zonectl import cli

    monkeypatch.setattr(cli.ToolkitConfig, "load", lambda self: NoZonesConfig())
    real = cli.plan_dnssec_cleanup
    monkeypatch.setattr(
        cli,
        "plan_dnssec_cleanup",
        lambda *a, **k: real(*a, **{**k, "runner": dig(NXDOMAIN)}),
    )
    base = [
        "zone",
        "dnssec-cleanup",
        "gone.example.pl",
        "--reason",
        "r",
        "--zone-directory",
        str(tree["zones"]),
        "--key-directory",
        str(tree["keys"]),
        "--quarantine-root",
        str(tree["q"]),
        "--backup-directory",
        str(tree["b"]),
    ]
    assert cli.main(base) == 0
    assert "Status:     DRY-RUN" in capsys.readouterr().out
    assert cli.main([*base, "--commit"]) == 2
    assert (tree["keys"] / "Kgone.example.pl.+013+30385.private").exists()
    assert cli.main([*base, "--commit", "--confirm", "gone.example.pl"]) == 0
    assert not (tree["keys"] / "Kgone.example.pl.+013+30385.private").exists()
    assert "Status:     CLEANED" in capsys.readouterr().out
