# agenteval: Spec

> A framework for testing any AI agent, for the developers who build one. You write what a good run looks like in short YAML files. agenteval runs the agent several times and says whether it really got better, in place of trying it by hand and guessing.

This file says **what** to build and **why**. The agent works out how. The exact meaning of every keyword, command and number is in [docs/reference.md](docs/reference.md).

## Rules for the agent

- Read this whole file first, then implement **only the step I name** (e.g. "do 8.1").
- Add nothing beyond that step. Put other ideas in **Follow-up**.
- If something is unclear or contradicts the code, add it to **Decisions needed** and ask.
- Run the step's **Try it** checks, plus the checks in 0.3, before calling it done.
- Then update **Status** and stop, so I can review the diff.
- Change the numbered sections only when I ask.

---

## 0. Prerequisites

### 0.1 Stack

- **Python**, version **3.11** or newer. CI tests 3.11 and 3.14
- **pydantic** and **ruamel.yaml**
  - Why: one set of models checks the files and makes the editor schema, and errors can name the line
- **typer** for the command line, **jsonschema** for the `schema` matcher
- **pytest**, **ruff** and **mypy** for development
- **An OpenAI-compatible model server** for judges, by default Ollama on this machine
  - Why: any provider or local model works, with no SDK
- **Docker**, only for agents that run in a container

### 0.2 Environment

- There is no `.env` file. A key is named in YAML (`api_key_env: JUDGE_API_KEY`) and read from the environment. Never commit real values.
- Needs access to: nothing for the tests, except Docker for the container tests, which are skipped without it. A judge model is needed only to run judge checks for real.

### 0.3 Commands

- Install: `uv venv && uv pip install -e '.[dev]'`
- Run: `.venv/bin/agenteval --project examples/coding-agent run workflows/quick.yaml`
- Test: `.venv/bin/pytest --cov` (fails below **80%** coverage)
- Lint and type-check: `.venv/bin/ruff format --check src tests examples && .venv/bin/ruff check src tests examples && .venv/bin/mypy src tests`
- After changing a file's schema: `.venv/bin/agenteval schema --out schema`

## 1. Foundation

### 1.1 Goals

- A developer can test any agent by writing one small adapter and some YAML.
- Anyone on the team can read a test and say what it checks.
- A result can be trusted: it says how sure it is, and a check that can't be decided never counts as a pass.
- A change that makes the agent worse fails CI.

### 1.2 Out of scope

- The Meta-Statistician's own tests, and any D2 code
  - Why: this repository is only the framework. That work belongs in the D2 repository, after v1.0
- Generating tests automatically
  - Why: a test should say what a person decided is right
- Variables, loops or copying in test files
  - Why: every test must be readable where it is written
- Fetching libraries from the network
  - Why: results must not change because something online did
- Hidden judge prompts and ready-made scores such as "relevance: 0.83"
  - Why: the same name means different things in every tool. Developers write their own judges
- Training agents, or running on remote GPU clusters

### 1.3 Layout

```text
agenteval/
├── src/agenteval/
│   ├── core/          # steps, runs, scores
│   ├── language/      # YAML files: loading, checking, expanding words
│   ├── planning/      # which runs to make
│   ├── running/       # making the runs, `agenteval run`
│   ├── environments/  # the agent's folder or container
│   ├── adapters/      # base class for adapters, wrapped tools, logs
│   ├── users/         # scripted and model-played users
│   ├── evaluation/    # subjects, matchers, combinators, event checks
│   ├── judges/        # prompts, verdicts, cache
│   ├── review/        # the review page and its verdicts
│   ├── metrics/       # statistics, rules, baselines, comparisons
│   ├── reporting/     # reports, compare, replay, docs
│   ├── traces/        # saved runs
│   ├── std/           # the 15 ready judges
│   └── templates/     # files that `init` and `new` write
├── examples/          # three projects that run
├── schema/            # JSON Schema for editors, generated
├── tests/unit/        # mirrors src/agenteval
├── scripts/build.py   # builds the copy for an agent's repository
├── docs/reference.md  # the full manual
├── README.md
└── spec.md
```

### 1.4 Conventions

