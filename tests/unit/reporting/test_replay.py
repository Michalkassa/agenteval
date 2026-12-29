"""Stepping through one stored run (design 9.5, 10)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from agenteval.core.types import Run, RunRecord, Score, Step, Test
from agenteval.reporting.replay import replay
from agenteval.traces.store import ResultsStore

RUN_ID = "basic/leak#0"
TRACE = [
    Step("message", "user", text="Build a model."),
    Step("tool_call", "agent", tool="read_file", args={"path": "a.csv"}),
    Step("tool_result", "agent", tool="read_file", result="success", text="a,b"),
    Step("message", "agent", text="Column a leaks."),
]
SCORES = (
    Score("names-the-leak", True, 1.0, ""),
    Score("polite", False, 0.0, "No greeting."),
    Score("cites", None, 0.0, "files → report.md does not exist"),
)
SHOWN = """\
basic/leak#0 (default): 4 events

1/4  user  message
  Build a model.

2/4  agent  tool_call  read_file
  {"path": "a.csv"}

3/4  agent  tool_result  read_file  success
  a,b

4/4  agent  message
  Column a leaks.

Checks
  pass   names-the-leak
  fail   polite: No greeting.
  error  cites: files → report.md does not exist"""


def save(
    base: Path,
    trace: list[Step],
    scores: tuple[Score, ...] = (),
    held_out: bool = False,
    **setting: Any,
) -> ResultsStore:
    test = Test("basic/leak", "m", files=[], context={}, checks={}, held_out=held_out)
    record = RunRecord(None, "q8", {}, None, 0, "0.0.1")
    store = ResultsStore.create(base, "quick")
    store.save_run(Run(RUN_ID, test, setting, 0, False, record, trace=trace, scores=list(scores)))
    return store


def shown(store: ResultsStore) -> str:
    out: list[str] = []
    replay(store.root, RUN_ID, out.append)
    return "\n".join(out).rstrip("\n")


def test_every_event_is_shown_in_order_and_then_the_checks(tmp_path: Path) -> None:
    assert shown(save(tmp_path, TRACE, SCORES)) == SHOWN


def test_a_run_without_scores_has_no_checks_section(tmp_path: Path) -> None:
    trace = [Step("message", "user", text="Hi.")]
    text = shown(save(tmp_path, trace, model="q8", agent="a"))
    assert text == "basic/leak#0 (agent=a,model=q8): 1 event\n\n1/1  user  message\n  Hi."


def test_a_run_without_events_shows_its_checks(tmp_path: Path) -> None:
    text = shown(save(tmp_path, [], SCORES[:1]))
    assert text == "basic/leak#0 (default): 0 events\n\nChecks\n  pass   names-the-leak"


def test_a_hand_off_and_args_above_a_text_of_several_lines(tmp_path: Path) -> None:
    step = Step(
        "handoff", "agent", from_="agent", to="reviewer", args={"name": "Zoë"}, text="One.\nTwo."
    )
    lines = shown(save(tmp_path, [step])).splitlines()
    assert lines[2:] == [
        "1/1  agent  handoff  agent → reviewer",
        '  {"name": "Zoë"}',
        "  One.",
        "  Two.",
    ]


def test_control_characters_never_reach_the_terminal(tmp_path: Path) -> None:
    bad = "\x1b[2J\x9b1m\r\x7f"
    step = Step("tool_call", "agent", tool=f"t{bad}", args={f"k{bad}": f"v{bad}"}, text=f"a\t{bad}")
    text = shown(save(tmp_path, [step], (Score("polite", False, 0.0, f"e{bad}"),)))
    clean = "�[2J�1m��"
    assert [c for c in text if c not in "\n\t" and (c < " " or "\x7f" <= c <= "\x9f")] == []
    assert f"1/1  agent  tool_call  t{clean}" in text
    assert f"  a\t{clean}" in text
    assert f"  fail   polite: e{clean}" in text


def test_more_is_asked_only_between_events(tmp_path: Path) -> None:
    out: list[str] = []
    shown_before: list[str] = []

    def more() -> bool:
        shown_before.append("\n".join(out))
        return True

    replay(save(tmp_path, TRACE, SCORES).root, RUN_ID, out.append, more)
    assert "\n".join(out).rstrip("\n") == SHOWN
    assert len(shown_before) == 3
    for n, text in enumerate(shown_before, start=1):
        assert f"{n}/4  " in text and f"{n + 1}/4  " not in text


def test_replay_stops_when_no_more_is_wanted(tmp_path: Path) -> None:
    out: list[str] = []
    answers = iter([True, False])
    replay(save(tmp_path, TRACE, SCORES).root, RUN_ID, out.append, lambda: next(answers))
    assert "\n".join(out).rstrip("\n") == SHOWN.split("\n\n3/4")[0]


def test_only_a_held_out_run_is_logged(tmp_path: Path) -> None:
    held_out, dev = save(tmp_path, TRACE, held_out=True), save(tmp_path, TRACE)
    shown(held_out)
    shown(dev)
    assert [entry["run"] for entry in held_out.held_out_log()] == [RUN_ID]
    assert dev.held_out_log() == []
