import argparse

import pytest

from acclingo.cli import build_parser, resolve_executable


def test_resolve_executable_accepts_explicit_path(tmp_path):
    executable = tmp_path / "solver"
    executable.touch(mode=0o755)

    assert resolve_executable(str(executable)) == str(executable)


def test_resolve_executable_rejects_missing_name():
    with pytest.raises(argparse.ArgumentTypeError, match="executable not found"):
        resolve_executable("acclingo-definitely-missing-solver")


def test_cli_rejects_unknown_and_abbreviated_options():
    parser = build_parser()

    with pytest.raises(SystemExit):
        parser.parse_args(["-i", "instances", "--sol", "clingo"])

    with pytest.raises(SystemExit):
        parser.parse_args(["-i", "instances", "--unknown-option"])


def test_cli_main_delegates_config_and_explicit_options(monkeypatch, tmp_path):
    config_path = tmp_path / "run.yaml"
    config_path.write_text("instance-dir: instances\ncutoff: 12\n", encoding="utf-8")
    received: list[str] | None = None

    class StubACClingo:
        def main(self, argv: list[str] | None = None) -> object:
            nonlocal received
            received = argv
            return None

    monkeypatch.setattr("acclingo.acclingo.ACClingo", StubACClingo)

    from acclingo.cli import main

    argv = ["--config", str(config_path), "--cutoff", "7"]
    assert main(argv) == 0
    assert received == argv