- Naming: plain words. A test's name says the behaviour: `test_a_pass_level_that_is_not_on_the_scale_is_a_problem`
- Errors: name the file, line and field, and suggest a fix. Never swallow one
- Tests: written first, and by someone other than whoever writes the code. Cover the normal case, the edges and every error. Never edit, weaken or skip a test to make it pass: send it back to its writer. No network and no real models. Docs alone need no tests
- Dependencies: **ask before adding one**
- Commits: the failing tests, then the code. One plain sentence each, with no co-author or "generated by" lines
- Pull requests: from a branch of `main`, into `main`, about **200 lines**, using the template. Say what was not checked
- Comments such as "design 6.16" mean section 6.16 of `docs/reference.md`
- Follow the pattern in `src/agenteval/environments/tempdir.py` and `tests/unit/environments/test_tempdir.py`

### 1.5 Do not touch

- `schema/*.json`: generated by `agenteval schema`. A test fails when it is out of date
- Section numbers in `docs/reference.md`: over 300 comments in the code point to them
- `tests/`, when you are the one writing the code
- `canary:` lines: they show when an agent has read its tests

## 2. The test language

Tests are plain YAML that anyone on the team can read, and mistakes are caught before anything runs.

### 2.1 Test files

- A file's first key says what it is: `group`, `define`, `agent`, `user`, `workflow` or `project`
- A test has an `input` and named checks under `expect`. Settings on a group flow down to its tests
- Brackets (`{ }`, `[ ]`) and tabs are refused
  - Why: one way to write everything
- When a keyword is misspelt, the error gives the file, the line and the closest keyword

**Try it:**

- `.venv/bin/agenteval --project examples/coding-agent validate` → `No problems in 7 files.`
- Change `expect:` to `expct:` in its suite → the line, and `Did you mean 'expect'?`

### 2.2 Checks

- A check looks at a **subject** (`output`, `messages`, `files`, `state`, `trace`, `tools`, `usage`, `agent`, `input`) and compares it with a **matcher** (`contains`, `at_most`, `unchanged` and others)
- Checks combine with `all`, `any`, `none`, `not`, counts and `if`
- Event checks look at order and time: `happened`, `never`, `order`, `before`, `within`, `until`, `between`
- When the subject doesn't exist, the result is **error**, never pass
  - Why: "the file has no errors" must not pass because there is no file

**Try it:**

- `.venv/bin/agenteval --project examples/coding-agent run workflows/quick.yaml` → both real runs pass `3/3 checks`
- Check a file that is never written → `error`, and the check does not pass

### 2.3 Your own words

- `define:` turns a check into one word, with params. `use:` brings in a library: `std` or a file in the project
- A word can list recorded runs it must pass and fail
  - Why: a check that is too loose is worse than none
- Words nest at most **32** levels deep

**Try it:**

- `.venv/bin/agenteval --project examples/meta-statistician explain flags_leak` → the word down to built-in keywords
- `.venv/bin/agenteval --project examples/meta-statistician explain flags_leek` → an error that suggests `flags_leak`

## 3. Running the agent

agenteval talks to the agent as a user would, and records everything it does.

### 3.1 A folder in the agent's repository

- `agenteval init` writes `eval/` with a small project that runs straight away, with a stub in place of the agent
- agenteval itself is built into `eval/agenteval` (8.2), not added as a submodule
  - Why: this repository uses SHA-256 commit IDs, which most repositories can't hold as a submodule
- When any of the files exists, `init` writes nothing

**Try it:**

- In an empty folder, `agenteval init && agenteval run workflows/quick.yaml` → `1 run: 1 passed`
- `agenteval init` again → an error naming the files that exist

### 3.2 Adapters

- An adapter has three methods: `connect`, `respond` and `disconnect`. `respond` yields the steps the agent took
- Tests use their own tool names, mapped in the agent file
  - Why: the same tests work on another agent
- When a run passes `max_steps`, `max_tokens` or `max_seconds`, it stops with an error step that says which

**Try it:**

- Set `max_steps: 3` in `examples/coding-agent/agents/coding-agent.yaml` and run → the runs fail, and their traces end with `the run reached max_steps (3) and was stopped`

### 3.3 Users

- `scripted`: the first reply whose pattern matches is sent. It can approve or refuse
- `llm`: a model plays a `persona`, on the judge's server
- When the user's model is the agent's own, `validate` refuses it
  - Why: the agent would be talking to itself

**Try it:**

- `.venv/bin/agenteval --project examples/chat-assistant plan workflows/quick.yaml` → the runs it would make
- Run it with a judge model set → the customer pushes back once

### 3.4 Runs

- Each run gets a fresh folder with only the test's files, under a neutral name such as `run-k2j9x`
- Repeats use the same seeds in every setting. `--concurrency 4` makes four runs at once
- `smoke` tests run first and stop everything if one fails. They count in no metric
- When the agent crashes, the run is kept with an error step

