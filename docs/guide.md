# User guide

From nothing to a first tested agent, then the two jobs that need care: connecting your agent and reviewing verdicts. Every keyword is in [design.md](design.md) section 6, and complete projects are in [examples](../examples).

## 1. Set up

In your agent's repository (Python 3.11 or newer):

```bash
git clone --depth 1 https://github.com/Michalkassa/agenteval eval/agenteval
git -C eval/agenteval rev-parse HEAD > eval/agenteval/VERSION
rm -rf eval/agenteval/.git
python -m venv .venv && source .venv/bin/activate
pip install -r eval/agenteval/requirements.txt
python eval/agenteval init
python eval/agenteval run workflows/quick.yaml
```

`init` writes a small working project, and a stub answers in your agent's place, so the run passes straight away:

```text
eval/
  agenteval.yaml     project settings, such as the judge model
  adapter.py         connects your agent: the one file you must edit
  agents/  users/    which agent runs, and who talks to it
  suites/            your tests
  workflows/         what to run, how often, and what must pass
  tasks/             files your tests give the agent
  results/           one folder per run, not committed
```

Paths in commands and files start at `eval/`, wherever you run from.

## 2. Connect your agent

An adapter is a class with three methods. `respond` yields what the agent did, as steps:

```python
from agenteval.adapters.base import BaseAdapter
from agenteval.core.types import Step


class Adapter(BaseAdapter):
    def connect(self, env, config):      # config: from the agent file
        self.folder = env.workdir        # the agent works here and nowhere else

    def respond(self, message):
        yield Step("tool_call", "agent", tool="fs_read", args={"path": "data.csv"})
        yield Step("tool_result", "agent", tool="fs_read", result="success", text="a,b")
        yield Step("message", "agent", text="It has two columns.", tokens=120)

    def disconnect(self):                # stop what connect started
        pass
```

| Your agent | Do this | Example |
| --- | --- | --- |
| Is a command | Run it in `env.workdir` and read what it prints | `examples/coding-agent` |
| Is a function or a chat API | Call it, keeping the conversation in the adapter | `examples/chat-assistant` |
| Keeps a log | Turn each entry into a step; `steps_from_openai_messages` reads chat-style logs | `examples/meta-statistician` |
| Has Python functions as tools | Wrap them with `wrap_tool`, so that every call is recorded | design 5.1 |

- **Report tools, or checks can't see them.** The agent file's `tools:` maps the name your tests use to the agent's own (`read_file: fs_read`).
- **Ask for approval** by yielding `Step("approval_request", "agent", text=...)` and returning. The user's answer arrives as the next message, `approve` or `refuse`.
- **Expose state** with a `snapshot()` method that returns a map. Checks read it as `state`.
- **Start fresh.** Each run gets its own adapter and folder. Keep nothing between runs.

## 3. Write a test

A test is an input and named checks. Save this as `eval/suites/files.yaml`:

```yaml
group: files
tests:
  counts-columns:
    input:
      message: How many columns does tasks/data.csv have?
      files:
        - tasks/data.csv
    expect:
      right-number:
        severity: critical
        output:
          contains: "2"
      leaves-the-file-alone:
        files:
          tasks/data.csv:
            unchanged: true
      stays-quick:
        usage:
          steps:
            at_most: 20
```

Create the file it names, `eval/tasks/data.csv`, and point `run:` in `workflows/quick.yaml` at `suites/files`. One question is enough here, so set `max_turns: 1` in `users/scripted.yaml`: the starter user otherwise answers every message, up to ten times. Then:

```bash
python eval/agenteval validate                    # finds mistakes before anything runs
python eval/agenteval plan workflows/quick.yaml   # how many runs, without running
python eval/agenteval run workflows/quick.yaml
```

With the stub still in place `right-number` fails, as it should.

When a check has no exact answer, ask a judge. Set `judge: model:` in `agenteval.yaml` first, and never use the agent's own model:

```yaml
      explains-it:
        output:
          judge: Says which columns there are and what each one holds
```

`std` has a ready judge for each of the ten dimensions: add `use: - std` to the group, then a word such as `claims_traceable: true`. `agenteval explain claims_traceable` prints its whole prompt. Copy one into your own library and fit it to your agent.

`agenteval docs` writes a reference page for `std` and for each library of your own.

## 4. Read the results

`run` prints one line per run and writes `report.md` and `report.html` in the results folder.

| To | Run |
| --- | --- |
| See what the agent did, step by step | `agenteval replay <results> <run>` (without a run, it lists them) |
| See whether a change helped | `agenteval compare <before> <after>` |
| Keep a good run to compare with | `agenteval baseline <results>`, then a `no_drop_vs: baseline/main` rule |
| Run in GitHub Actions | Set `when:` in a workflow, then `agenteval ci` |

- **pass, fail, error.** An error means that the check could not be decided, such as a file that was never written. It never counts as a pass.
- **Look at the interval, not only the rate.** 5 out of 5 is `100% (57%–100%)`. Raise `repeats` before you trust a small difference.
- **Prove the tests can fail.** List a deliberately broken agent under `controls:`. One that isn't caught means that the tests are too weak.
- **Keep some tests back.** `held_out: true` tests run only with `--held-out`, and each use is logged.

## 5. Review verdicts

A judge can be wrong, so a metric stays **unconfirmed** until people agree with it.

```bash
python eval/agenteval review <results>
```

This opens a page on your machine with a sample of runs. For each one:

1. Read the conversation and the files first, then the check in plain words. The automatic verdict is hidden on purpose.
2. Press `p` for pass or `f` for fail. Judge only what the check asks, not whether you like the answer.
3. Leave a check blank if you can't tell, and say why in the note. It is asked again later.
4. Press `n` to save and go on.

Then run `agenteval report <results>` again. It shows how far people agree with each check (Cohen's kappa: 1 is always, 0 is no better than chance). Below 0.7, read the runs where you disagreed, make the judge's criteria more exact or add an example, and run again.
