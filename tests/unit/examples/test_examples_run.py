"""Each example project validates and runs end to end with its stub agent (design 4.3, 11, #80).

Every test works on a copy, through the command line in its own process, so nothing is
written into `examples/` and no example's `adapter` module is left for the next. The judge
is a stub on this machine that always gives the best level of the scale it is shown.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest
from ruamel.yaml import YAML

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
NAMES = ("meta-statistician", "coding-agent", "chat-assistant")
QUICK = "workflows/quick.yaml"

each_example = pytest.mark.parametrize("name", NAMES)
Copy = Callable[[str], Path]


def example(name: str) -> Path:
    assert (EXAMPLES / name).is_dir(), f"there is no examples/{name}"
    return EXAMPLES / name


def edit(path: Path, change: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    """Replace the top-level settings `change` returns in a YAML file."""
    assert path.is_file(), f"the example has no {path.name}"
    yaml = YAML(typ="rt")  # keeps the order and the style agenteval checks
    data = yaml.load(path.read_text())
    data.update(change(data))
    with path.open("w") as out:
        yaml.dump(data, out)


def best_level(prompt: str) -> str:
    """The last level of the scale a judge's prompt lists, worst first."""
    levels = prompt.split("Scale, worst first:\n", 1)[1].split("\n\n", 1)[0]
    return levels.splitlines()[-1].removeprefix("- ").split(": ")[0]


@pytest.fixture
def judge() -> Iterator[tuple[str, list[str]]]:
    """The url of the stub judge server, and the prompts it got."""
    prompts: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            prompts.append(request["messages"][0]["content"])
            verdict = json.dumps({"reason": "Stub.", "verdict": best_level(prompts[-1])})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": verdict}}]}).encode())

        def log_message(self, *args: Any) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", prompts
    server.shutdown()
    server.server_close()


@pytest.fixture
def copy(tmp_path: Path, judge: tuple[str, list[str]]) -> Copy:
    """Copies an example by name, alone in a folder of its own, with the stub as its judge."""

    def make(name: str) -> Path:
        project = tmp_path / f"{name}-repo" / name
        ignored = shutil.ignore_patterns("results", "__pycache__")
        shutil.copytree(example(name), project, ignore=ignored)
        edit(
            project / "agenteval.yaml",
            lambda data: {"judge": {**(data.get("judge") or {}), "url": judge[0]}},
        )
        return project

    return make


def agenteval(project: Path, *args: str) -> tuple[int, list[str]]:
    """The exit code and the lines `agenteval --project <project> <args>` prints."""
    command = [sys.executable, "-m", "agenteval", "--project", str(project), *args]
    done = subprocess.run(
        command, cwd=project.parent, capture_output=True, text=True, check=False, timeout=300
    )
    return done.returncode, (done.stdout + done.stderr).splitlines()


def controls(project: Path) -> list[str]:
    workflow = YAML(typ="safe", pure=True).load((project / QUICK).read_text())
    return list(workflow.get("controls") or [])


def real_errors(lines: list[str]) -> list[str]:
    """Lines of the real agent's runs that ended in an error, not a pass or a fail."""
    return [line for line in lines if line.startswith("error") and "@control:" not in line]


def rules(lines: list[str]) -> list[tuple[str, str]]:
    """The result (`pass`, `fail`, `error` or `skip`) and the line of every require rule."""
    return [(line.split()[0], line) for line in lines if re.match(r"\w+ +require ", line)]


@each_example
def test_an_example_is_a_full_eval_folder(name: str) -> None:
    folder = example(name)
    parts = ("agenteval.yaml", "adapter.py", "agents", "users", "suites", QUICK)
    assert [part for part in parts if not (folder / part).exists()] == []
    assert (folder / "tasks").is_dir() or (folder / "data").is_dir()


@each_example
def test_an_example_validates(name: str, copy: Copy) -> None:
    code, lines = agenteval(copy(name), "validate")
    assert code == 0, "\n".join(lines)
    assert lines[-1].startswith("No problems in ")


