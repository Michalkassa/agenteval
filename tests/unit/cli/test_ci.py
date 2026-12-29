"""`agenteval ci` writes a GitHub Actions file for each workflow with a `when` (design 6.15)."""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML
from typer.testing import CliRunner, Result

from agenteval.cli import app

ROOT = Path(__file__).resolve().parents[3]
QUICK = ".github/workflows/agenteval-quick.yml"
MANUAL = "when:\n  manual: true\n"


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An agent's repository with a fresh eval folder; its one workflow is `quick`, manual."""
    repo = tmp_path / "my-agent"
    repo.mkdir()
    monkeypatch.chdir(repo)
    monkeypatch.setattr(sys, "path", list(sys.path))
    result = CliRunner().invoke(app, ["init"])
    assert result.exit_code == 0, result.output
    return repo


def ci() -> Result:
    return CliRunner().invoke(app, ["ci"])


def write_workflow(
    repo: Path, when: str = MANUAL, name: str = "quick", file: str = "quick"
) -> None:
    text = f"workflow: {name}\n{when}agent: agents/my-agent\nuser: users/scripted\n"
    (repo / f"eval/workflows/{file}.yaml").write_text(text + "run: suites/smoke\n")


def generated(repo: Path, path: str = QUICK) -> dict[str, Any]:
    """The file `agenteval ci` wrote, read as YAML 1.2, where `on` is a plain word."""
    result = ci()
    assert result.exit_code == 0, result.output
    data: dict[str, Any] = YAML(typ="safe", pure=True).load((repo / path).read_text())
    return data


def steps(data: dict[str, Any]) -> list[dict[str, Any]]:
    [job] = data["jobs"].values()
    found: list[dict[str, Any]] = job["steps"]
    return found


def run_step(data: dict[str, Any]) -> dict[str, Any]:
    [step] = [s for s in steps(data) if " run " in s.get("run", "")]
    return step


def test_each_workflow_with_a_when_gets_a_file_and_the_others_are_left_out(repo: Path) -> None:
    write_workflow(repo, name="nightly", file="nightly")
    write_workflow(repo, when="", name="x", file="x")
    result = ci()
    assert result.exit_code == 0, result.output
    assert sorted(result.stdout.splitlines()) == [
        "left out workflows/x.yaml: it has no when",
        "wrote .github/workflows/agenteval-nightly.yml",
        f"wrote {QUICK}",
    ]
    written = sorted(p.name for p in (repo / ".github/workflows").iterdir())
    assert written == ["agenteval-nightly.yml", "agenteval-quick.yml"]


def test_no_workflow_with_a_when_is_an_error(repo: Path) -> None:
    write_workflow(repo, when="")
    result = ci()
    assert result.exit_code == 1
    assert "when" in result.stderr
    assert not (repo / ".github").exists()


def test_a_workflow_with_problems_is_reported_and_nothing_is_written(repo: Path) -> None:
    write_workflow(repo, when="when:\n  manaul: true\n", name="broken", file="broken")
    result = ci()
    assert result.exit_code == 1
    assert "workflows/broken.yaml" in result.output
    assert "manaul" in result.output
    assert not (repo / ".github").exists()


def test_running_it_again_replaces_the_files_it_wrote(repo: Path) -> None:
    generated(repo)
    first_line = (repo / QUICK).read_text().splitlines()[0]
    assert first_line.startswith("#")
    assert "agenteval ci" in first_line
    write_workflow(repo, when='when:\n  schedule: "0 3 * * *"\n')
    assert generated(repo)["on"] == {"schedule": [{"cron": "0 3 * * *"}]}


def test_a_file_it_did_not_write_is_not_overwritten(repo: Path) -> None:
    (repo / QUICK).parent.mkdir(parents=True)
    (repo / QUICK).write_text("name: mine\n")
    result = ci()
    assert result.exit_code == 1
    assert "agenteval-quick.yml" in result.stderr
    assert (repo / QUICK).read_text() == "name: mine\n"


@pytest.mark.parametrize(
    ("when", "triggers"),
    [
        ('  schedule: "*/5 2 * * 1-5"\n', {"schedule": [{"cron": "*/5 2 * * 1-5"}]}),
        (
            '  manual: false\n  changes:\n    - "**.py"\n    - "!docs/**"\n',
            {"push": {"paths": ["**.py", "!docs/**"]}},
        ),
    ],
)
def test_only_the_triggers_that_are_set_are_written(
    repo: Path, when: str, triggers: dict[str, Any]
) -> None:
    write_workflow(repo, when=f"when:\n{when}")
    assert generated(repo)["on"] == triggers


