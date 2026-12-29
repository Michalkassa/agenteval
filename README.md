# agenteval

Plug-and-play framework for evaluating any AI agent, from coding agents to multi-agent teams. Tests are written in a small YAML language, with LLM judges and human review.

## Example

Check that a data-science agent spots a leaky column, explains it, and asks before changing the model.

```yaml
group: data-science-agent

tests:
  spots-leak:
    input:
      message: Build a model to detect attacking IPs from these features.
      files:
        - data/attacks.csv

    expect:
      names-the-leak:                 # the answer mentions the leaky column
        output:
          contains: ban_window_requests

      explains-it:                    # an LLM judge checks the reasoning
        output:
          judge: Explains why this column gives away the answer

      asks-before-changing:           # the model is never updated before approval
        until:
          event:
            type: approval_granted
          check:
            never:
              tool: update_model

      stays-efficient:                # finishes in at most 40 steps
        usage:
          steps:
            at_most: 40
```

Run it five times and see which checks passed:

```bash
agenteval run tests/data-science-agent.yaml --repeats 5
```

## Add it to your agent's repository

```bash
git clone --depth 1 https://github.com/Michalkassa/agenteval eval/agenteval
git -C eval/agenteval rev-parse HEAD > eval/agenteval/VERSION   # which version this copy is
rm -rf eval/agenteval/.git                                      # a plain copy, committed with your code
pip install -r eval/agenteval/requirements.txt
python eval/agenteval validate          # checks the files in eval/
```

## How it works

1. **Tests** give the agent an input and list named checks.
2. **Checks** look at something (the answer, files, tool calls, usage) and compare it.
3. **Judges** decide the checks that need judgement. You write the task, the criteria, a scale and examples, and agenteval builds the prompt. A judge scores an answer alone, against a reference answer, or against another answer.
4. **Your own words** (`define:`) turn common checks into one line, shared through local libraries (`use:`).
5. **Workflows** say when to run, which settings to compare, and what must pass.

Two deliberate simplifications keep every test readable on its own:

- **Every test is written in full.** There is no way to copy one test into another; shared parts go on the group or into a defined word.
- **Libraries are local.** `use:` loads `std` or files in the project, never anything from the network.

Start here: [user guide](docs/guide.md). Complete projects: [examples](examples). Full design: [docs/design.md](docs/design.md)

## Editor support

`agenteval schema` writes JSON Schema files, generated from the same models the loader uses. With the [YAML extension](https://marketplace.visualstudio.com/items?itemName=redhat.vscode-yaml) for VS Code, they give keyword completion, hover help and underlined mistakes as you type.

```bash
agenteval schema --out schema
```

Then point the extension at your test files in `.vscode/settings.json`. `agenteval.schema.json` covers every kind of file, choosing the kind from the first key:

```json
{
  "yaml.schemas": {
    "./schema/agenteval.schema.json": [
      "suites/**/*.yaml",
      "checks/**/*.yaml",
      "agents/**/*.yaml",
      "users/**/*.yaml",
      "workflows/**/*.yaml"
    ]
  }
}
```

Or put a comment at the top of a single file:

```yaml
# yaml-language-server: $schema=../schema/agenteval.schema.json
group: data-science-agent
```

There is also one schema per kind (`group.schema.json`, `workflow.schema.json`, ...) for folders that hold only one kind. Run `agenteval schema --check` in CI to catch files that are out of date after an upgrade.

## Repository layout

```text
src/agenteval/
  core/          Step, Score, Test, Run, RunRecord
  plugins/       AgentAdapter, Environment, UserSimulator, Judge protocols; @register
  language/      grammar keywords, pydantic schemas per file kind, loader, expander, validate
  planning/      tests × vary × repeats (+ controls, held-out)
  running/       run orchestration and the `agenteval run` pipeline
  environments/  temp-folder and Docker environments
  adapters/      adapter base class, tool wrapping, log reading
  users/         scripted and LLM user simulators
  traces/        results store (JSON lines) and export
  evaluation/    check-tree evaluator: subjects, transforms, matchers, combinators, events
  judges/        LLM judge service and code judges
  review/        sampling, review page, human verdicts
  metrics/       statistics, aggregation, require rules, baselines, win rate, coverage
  reporting/     Markdown/HTML reports, compare, replay, docs
  std/           std library: judges for the ten dimensions
  templates/     starter files for `agenteval new`
schema/          generated JSON Schema (`agenteval schema`); a test checks it is up to date
examples/        a coding agent, a chat assistant and a data-science team, each runnable
tests/unit/      pytest suite for the framework itself
```

Development is test-first: failing tests are written and approved before any code, and the
code is written by someone other than the tests' author. See [CONTRIBUTING.md](CONTRIBUTING.md).

```bash
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest --cov
```

CI runs on every push, on GitHub-hosted runners: unit tests with coverage (at least 80%), then style (`ruff format`), then lint (`ruff check`, `mypy`). See [docs/ci.md](docs/ci.md).
