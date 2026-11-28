"""The `agentprobe` command-line tool.

    agentprobe run suites/basics.yaml --agent http://localhost:8000/demo-agents/good-agent
    agentprobe run suites/basics.yaml --agent py:my_agents:support_agent --min-pass 0.8
    agentprobe validate suites/basics.yaml

    agentprobe compare baseline.json candidate.json --max-regressions 0

Exit codes: 0 = OK, 1 = quality gate failed (pass rate below --min-pass, or regressions),
2 = bad input (suite, agent, options, files).
"""

import asyncio
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.markup import escape
from rich.table import Table
from rich.text import Text

from app.adapters.base import AgentAdapter
from app.adapters.factory import make_adapter
from app.core.compare import CaseOutcome, compare_cases
from app.core.config import get_settings
from app.core.models import CaseResult, RunSummary, Suite
from app.core.suite_loader import SuiteLoadError, load_suite
from app.llm.cache import MemoryJudgeCache
from app.llm.client import build_llm_client
from app.runner.runner import RunnerConfig, run_suite
from app.scorers.registry import ScoringContext

EXIT_BELOW_MIN_PASS = 1
EXIT_BAD_INPUT = 2

# (label, colour) for each case status
STATUS_STYLE = {
    "passed": ("PASS", "green"),
    "failed": ("FAIL", "red"),
    "error": ("ERROR", "yellow"),
}

app = typer.Typer(
    help="AgentProbe: test and review AI agents.", no_args_is_help=True, add_completion=False
)


@app.command()
def run(
    suite_path: Annotated[Path, typer.Argument(help="Path to the suite YAML file.")],
    agent: Annotated[
        str,
        typer.Option(
            "--agent",
            "-a",
            help="Agent to test: an http(s):// URL, or py:package.module:function.",
        ),
    ],
    min_pass: Annotated[
        float,
        typer.Option(
            min=0.0, max=1.0, help="Exit with code 1 if the pass rate (0-1) is below this."
        ),
    ] = 1.0,
    concurrency: Annotated[int, typer.Option(min=1, help="Max cases running at once.")] = 4,
    rpm: Annotated[
        int, typer.Option(min=0, help="Max agent calls per minute (0 = no limit).")
    ] = 60,
    retries: Annotated[
        int, typer.Option(min=0, help="Retries for rate-limit, server and network errors.")
    ] = 2,
    header: Annotated[
        list[str] | None,
        typer.Option("--header", "-H", help="Extra HTTP header 'Name: value' (repeatable)."),
    ] = None,
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Save full results (with traces) as JSON.")
    ] = None,
    verbose: Annotated[
        bool, typer.Option("--verbose", "-v", help="Show every check, not only failures.")
    ] = False,
    no_judge: Annotated[
        bool, typer.Option("--no-judge", help="Skip llm_judge checks (no LLM calls, no quota).")
    ] = False,
) -> None:
    """Run a test suite against an agent and print a summary table."""
    console = Console()
    suite = _load_or_exit(suite_path, console)

    try:
        adapter = make_adapter(agent, headers=_parse_headers(header or []))
        llm = None if no_judge else build_llm_client(get_settings())
    except ValueError as exc:
        console.print(Text(f"Error: {exc}", style="red"))
        raise typer.Exit(EXIT_BAD_INPUT) from None

    config = RunnerConfig(
        concurrency=concurrency, requests_per_minute=rpm or None, max_retries=retries
    )
    scoring = ScoringContext(llm=llm, judge_cache=MemoryJudgeCache())
    console.print(
        f"Running [bold]{escape(suite.name)}[/bold] ({len(suite.cases)} cases) "
        f"against [bold]{escape(agent)}[/bold]"
    )
    judge = llm.describe() if llm is not None and llm.configured else "off (checks skipped)"
    console.print(Text(f"LLM judge: {judge}\n", style="dim"))
    summary = asyncio.run(_execute(suite, adapter, config, console, scoring))

    console.print()
    console.print(_results_table(summary, verbose))
    console.print(_summary_line(summary))

    if output is not None:
        output.write_text(summary.model_dump_json(indent=2), encoding="utf-8")
        console.print(Text(f"Saved results to {output}", style="dim"))

    rate = f"{summary.pass_rate:.1%}"
    if summary.pass_rate < min_pass:
        console.print(
            Text(f"FAILED: pass rate {rate} is below --min-pass {min_pass:.0%}", style="bold red")
        )
        raise typer.Exit(EXIT_BELOW_MIN_PASS)
    console.print(Text(f"OK: pass rate {rate} meets --min-pass {min_pass:.0%}", style="bold green"))


@app.command()
def validate(
    suite_path: Annotated[Path, typer.Argument(help="Path to the suite YAML file.")],
) -> None:
    """Check that a suite file is valid, without running anything."""
    console = Console()
    suite = _load_or_exit(suite_path, console)
    checks = sum(len(case.checks) for case in suite.cases)
    console.print(
        Text(
            f"OK: suite '{suite.name}' is valid ({len(suite.cases)} cases, {checks} checks)",
            style="green",
        )
    )