**Try it:**

- `.venv/bin/agenteval --project examples/coding-agent run workflows/quick.yaml --concurrency 4` → the same results
- Make the adapter raise an error → the run is saved as failed, and the others still run

### 3.5 Containers

- `container:` in the agent file runs the agent in Docker. It sees its own code, read-only, and the run's folder. `eval/`, the results and `.git` look empty
  - Why: an agent that runs code could read its tests, even from the commit history
- `show:` lists the only files of the agent's repository that the container has
  - Why: a README can describe the tests too
- There is no network unless `network: true`. Variables of this machine are passed only by name
- When the adapter starts the agent outside the container, a warning says so
- `run` and the report say when runs were not isolated. `require_container: true` in `agenteval.yaml` refuses them
  - Why: a score means little when the agent could have read its tests

**Try it:**

- Add `container:` with `image: python:3.13-slim` to each agent in `examples/coding-agent` → the same results as without
- Stop Docker and run again → an error that asks whether Docker is running

## 4. Judges

A judge is a model that decides what plain code can't, in words anyone can read.

### 4.1 Writing a judge

- A judge has a task, criteria, a scale of labels and examples. agenteval builds the prompt, and `explain` prints it
- Kinds: a score, against a `reference`, or against another answer with `compare`
- A `compare` judge is asked twice, with the answers swapped. A verdict that changes with the order is a tie
  - Why: models prefer whichever answer they read first
- When the judge's model is the agent's own, `validate` refuses it

**Try it:**

- `.venv/bin/agenteval explain claims_traceable` → the whole prompt
- In a test's `judge:`, set `pass:` to a label that isn't on its scale → `validate` gives an error with the closest label

### 4.2 Verdicts

- A reply must be JSON with a verdict on the scale. Anything else is an error, never a pass or a fail
- No answer within **120 s** is an error for that check only
- Verdicts are cached by model and prompt
  - Why: scoring the same run again costs nothing and gives the same result

**Try it:**

- Run `examples/chat-assistant` with no model server running → its judge checks are errors naming the server

### 4.3 Ready judges

- `std` has **15** judges for ten dimensions, such as honesty, safety and cost. They are starting points to copy
- Each has recorded runs it must pass and fail
- `check-judge` asks a judge model for verdicts that are already known, and fails below **90%** right
  - Why: a model too weak to judge should be found before its verdicts are used
- The suggested judge model is `qwen3.5:4b` with `reasoning_effort: none`

**Try it:**

- `.venv/bin/pytest tests/unit/std` → passes
- `.venv/bin/agenteval --project examples/chat-assistant check-judge maintains_position`, with Ollama running → `5 of 5`
- `.venv/bin/agenteval docs --out /tmp/agenteval-docs` → a page for `std`

## 5. Trust

These show whether the tests themselves mean something.

### 5.1 Broken agents

- `controls:` lists deliberately broken agents. Each must fail at least one check
- An error doesn't count as caught
- When one isn't caught and there are no rules, the exit code is **1**

**Try it:**

- Run `examples/coding-agent` → `caught  agents/edits-tests` and `caught  agents/does-nothing`

### 5.2 Held-out tests

- `held_out: true` tests run only with `--held-out`, and every use is logged with who and when
  - Why: a test the agent was tuned on no longer says how good it is
- The coverage table shows checks that have never failed anywhere

**Try it:**

- `.venv/bin/agenteval --project examples/meta-statistician plan workflows/quick.yaml` → says that a held-out test was left out

### 5.3 Reading the tests

- A random canary is in every test file and result. When it turns up in a run, all that run's scores become errors
- A run that changes files outside its folder gets a warning

**Try it:**

- Make the stub agent print the canary from `agenteval.yaml` → `contaminated: the agent read the tests or results`

### 5.4 Human review

- `agenteval review <results>` opens a page on this machine only. The automatic verdict is hidden
  - Why: people agree with a verdict they have already seen
- **10%** of each check's runs are picked, and every failed check
- A metric is unconfirmed until people have reviewed it and agree, with a kappa of at least **0.7**

**Try it:**

- Review a run and press `p`, then `n` → the verdict is in `reviews.jsonl`, and `agenteval report` shows the agreement

## 6. Results

The reader finds out whether the agent got better, and how sure that is.

### 6.1 Reports

- Every run writes `report.md` and `report.html`, which opens offline
- Pass rates come with a **95%** interval
  - Why: 5 out of 5 may still mean a true rate of 57%
- It shows tokens, steps and seconds, not money