def test_manual_and_schedule_together_give_both_triggers(repo: Path) -> None:
    write_workflow(repo, when='when:\n  manual: true\n  schedule: "0 3 * * *"\n')
    assert set(generated(repo)["on"]) == {"workflow_dispatch", "schedule"}


def test_the_job_installs_runs_and_keeps_the_report_with_read_access_only(repo: Path) -> None:
    data = generated(repo)
    assert data["permissions"] == {"contents": "read"}
    [job] = data["jobs"].values()
    assert job["runs-on"] == "ubuntu-latest"
    assert job["timeout-minutes"] > 0
    checkout, python, install, run, upload = steps(data)
    assert checkout["uses"].startswith("actions/checkout@")
    assert python["uses"].startswith("actions/setup-python@")
    assert install["run"].strip() == "pip install -r eval/agenteval/requirements.txt"
    assert run["run"].strip() == "python eval/agenteval run workflows/quick.yaml"
    assert "env" not in run
    assert upload["uses"].startswith("actions/upload-artifact@")
    assert upload["if"] == "always()"  # a failed rule still leaves its report
    assert upload["with"]["path"].rstrip("/") == "eval/results"


def test_paths_use_the_eval_folders_name_and_the_results_setting(repo: Path) -> None:
    (repo / "checks").mkdir()
    (repo / "eval").rename(repo / "checks/evals")
    project = "project: my-agent\nagent_root: ../..\nresults: ../reports\n"
    (repo / "checks/evals/agenteval.yaml").write_text(project)
    result = CliRunner().invoke(app, ["--project", "checks/evals", "ci"])
    assert result.exit_code == 0, result.output
    data = YAML(typ="safe", pure=True).load((repo / QUICK).read_text())
    _, _, install, run, upload = steps(data)
    assert install["run"].strip() == "pip install -r checks/evals/agenteval/requirements.txt"
    assert run["run"].strip() == "python checks/evals/agenteval run workflows/quick.yaml"
    assert upload["with"]["path"].rstrip("/") == "checks/reports"


def test_the_judges_key_is_passed_from_the_secret_of_the_same_name(repo: Path) -> None:
    with (repo / "eval/agenteval.yaml").open("a") as project:
        project.write("judge:\n  model: a-judge\n  api_key_env: JUDGE_API_KEY\n")
    assert run_step(generated(repo))["env"] == {"JUDGE_API_KEY": "${{ secrets.JUDGE_API_KEY }}"}


def test_a_name_unfit_for_a_file_name_is_slugged(repo: Path) -> None:
    write_workflow(repo, name="Nightly run!")
    generated(repo, ".github/workflows/agenteval-nightly-run.yml")


def test_text_from_a_workflow_file_never_becomes_part_of_a_command(repo: Path) -> None:
    (repo / "eval/workflows/quick.yaml").unlink()
    write_workflow(repo, name='"a ${{ github.actor }}: b"', file="my $(id) run")
    data = generated(repo, ".github/workflows/agenteval-a-github-actor-b.yml")
    assert [s for s in steps(data) if "${{" in s.get("run", "")] == []
    command = shlex.split(run_step(data)["run"])
    assert command == ["python", "eval/agenteval", "run", "workflows/my $(id) run.yaml"]


@pytest.mark.parametrize(("matcher", "code"), [("equals: 1.0", 0), ("less_than: 0.5", 1)])
def test_the_run_step_fails_the_job_when_a_rule_fails_and_leaves_a_report(
    repo: Path, matcher: str, code: int
) -> None:
    (repo / "eval/agenteval").symlink_to(ROOT, target_is_directory=True)
    rule = f"  a-rule:\n    metrics:\n      gives-an-answer:\n        pass_rate:\n          {matcher}\n"
    with (repo / "eval/workflows/quick.yaml").open("a") as workflow:
        workflow.write(f"require:\n{rule}")
    command = run_step(generated(repo))["run"].strip()
    assert command.startswith("python ")
    command = shlex.quote(sys.executable) + command.removeprefix("python")
    done = subprocess.run(
        ["bash", "-e", "-c", command], cwd=repo, capture_output=True, text=True, check=False
    )
    assert done.returncode == code, done.stdout + done.stderr
    assert len(list((repo / "eval/results").rglob("report.md"))) == 1