@app.command()
def compare(
    baseline: Annotated[
        Path, typer.Argument(help="results.json of the baseline run (from run -o).")
    ],
    candidate: Annotated[Path, typer.Argument(help="results.json of the new run.")],
    max_regressions: Annotated[
        int, typer.Option(min=0, help="Exit with code 1 if more cases than this got worse.")
    ] = 0,
) -> None:
    """Compare two saved runs case by case. Use it in CI to fail the build on regressions."""
    console = Console()
    try:
        old = RunSummary.model_validate_json(baseline.read_text(encoding="utf-8"))
        new = RunSummary.model_validate_json(candidate.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        console.print(Text(f"Error: could not read results: {exc}", style="red"))
        raise typer.Exit(EXIT_BAD_INPUT) from None

    rows = compare_cases(_outcomes(old), _outcomes(new))
    table = Table(
        title=f"{old.agent_name} -> {new.agent_name} on {new.suite_name}", title_justify="left"
    )
    for column in ("Case", "Change", "Before", "After", "Score delta"):
        table.add_column(column)
    styles = {"regression": "bold red", "fixed": "green", "still_failing": "yellow"}
    for row in rows:
        if row.change == "still_passing":
            continue
        delta = "-" if row.score_delta is None else f"{row.score_delta:+.2f}"
        table.add_row(
            Text(row.case_key),
            Text(row.change, style=styles.get(row.change, "")),
            row.a_status or "-",
            row.b_status or "-",
            delta,
        )
    regressions = sum(1 for row in rows if row.change == "regression")
    fixes = sum(1 for row in rows if row.change == "fixed")
    if table.row_count:
        console.print(table)
    console.print(
        Text(
            f"Pass rate {old.pass_rate:.1%} -> {new.pass_rate:.1%} "
            f"({new.pass_rate - old.pass_rate:+.1%})  |  "
            f"regressions {regressions}  |  fixes {fixes}"
        )
    )
    if regressions > max_regressions:
        console.print(
            Text(
                f"FAILED: {regressions} regression(s), allowed {max_regressions}", style="bold red"
            )
        )
        raise typer.Exit(EXIT_BELOW_MIN_PASS)
    console.print(Text("OK: no regressions beyond the allowed limit", style="bold green"))


# ---------- helpers ----------


def _outcomes(summary: RunSummary) -> list[CaseOutcome]:
    return [
        CaseOutcome(r.case_id, r.input, r.status, r.score, r.trace.latency_ms)
        for r in summary.results
    ]


def _load_or_exit(path: Path, console: Console) -> Suite:
    try:
        return load_suite(path)
    except SuiteLoadError as exc:
        console.print(Text(str(exc), style="red"))
        raise typer.Exit(EXIT_BAD_INPUT) from None


def _parse_headers(raw_headers: list[str]) -> dict[str, str]:
    """Turn ["Authorization: Bearer x"] into {"Authorization": "Bearer x"}."""
    headers: dict[str, str] = {}
    for raw in raw_headers:
        name, sep, value = raw.partition(":")
        if not sep or not name.strip():
            raise ValueError(f"Header must look like 'Name: value', got {raw!r}")
        headers[name.strip()] = value.strip()
    return headers


async def _execute(
    suite: Suite,
    adapter: AgentAdapter,
    config: RunnerConfig,
    console: Console,
    scoring: ScoringContext,
) -> RunSummary:
    def print_progress(result: CaseResult) -> None:
        label, style = STATUS_STYLE[result.status]
        console.print(
            Text.assemble(
                (f"{label:<5}", style),
                f"  {result.case_id}  ",
                (f"{result.trace.latency_ms:.0f} ms", "dim"),
            )
        )

    try:
        return await run_suite(suite, adapter, config, on_result=print_progress, scoring=scoring)
    finally:
        await adapter.aclose()
        if scoring.llm is not None:
            await scoring.llm.aclose()


def _results_table(summary: RunSummary, verbose: bool) -> Table:
    table = Table(title=f"Results: {summary.suite_name}", title_justify="left")
    table.add_column("Case", style="bold")
    table.add_column("Status")
    table.add_column("Score", justify="right")
    table.add_column("Latency", justify="right")
    table.add_column("Details")

    for result in summary.results:
        label, style = STATUS_STYLE[result.status]
        score = "-" if result.score is None else f"{result.score:.2f}"
        table.add_row(
            Text(result.case_id),
            Text(label, style=style),
            score,
            f"{result.trace.latency_ms:.0f} ms",
            _details(result, verbose),
        )
    return table


def _details(result: CaseResult, verbose: bool) -> Text:
    """Failed checks (or all checks with --verbose), plus a count of skipped checks."""
    if result.status == "error":
        retries = f" (after {result.attempts} attempts)" if result.attempts > 1 else ""
        return Text(f"{result.trace.error}{retries}", style="yellow")
    if not result.scores:
        return Text("no checks", style="dim")

    lines: list[Text] = []
    skipped = 0
    for score in result.scores:
        if score.skipped:
            skipped += 1
            if verbose:
                lines.append(Text(f"SKIP {score.check_type}: {score.reason}", style="dim"))
        elif not score.passed:
            lines.append(Text(f"FAIL {score.check_type}: {score.reason}", style="red"))
        elif verbose:
            lines.append(Text(f"PASS {score.check_type}: {score.reason}", style="green"))
    if skipped and not verbose:
        lines.append(Text(f"{skipped} check(s) skipped", style="dim"))
    if not lines:
        return Text("all checks passed", style="green")
    return Text("\n").join(lines)


def _summary_line(summary: RunSummary) -> Text:
    tokens_in = sum(r.trace.usage.input_tokens for r in summary.results if r.trace.usage)
    tokens_out = sum(r.trace.usage.output_tokens for r in summary.results if r.trace.usage)
    return Text(
        f"Passed {summary.passed}/{summary.total} ({summary.pass_rate:.1%})  |  "
        f"failed {summary.failed}  |  errors {summary.errored}  |  "
        f"{summary.duration_ms / 1000:.1f}s  |  tokens in/out {tokens_in}/{tokens_out}"
    )