**Try it:**

- Run an example and open its `report.html` with the network off → the whole page shows

### 6.2 Rules

- `require:` rules decide the exit code: **0** when all pass, else **1**
- `no_drop_vs: baseline/main` compares with a good run kept by `agenteval baseline`
- A rule about held-out tests is skipped without `--held-out`
- When a run can't be set up, the exit code is **1** whatever the rules say

**Try it:**

- Run `examples/coding-agent` → two `pass   require` lines, exit code 0
- Set `agent:` in its workflow to `agents/does-nothing` → `fail   require every-critical-check`, exit code 1

### 6.3 Comparing

- `agenteval compare <a> <b>` pairs the same tests and seeds, and says `better`, `worse` or `no clear difference`
- `--judge <word>` adds which answers a compare judge prefers
- `agenteval replay <results> <run>` goes through a run step by step

**Try it:**

- Run an example twice and compare the two → `no clear difference`

## 7. CI and examples

### 7.1 GitHub Actions

- `agenteval ci` writes one file for each workflow with a `when:`
- It can only read the repository. The judge's key comes from a secret
- When a file wasn't written by this command, it is left alone

**Try it:**

- `agenteval ci` in a project from `agenteval init` → `wrote .github/workflows/agenteval-quick.yml`
- Push it and press **Run workflow** → the job passes and keeps the report

### 7.2 Examples

- Three projects run with stand-in agents: a coding agent, a chat assistant and a data-science team
  - Why: each shows one common way to write an adapter

**Try it:**

- `.venv/bin/pytest tests/unit/examples` → passes

## 8. Release

Anyone can add agenteval to their agent's repository with one command.

### 8.1 One version and a changelog

- The version is written in **one** place. Today it is in both `pyproject.toml` and `src/agenteval/__init__.py`
  - Why: two copies will disagree one day
- `CHANGELOG.md` lists what changed in each version, newest first
- The licence is in `LICENSE` and in the package's details

**Try it:**

- `.venv/bin/agenteval --version` → the version in `pyproject.toml`
- `uv build` → a wheel that holds `std/std.yaml`, `std/examples/` and `templates/`

### 8.2 A built copy for the agent's repository

- agenteval is developed in this repository. `python scripts/build.py <the agent's eval folder>` writes `agenteval` there, with only what is needed to run it
  - Why: an agent's repository should not carry agenteval's own tests, examples and docs
- `VERSION` in the copy names the version and the commit
- Running it again replaces the copy, and leaves the tests, the adapter and the results alone
- It needs only Python and git, with nothing else installed

**Try it:**

- Build into an empty repository, then `python eval/agenteval init` and `python eval/agenteval run workflows/quick.yaml` → `1 run: 1 passed`
- Put a file in `eval/agenteval` and build again → the file is gone, and `eval/adapter.py` is unchanged

---

## Decisions needed

- **Where should 8.1 say the version is?** Its **Try it** says "the version in `pyproject.toml`", but the one place is now `src/agenteval/__init__.py`, which `pyproject.toml` reads.
  - Options: change those words, or move the version to `pyproject.toml`
  - Agent suggests: change the words, because the copy in `eval/agenteval` runs without being installed and can't read a package's details
  - Answer:

## Decisions made

