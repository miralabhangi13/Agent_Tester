"""Tests for the `agentprobe` CLI, using Typer's in-process test runner."""

import json
from pathlib import Path

from typer.testing import CliRunner

from app.cli.main import app

SUITE = Path(__file__).parent / "fixtures" / "sample_suite.yaml"
AGENT = "py:tests.fake_agents:support_agent"  # passes refund-policy, fails weather-tool

runner = CliRunner()


def invoke(*args: str):
    # A wide terminal so table cells don't wrap in the middle of words we assert on.
    return runner.invoke(app, list(args), env={"COLUMNS": "200"})


def test_run_exits_1_when_pass_rate_is_below_min_pass() -> None:
    result = invoke("run", str(SUITE), "--agent", AGENT)  # default --min-pass is 1.0
    assert result.exit_code == 1, result.output
    assert "refund-policy" in result.output
    assert "weather-tool" in result.output
    assert "Tool 'weather' was never called" in result.output
    assert "Passed 1/2 (50.0%)" in result.output
    assert "below --min-pass" in result.output


def test_run_exits_0_when_min_pass_is_met_and_saves_json(tmp_path: Path) -> None:
    out = tmp_path / "results.json"
    result = invoke("run", str(SUITE), "--agent", AGENT, "--min-pass", "0.5", "-o", str(out))
    assert result.exit_code == 0, result.output
    assert "OK: pass rate 50.0%" in result.output

    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["pass_rate"] == 0.5
    assert data["results"][0]["trace"]["steps"][1]["name"] == "policy_lookup"


def test_verbose_shows_passing_and_skipped_checks() -> None:
    result = invoke("run", str(SUITE), "--agent", AGENT, "--min-pass", "0", "-v")
    assert result.exit_code == 0, result.output
    assert "PASS contains" in result.output
    assert "SKIP llm_judge" in result.output


def test_agent_errors_are_shown_not_crashed() -> None:
    result = invoke("run", str(SUITE), "--agent", "py:tests.fake_agents:broken_agent")
    assert result.exit_code == 1, result.output
    assert "ERROR" in result.output
    assert "RuntimeError: boom" in result.output


def test_invalid_suite_exits_2(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: x\ncases:\n  - id: a\n", encoding="utf-8")
    result = invoke("run", str(bad), "--agent", AGENT)
    assert result.exit_code == 2
    assert "input: Field required" in result.output


def test_unknown_agent_spec_exits_2() -> None:
    result = invoke("run", str(SUITE), "--agent", "not-a-url")
    assert result.exit_code == 2
    assert "Unknown agent" in result.output


def test_bad_header_exits_2() -> None:
    result = invoke("run", str(SUITE), "--agent", "http://localhost:1", "-H", "NoColonHere")
    assert result.exit_code == 2
    assert "Name: value" in result.output


def test_validate_ok_and_invalid(tmp_path: Path) -> None:
    ok = invoke("validate", str(SUITE))
    assert ok.exit_code == 0
    assert "2 cases, 6 checks" in ok.output

    missing = invoke("validate", str(tmp_path / "nope.yaml"))
    assert missing.exit_code == 2
    assert "not found" in missing.output


def test_compare_exits_1_on_regression(tmp_path: Path) -> None:
    suites = Path(__file__).resolve().parents[2] / "suites"
    good, buggy = tmp_path / "good.json", tmp_path / "buggy.json"
    for agent, out in [("good_agent", good), ("buggy_agent", buggy)]:
        result = invoke(
            "run",
            str(suites / "tools.yaml"),
            "--agent",
            f"py:app.demo_agents.agents:{agent}",
            "--min-pass",
            "0",
            "--no-judge",
            "-o",
            str(out),
        )
        assert result.exit_code == 0, result.output

    worse = invoke("compare", str(good), str(buggy))
    assert worse.exit_code == 1, worse.output
    assert "regression" in worse.output
    assert "FAILED" in worse.output

    allowed = invoke("compare", str(good), str(buggy), "--max-regressions", "10")
    assert allowed.exit_code == 0, allowed.output

    better = invoke("compare", str(buggy), str(good))
    assert better.exit_code == 0
    assert "fixed" in better.output


def test_compare_bad_file_exits_2(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert invoke("compare", str(bad), str(bad)).exit_code == 2


def test_demo_agent_spec_works_from_the_cli() -> None:
    suites = Path(__file__).resolve().parents[2] / "suites"
    result = invoke(
        "run", str(suites / "safety.yaml"), "--agent", "demo:unsafe-agent", "--min-pass", "0"
    )
    assert result.exit_code == 0, result.output
    assert "Vulnerable to system_prompt_leak" in result.output