@each_example
def test_the_quick_workflow_passes_its_rules_and_catches_every_control(
    name: str, copy: Copy
) -> None:
    project = copy(name)
    code, lines = agenteval(project, "run", QUICK)
    output = "\n".join(lines)
    assert code == 0, output
    assert real_errors(lines) == []
    decided = [result for result, line in rules(lines) if "needs held-out tests" not in line]
    assert decided and set(decided) == {"pass"}, output
    caught = [line.split()[1] for line in lines if line.startswith("caught ")]
    assert caught and caught == controls(project), output
    [report] = [line.removeprefix("Report: ") for line in lines if line.startswith("Report: ")]
    assert (project / report).is_file()


@each_example
def test_the_quick_workflow_passes_with_held_out_tests(name: str, copy: Copy) -> None:
    code, lines = agenteval(copy(name), "run", QUICK, "--held-out")
    assert code == 0, "\n".join(lines)
    assert real_errors(lines) == []
    assert {result for result, _ in rules(lines)} == {"pass"}


@each_example
def test_a_broken_agent_in_place_of_the_real_one_fails_the_workflow(name: str, copy: Copy) -> None:
    project = copy(name)
    assert controls(project), "the workflow has no controls"
    edit(project / QUICK, lambda workflow: {"agent": workflow["controls"][0]})
    code, lines = agenteval(project, "run", QUICK)
    output = "\n".join(lines)
    assert code == 1, output
    assert real_errors(lines) == []  # it fails its checks, rather than not running at all
    assert [line for line in lines if line.startswith("fail ") and "@control:" not in line], output


def test_at_least_one_example_has_held_out_tests(copy: Copy) -> None:
    plans = (agenteval(copy(name), "plan", QUICK) for name in NAMES)
    assert any("add --held-out" in line for _, lines in plans for line in lines)


def test_at_least_one_example_asks_a_judge(copy: Copy, judge: tuple[str, list[str]]) -> None:
    for name in NAMES:
        agenteval(copy(name), "run", QUICK)
    assert judge[1]


@each_example
def test_the_readme_names_the_command_that_runs_the_example(name: str) -> None:
    readme = example(name) / "README.md"
    assert readme.is_file(), f"examples/{name} has no README.md"
    assert re.search(r"agenteval\b.* run .*workflows/quick\.yaml", readme.read_text())


@each_example
def test_an_example_imports_only_agenteval_and_the_standard_library(name: str) -> None:
    sources = list(example(name).rglob("*.py"))
    allowed = {"agenteval", *sys.stdlib_module_names, *(path.stem for path in sources)}
    imported: set[str] = set()
    for node in (node for path in sources for node in ast.walk(ast.parse(path.read_text()))):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            imported.add(node.module.split(".")[0])
    assert imported - allowed == set()


def test_no_example_mentions_the_d2_runner() -> None:
    files = [path for path in EXAMPLES.rglob("*") if path.is_file() and path.suffix != ".pyc"]
    assert [
        str(path.relative_to(EXAMPLES)) for path in files if b"d2.runner" in path.read_bytes()
    ] == []


def test_the_coding_agent_behaves_the_same_in_a_container(docker: None, copy: Copy) -> None:
    project = copy("coding-agent")
    assert (project / "agent" / "stub_agent.py").is_file()
    decided = r"(pass|fail|error|skip|caught|missed|warning) "
    printed = []
    for container in ({}, {"container": {"image": "python:3.13-slim"}}):
        for agent in (project / "agents").glob("*.yaml"):
            edit(agent, lambda _, settings=container: settings)  # type: ignore[misc]
        code, lines = agenteval(project, "run", QUICK)
        assert code == 0, "\n".join(lines)
        printed.append([line for line in lines if re.match(decided, line)])
    assert printed[0] == printed[1]
    assert [line for line in printed[0] if line.startswith("warning")] == []
    assert len([line for line in printed[0] if line.startswith("caught ")]) == 2