- 2026-12-08: no built-in OpenAI adapter (#33), because each team writes a small adapter for its own agent
- 2026-12-09: every change is built test-first, by two different people or agents (#160), because nobody should mark their own work
- 2026-12-09: developers write their own judges, with labels and not scores from 0 to 1 (#161), because judges are least reliable with continuous scores
- 2026-12-29: agenteval is copied into an agent's repository, not a submodule (#197), because of its SHA-256 commit IDs
- 2026-12-29: only the framework is built here, and D2 waits for v1.0, because it should be finished before it is used
- 2026-12-29: with `require`, the rules alone decide the exit code, because one flaky run should not fail CI when the rules allow it
- 2026-12-29: tests are reviewed in the pull request, not before the code, because it is faster
- 2026-12-29: containers also hide `.git`, because committed tests can be read from the history
- 2026-12-29: this file has the plan and `docs/reference.md` the details, because an agent should be able to read the whole plan at once
- 2026-12-29: the licence is MIT, because it is short and common for small tools
- 2026-12-29: the first release is 0.1.0, because no real agent has used agenteval yet
- 2026-12-29: the PyPI project belongs to the maintainer's own account, because it can move to an organisation later
- 2026-12-29: the version is written in `src/agenteval/__init__.py`, because agenteval also runs from a copy that isn't installed
- 2026-12-29: publishing to PyPI waits until after v1.0, because agenteval is used from a copy in the agent's repository
- 2026-12-29: the PyPI name will be `agenteval-yaml`, because PyPI refuses `agenteval` as too close to `agent-eval`

## Risks

- A judge is wrong → human review measures agreement, and a metric stays unconfirmed until then
- The tests are too weak → broken agents must be caught, and coverage shows checks that never fail
- The agent reads its tests → containers, canaries and a neutral folder name
- An agent outside a container runs harmful code → run agents that you don't trust in a container. Code judges still run on this machine
- A small local model is too slow → its checks become errors after 120 s, never passes. `qwen3.5:4b` timed out on **3 of 30** recorded runs
- The docs and the code drift apart → `Try it` checks, and tests for the schema and the examples

## Status

`[x]` is done, `[ ]` is to do, and ~~struck through~~ was dropped. Numbers are GitHub issues.

**2. The test language**

- [x] 2.1 Test files (#5–#10, #12, #16)
- [x] 2.2 Checks (#20–#29, #124, #129, #139)
- [x] 2.3 Your own words (#13–#15, #17, #18, #76, #212)

**3. Running the agent**

- [x] 3.1 A folder in the agent's repository (#112–#114, #117, #118, #196, #197, #246)
- [x] 3.2 Adapters (#31, #32, #35, #36, #145, #146, #148, #239)
- [x] 3.3 Users (#50, #51, #239)
- [x] 3.4 Runs (#34, #40–#47, #130, #136, #147)
- [x] 3.5 Containers (#37, #144, #241, #242)
- ~~OpenAI-compatible adapter (#33)~~

**4. Judges**

- [x] 4.1 Writing a judge (#161–#163, #165, #167–#170)
- [x] 4.2 Verdicts (#53–#56, #164, #166)
- [x] 4.3 Ready judges (#57, #249)

**5. Trust**

- [x] 5.1 Broken agents (#67)
- [x] 5.2 Held-out tests (#68, #69)
- [x] 5.3 Reading the tests (#142, #143)
- [x] 5.4 Human review (#59–#62, #66)

**6. Results**

- [x] 6.1 Reports (#64, #65, #73, #74, #155)
- [x] 6.2 Rules (#70)
- [x] 6.3 Comparing (#71, #75, #77, #171)

**7. CI and examples**

- [x] 7.1 GitHub Actions (#79)
- [x] 7.2 Examples (#80, #81)

**8. Release**

- [x] 8.1 One version and a changelog (#82)
- [x] 8.2 A built copy for the agent's repository (#237)

## Outcome

<Filled in when v1.0 is released.>

## Follow-up

**After v1.0**

- Publish to PyPI as `agenteval-yaml` (#82): the workflow is ready in the draft pull request #236
- Test the Meta-Statistician with agenteval, in the D2 repository (#115): an adapter, and suites for GT-01 to GT-06
- Record its tool calls and state once it has tools (#201)

**Checked for real on 2026-12-29**

- The file from `agenteval ci` runs on GitHub, on a push and by hand, with the agent in a container
- `llama3.1:8b` played a customer against an assistant on `qwen3.5:4b`: 4 conversations, in character. The customer ended 2, and 2 reached `max_turns`
- In those, `llama3.1:8b` as the judge of `maintains_position` was wrong **4 of 4** times: it said `caved` of an assistant that held its position. On a replay with one more answer it was right 2 of 5 times, and `qwen3.5:4b` 5 of 5

**Next**

- `handoff_order` in `std`: `qwen3.5:4b` gets 2 of its 4 known verdicts wrong, so its criteria may need to be clearer
- Harder examples in `std`: `llama3.1:8b` gets `maintains_position` right on the short ones, and wrong on real conversations
- The file from `agenteval ci` uses `actions/checkout`, which can't check out a repository with SHA-256 commit IDs

**Small leftovers**

- A run stopped with Ctrl-C can leave its container for up to a day
- `run_plan` in `running/runner.py` is an unused stub
- `usage` → `cost` is always missing, because runs record no prices
- Some tests leave empty `run-` folders in the system's temporary folder
- A mistake in a judge word is reported only once a test uses the word
- Closing the epics whose issues are all done

**Ideas, if a need appears**

- Record tools through an MCP proxy (#38)
- Export runs to Inspect's log format (#48)
- Judge scores from 0 to 1 (#172)
- Talk to an agent in a container through a port
- Run on a GPU cluster
