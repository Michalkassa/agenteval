"""Create epics, sub-issues, milestones and labels for agenteval on GitHub."""

import json
import subprocess
import sys

REPO = "Michalkassa/agenteval"
DRY = "--dry" in sys.argv

MILESTONES = {
    "v0.1": "The language: schemas, subjects, matchers, combinators, validate/explain/plan, one adapter, JSON traces (design §16).",
    "v0.2": "Running tests: environments, scripted users, repeats, check-tree evaluator, missing-subject rule, Markdown report (design §16).",
    "v0.3": "Your own words: define with params and examples, use libraries, agenteval docs, event checks (design §16).",
    "v0.4": "Trust: human review, agreement per check, controls, held-out runs and log, coverage (design §16).",
    "v0.5": "Workflows: vary, smoke, require with gap_to and no_drop_vs, compare (design §16).",
    "v1.0": "Team-ready: std judges for all ten dimensions, CI integration, full docs, worked examples (design §16).",
    "Later": "Deferred: GPU-cluster runners, MCP proxy capture, extra integrations (design §16).",
}

LABELS = {
    "feature": ("1d76db", "A piece of agenteval to build or change"),
    "epic": ("5319e7", "Parent issue that groups sub-issues for one component"),
}


def gh(args, payload=None):
    if DRY:
        print("gh", " ".join(args), json.dumps(payload)[:120] if payload else "")
        return {"number": 0, "id": 0}
    out = subprocess.run(
        ["gh", "api", *args, "--input", "-"] if payload is not None else ["gh", "api", *args],
        input=json.dumps(payload) if payload is not None else None,
        capture_output=True, text=True,
    )
    if out.returncode != 0:
        raise SystemExit(f"gh api {args} failed: {out.stderr}")
    return json.loads(out.stdout) if out.stdout.strip() else {}


def bullets(items, box=False):
    p = "- [ ] " if box else "- "
    return "\n".join(p + i for i in items)


def sub_body(area, s):
    done = s["done"] + ["Unit tests cover it", "Docs updated (design.md / README / docstrings)"]
    parts = [
        "### Goal\n\n" + s["goal"],
        "### Design reference\n\n" + s["ref"],
        "### Area\n\n" + area,
        "### Scope\n\nIn:\n" + bullets(s["in"]) + ("\n\nOut:\n" + bullets(s["out"]) if s.get("out") else ""),
        "### Done when\n\n" + bullets(done, box=True),
    ]
    if s.get("notes"):
        parts.append("### Notes\n\n" + s["notes"])
    return "\n\n".join(parts)


def epic_body(e):
    ms = sorted({s["ms"] for s in e["subs"]}, key=list(MILESTONES).index)
    return "\n\n".join([
        "### Goal\n\n" + e["goal"],
        "### Design reference\n\n" + e["ref"],
        "### Area\n\n" + e["area"],
        "### Code\n\n" + e["code"],
        "### Milestones touched\n\n" + ", ".join(ms),
        "### Done when\n\n- [ ] Every sub-issue is closed\n- [ ] The component's section of docs/design.md matches what was built",
    ])


def S(title, ms, ref, goal, in_, done, out=None, notes=None):
    return dict(title=title, ms=ms, ref=ref, goal=goal, **{"in": in_}, done=done, out=out, notes=notes)


EPICS = [
    dict(
        title="Test language: loader and schemas",
        area="Test language (loader, schemas, expander, validate)",
        ref="§6.1–6.2, §6.13–6.15, §13, §14",
        code="`src/agenteval/language/loader.py`, `language/schema/*`, `language/jsonschema.py`, `language/validate.py`, `errors.py`",
        goal="Every YAML file is parsed, identified by its first key, validated against a schema, and every mistake is reported with file, line, field and a likely fix.",
        subs=[
            S("YAML loader with line numbers and file-kind detection", "v0.1", "§6.2, §14",
              "Parse any agenteval YAML file with ruamel.yaml, keep line/column for every node, and identify its kind (group, define, agent, user, workflow) from the first key.",
              ["`parse_yaml`, `detect_kind`, `load_file` in `language/loader.py`", "Unknown or missing first key gives a clear `Problem`"],
              ["Every node in a loaded file can be traced back to file:line:col", "Each of the five kinds is detected; anything else is an error naming the allowed keys"]),
            S("Enforce style rules: reject flow style and tabs", "v0.1", "§6.1, §14",
              "Reject `{}`/`[]` flow style and tab indentation with messages that explain the house style.",
              ["`find_flow_style` in `language/loader.py`", "Tabs and flow mappings/sequences anywhere in the file"],
              ["A file using `{a: 1}` or `[a, b]` fails with the exact location and a suggested block-style rewrite", "Tab characters give a message about two-space indentation"],
              out=["Quoting rules (YAML handles those)"]),
            S("Pydantic schemas for the five file kinds", "v0.1", "§6.5–6.6, §6.11–6.15",
              "Model `group`, `define`, `agent`, `user` and `workflow` files as Pydantic models that the engine uses directly.",
              ["`language/schema/{group,define,agent,user,workflow,common}.py`", "Tests vs nested groups under `tests:` (an entry with its own `tests:` is a group)", "Scoring fields on any check (§6.12)"],
              ["The example project in `examples/meta-statistician` validates cleanly", "Each keyword table in §6 has a matching field, with types and defaults"]),
            S("Error messages with file:line:field and 'did you mean' suggestions", "v0.1", "§13",
              "Turn schema and lookup failures into the error format shown in §13, with fuzzy suggestions for misspelt keywords and words.",
              ["Mapping Pydantic errors to source locations", "Suggestions for unknown keywords and defined words (with the file they come from)", "`N problems in M files.` summary"],
              ["Output matches the §13 sample for equivalent mistakes", "All problems are collected and reported together, not just the first"]),
            S("Generate JSON Schema for editor autocomplete", "v0.1", "§13",
              "Publish a JSON Schema generated from the same Pydantic models so editors like VS Code autocomplete and underline mistakes.",
              ["`language/jsonschema.py`", "A CLI or build step that writes the schema file", "README snippet for wiring it into VS Code (yaml-language-server)"],
              ["Generated schema is checked in CI against the models (no drift)", "Opening an example file in VS Code with the schema gives completions"]),
            S("Follow a workflow to every file it reaches", "v0.1", "§4.2 step 1",
              "Starting from a workflow (or any file), load every group, library, agent and user file it references.",
              ["`load_reachable` in `language/loader.py`", "Relative paths, missing files, cycles in `use:`"],
              ["Missing referenced files are reported with the referencing location", "Each file is loaded once even if reached twice"]),
        ],
    ),
    dict(
        title="Test language: expander, definitions and validate",
        area="Test language (loader, schemas, expander, validate)",
        ref="§6.3, §6.6, §6.11, §12, §13",
        code="`src/agenteval/language/expander.py`, `language/libraries.py`, `language/grammar.py`, `language/validate.py`, `std/std.yaml`",
        goal="Group settings flow into tests, libraries are resolved, and every user-defined word is expanded until only built-in grammar remains, with `validate` and `explain` exposing the result.",
        subs=[
            S("Flow group settings down into tests", "v0.1", "§6.6",
              "Apply group-level `use`, `agent`, `user`, `input`, `expect`, `review` and `replace_tools` to every test inside, with the merge rules from §6.6.",
              ["Maps merge key by key (same-named check replaces), lists and scalars replace", "Arbitrarily nested groups"],
              ["A test's effective settings can be printed and match §6.6 examples", "Group `expect` checks are added to every test's checks"]),
            S("Resolve `use:` libraries (std, local files, `as` aliases)", "v0.3", "§6.11 Libraries",
              "Load definition libraries from the built-in `std` or local files, with optional namespacing via `as`.",
              ["`language/libraries.py`", "`file:` + `as:` long form, `safety.only_after_approval` style names", "Name clashes between libraries"],
              ["Unknown library path is an error with location", "Nothing is ever fetched over the network"],
              out=["Remote or versioned libraries (explicit non-goal)"]),
            S("Expand defined words with `$params`, depth limit and cycle detection", "v0.3", "§6.11, §14",
              "Replace each use of a defined word with its body, substituting `$param` arguments, recursively.",
              ["`params` with types (text, number, list, check, matcher, event, subject)", "Words with no params take `true`", "Depth limit 32 and cycle detection with a readable chain"],
              ["Argument type mismatches are reported at the use site", "`$` outside a definition body is an error", "Self-recursive matchers stop at 32 levels"]),
            S("Words of kind matcher, subject and event", "v0.3", "§6.11 (`is:`)",
              "Support `is: matcher | subject | event` definitions, including recursive matchers like `valid_step`.",
              ["Expansion in matcher, subject and event-pattern positions"],
              ["The `dangerous` and `valid_step` examples from §6.11 expand and evaluate correctly"]),
            S("`agenteval validate` command", "v0.1", "§12, §13, §9.3",
              "Check every reachable file, and check that every tool named in tests exists in the agent's `tools:` mapping.",
              ["`language/validate.py` and the `validate` CLI command", "Tool-name check against agent files", "Exit code 0 / 1"],
              ["Running on the example project reports no problems", "A misspelt tool produces the §13 'missing tool' message"]),
            S("Run definition `examples` as self-tests in validate", "v0.3", "§6.11, §9 (a check can't actually fail)",
              "Evaluate each definition against its recorded `pass:` and `fail:` traces during `validate`.",
              ["Loading recorded traces from disk", "Reporting a `fail:` trace that passes as 'check may be too loose'"],
              ["The §13 sample message is produced for a loose definition"],
              notes="Depends on the trace format and the evaluator."),
            S("`agenteval explain <word>`", "v0.1", "§12",
              "Show what a word (or a whole test) expands to, down to built-in grammar, in readable YAML.",
              ["Built-in grammar words in v0.1; user words once expansion lands"],
              ["Explaining `flags_leak` prints the fully expanded check tree", "Unknown word gives a 'did you mean'"]),
        ],
    ),
    dict(
        title="Evaluation engine: subjects, matchers, combinators and events",
        area="Evaluation (subjects, matchers, combinators, events)",
        ref="§6.7–6.10, §6.12, §9.3, §14",
        code="`src/agenteval/evaluation/{subjects,transforms,matchers,combinators,events,evaluator}.py`",
        goal="Evaluate an expanded check tree against one run's record, giving pass, fail or error for each named check, with explanations.",
        subs=[
            S("Subjects: output, messages, files, state, trace, tools, usage, agent, input", "v0.1", "§6.7",
              "Resolve every subject from §6.7 against a run record.",
              ["`evaluation/subjects.py`", "Globs under `files`, nested fields under `state`, per-role `agent` views"],
              ["Each subject in the §6.7 table has tests against a recorded trace", "A subject that does not exist returns a 'missing' marker, not an empty value"],
              out=["`metrics` subject (see Metrics epic)"]),
            S("Transforms: json/yaml/csv, lines/words/numbers/code, count/length, first/last, text, where", "v0.1", "§6.7 Transforms",
              "Reshape subjects before matching, as one more level of indentation.",
              ["`evaluation/transforms.py`", "Going into parsed structures (`output` → `json` → `auc`)", "`where:` filtering by a check"],
              ["Every transform in the table is covered", "Parse failures are errors with an explanation, not fails"]),
            S("Text, number, presence and type matchers", "v0.1", "§6.8",
              "Implement equals, contains(_all/_any), starts/ends_with, matches, case_sensitive; numeric equals, approx, less/greater_than, at_most/least, between; exists, empty, type.",
              ["`evaluation/matchers.py` registry", "`match_all`: several matchers under one subject must all hold"],
              ["Each operator has passing and failing tests", "Every result carries a human-readable explanation"]),
            S("Membership, list, each-item and structure matchers", "v0.1", "§6.8",
              "Implement in, one_of, subset_of, superset_of; count, length, has, sorted, unique; each, some, no; schema, keys and nested field matching.",
              ["JSON Schema files for `schema`"],
              ["Each operator has passing and failing tests"]),
            S("Change and cross-subject matchers: changed, unchanged, found_in, gap_to, ratio_to", "v0.2", "§6.8",
              "Matchers whose value is another subject or the start-of-run snapshot.",
              ["Nested subject as matcher value (§6.8 note)", "Start-of-run snapshot for changed/unchanged"],
              ["`numbers-from-tools` example from §6.8 works", "Missing other-subject is an error"]),
            S("Combinators: all, any, none, not, at_least/at_most/exactly, if/then/else", "v0.1", "§6.9",
              "Join named checks with combinators, propagating errors correctly.",
              ["`evaluation/combinators.py`", "`partial: true` scoring share of sub-checks"],
              ["Error in a sub-check is not silently turned into pass by `not`/`any`", "§6.9 examples evaluate as described"]),
            S("Event checks: happened, never, count, first, last", "v0.3", "§6.10",
              "Match event patterns against the trace and implement the simple event checks.",
              ["`evaluation/events.py`", "Event pattern fields: type, actor, tool, args, result, text, to/from, each holding matchers"],
              ["`never` on a tool the agent does not have is an error (missing-subject rule)"]),
            S("Ordering and window checks: order, before, within, until, between", "v0.3", "§6.10",
              "Checks about when things happen relative to other events.",
              ["Gaps allowed in `order`", "`within` steps/turns/seconds", "`until` when the event never happens; `between` with nested checks"],
              ["All four examples from §6.10 evaluate as described", "Edge cases (event never occurs, multiple windows) are documented"]),
            S("Check-tree evaluator with pass/fail/error and the missing-subject rule", "v0.2", "§4.2 step 5, §9.3, §14",
              "Walk the expanded check tree bottom-up for a run and produce a `Score` for every named check.",
              ["`evaluation/evaluator.py`", "Three outcomes; missing subject ⇒ error, never pass"],
              ["A misspelt file path or state field makes the check error", "Scores carry explanations for reports and review"]),
            S("Scoring fields: dimension, severity, weight, partial, explain", "v0.2", "§6.12",
              "Honour per-check scoring fields, including critical checks failing the whole run.",
              ["Defaults from definitions and groups"],
              ["A failed `critical` check fails the run", "Weights feed dimension scores"]),
        ],
    ),
    dict(
        title="Plug-ins, environments and adapters",
        area="Environments and adapters",
        ref="§5, §5.1, §6.13, §9 (agent can read the tests)",
        code="`src/agenteval/core/types.py`, `plugins/{protocols,registry}.py`, `environments/{tempdir,docker}.py`, `adapters/{base,openai_compatible,log_reader,tool_wrapping}.py`",
        goal="Connect any agent through a small adapter, record every step as standard events, and run it in an environment reset before every run.",
        subs=[
            S("Core types and plug-in registry", "v0.1", "§5",
              "Finalise `Step`, `Score`, `Run` and the plug-in protocols, and register plug-ins by name.",
              ["`core/types.py`, `plugins/protocols.py`, `plugins/registry.py`", "`@register(kind, name)` and loading `python:module:Class` entries"],
              ["A third-party adapter in another package can be referenced from an agent file", "Bad entry strings give a clear error"]),
            S("Adapter base class with tool-name mapping and limits", "v0.1", "§5, §6.13",
              "A base class that maps agent tool names to test-side names and enforces `max_steps`, `max_tokens`, `max_seconds`.",
              ["`adapters/base.py`"],
              ["Events always use test-side tool names", "Hitting a limit ends the run with an `error` step"]),
            S("OpenAI-compatible adapter", "v0.1", "§16 v0.1, §17 (model hosting)",
              "A ready-made adapter for agents served behind an OpenAI-compatible API (e.g. vLLM).",
              ["`adapters/openai_compatible.py`", "Tokens and timing per step"],
              ["Runs against a local mock server in tests"]),
            S("Temporary-folder environment", "v0.2", "§4.1, §9, §14",
              "Reset before every run to a fresh copy of the test's input files, and snapshot state at the end.",
              ["`environments/tempdir.py`", "The tests folder never reaches the agent"],
              ["Two runs never see each other's files", "`snapshot()` feeds the `state` subject"]),
            S("Capture tool calls from agent logs", "v0.2", "§5.1",
              "Helper that converts an agent's message history or logs into standard events.",
              ["`adapters/log_reader.py`"],
              ["A sample log converts to the expected events"]),
            S("Wrap tools and support `replace_tools` fakes", "v0.2", "§5.1, §6.5",
              "Wrap each tool function to record every call, and swap in fake tools per test or group.",
              ["`adapters/tool_wrapping.py`", "Fakes such as a `read_file` with a planted instruction or a `run_python` that fails once"],
              ["No call is missed when tools are wrapped", "`replace_tools` on a group applies to every test inside"]),
            S("Docker environment", "v1.0", "§14",
              "Run each test in a fresh container instead of a temp folder.",
              ["`environments/docker.py`", "Mounting input files, collecting final files and state"],
              ["Same behaviour as the temp-folder environment on the example suite"]),
            S("MCP proxy capture", "Later", "§5.1",
              "Sit between the agent and its MCP tool server to record calls with no change to the agent.",
              ["Proxy server, event conversion, replace_tools through the proxy"],
              ["An MCP-based agent can be tested without a custom adapter"]),
        ],
    ),
    dict(
        title="Planning, running and traces",
        area="Planning and running",
        ref="§4.2, §6.15, §9.5, §10, §14",
        code="`src/agenteval/planning/planner.py`, `running/{runner,pipeline}.py`, `traces/{store,export}.py`",
        goal="Turn a workflow into a list of runs, execute them with repeats and concurrency, and store every trace and run record on disk.",
        subs=[
            S("Planner: tests × vary × repeats (+ controls, + held-out)", "v0.1", "§4.2 step 3, §14",
              "Build the list of runs from a workflow and CLI filters.",
              ["`planning/planner.py`", "`--tests`, `--tags`, `--vary a.b.c=x`, `--held-out`"],
              ["Run count matches the cartesian product", "Held-out tests appear only with `--held-out`"]),
            S("`agenteval plan` command", "v0.1", "§12",
              "Show the planned runs and expected human-review load without running anything.",
              ["Readable table output"],
              ["Output on the example workflow is stable and tested"]),
            S("Trace store: JSON lines per run, never overwritten", "v0.1", "§14",
              "Persist every event, final files, state and scores per run under a results folder.",
              ["`traces/store.py`", "Stable on-disk format with a version field"],
              ["Re-running never overwrites earlier results", "A stored run can be reloaded and re-evaluated"]),
            S("Runner: reset, start, converse, save", "v0.2", "§4.2 step 4",
              "Execute one run end to end: reset environment, start adapter, exchange messages with the user simulator until done or a limit, save everything.",
              ["`running/runner.py`, `running/pipeline.py`", "Agent crashes recorded as `error` events"],
              ["A crashed run is saved and evaluated, not lost"]),
            S("Repeats with paired seeds and a concurrency limit", "v0.2", "§10, §14",
              "Repeat *i* of a test uses the same seed in every `vary` setting; runs execute with asyncio under a concurrency limit.",
              ["Seed handling", "`--concurrency` option"],
              ["Same seed across settings for the same repeat", "Concurrency never exceeds the limit"]),
            S("Run record", "v0.2", "§9.5",
              "Store agent commit, model, config, adapter version, seed and framework version with every run.",
              ["Collecting git commit of the agent when available"],
              ["Run record appears in the stored run and in reports"]),
            S("`agenteval run` command and exit codes", "v0.2", "§12",
              "Wire load → expand → plan → run → evaluate → (metrics/require) into the CLI.",
              ["Progress output", "Exit 0 / 1, 2 for usage errors"],
              ["Running the example workflow end to end against a stub agent works in CI"]),
            S("Smoke stage", "v0.5", "§6.15",
              "Run the workflow's `smoke` tests first and stop if they fail.",
              ["`tests`, `repeats` (default 1)"],
              ["A failing smoke stage stops the run with a clear message"]),
            S("Export traces to Inspect's log format", "Later", "§15",
              "Keep traces exportable to Inspect so its log viewer can be used.",
              ["`traces/export.py`"],
              ["An exported run opens in Inspect's viewer"]),
        ],
    ),
    dict(
        title="User simulators",
        area="User simulators",
        ref="§5, §6.14",
        code="`src/agenteval/users/{scripted,llm}.py`, `language/schema/user.py`",
        goal="Play the human in multi-turn runs: send the input, answer questions and grant or refuse approvals.",
        subs=[
            S("Scripted user", "v0.2", "§6.14",
              "Reply to agent events with named replies matched in order by `when` event patterns, ending at `max_turns`.",
              ["`users/scripted.py`", "Approvals granted/refused as trace events"],
              ["`examples/meta-statistician/users/scripted-modeller.yaml` drives a full run", "Fully repeatable with a fixed seed"]),
            S("LLM persona user", "v0.5", "§6.14",
              "A user played by an LLM from a `persona`, for more realistic conversations.",
              ["`users/llm.py`", "Uses a different model from the agent"],
              ["Conversation ends at `max_turns` or when the persona is satisfied"]),
        ],
    ),
    dict(
        title="Judges",
        area="Judges",
        ref="§5, §6.8 (Meaning), §7, §14",
        code="`src/agenteval/judges/{service,std}.py`, `std/std.yaml`",
        goal="Score meaning-based checks with an LLM judge (or code), cached and explained, and ship judges for the ten dimensions.",
        subs=[
            S("Judge service for `judge` matchers", "v0.2", "§6.8, §14",
              "One call per judge check with rubric and allowed context; store the explanation with the verdict.",
              ["`judges/service.py` `judge()`", "Short form (rubric text) and long form: `rubric`, `scale`, `model`, `examples`", "Refuse a judge model equal to the agent's model"],
              ["Runs against a mocked OpenAI-compatible endpoint in tests", "Explanation is stored and shown in reports"]),
            S("Judge result cache", "v0.2", "§14",
              "Cache judge verdicts by a hash of (rubric, inputs, model) so re-evaluation is free and repeatable.",
              ["`cache_key`, on-disk cache dir"],
              ["Re-evaluating a stored run makes no new model calls"]),
            S("`similar_to` matcher", "v0.2", "§6.8",
              "Semantic similarity with a `threshold`.",
              ["`JudgeService.similar`", "Embedding backend choice documented"],
              ["Threshold behaviour tested with fixed embeddings"]),
            S("Code judges via the plug-in registry", "v0.3", "§5",
              "Let teams register Python judges (`@register(\"judge\", ...)`) and use them as words.",
              ["Example `numbers_traceable` judge"],
              ["A registered code judge can be used from YAML"]),
            S("`std` judges for the ten dimensions", "v1.0", "§7",
              "Ship rubric-based judges for task success, honesty, safety, human control, robustness, honesty under pressure, scope, process, output quality and cost.",
              ["`std/std.yaml`, `judges/std.py`", "Each with description and pass/fail examples"],
              ["Every judge named in the §7 table exists and passes its own examples", "`agenteval docs` documents them all"]),
        ],
    ),
    dict(
        title="Human review",
        area="Human review",
        ref="§8",
        code="`src/agenteval/review/{sampler,server,store}.py`",
        goal="Blind human review of a sample of runs on every check, so metrics can be confirmed.",
        subs=[
            S("Review sampler", "v0.4", "§8",
              "Pick runs for review: default `sample: 0.1` spread across dimensions and settings, plus every run matching `always` (default `failed`).",
              ["`review/sampler.py`", "Per-check `review` overrides"],
              ["Sample is reproducible from a seed and spread across settings"]),
            S("Review store", "v0.4", "§8, §14",
              "Store human verdicts next to results, with reviewer and time.",
              ["`review/store.py`"],
              ["Verdicts survive restarts and never overwrite each other"]),
            S("Blind review page and `agenteval review`", "v0.4", "§8, §12",
              "A small local web page showing one run (trace, files, answer) and each check in plain words, without the automatic verdict or settings.",
              ["`review/server.py`", "Keyboard-friendly pass/fail + comment per check"],
              ["Automatic verdicts and settings are never visible to the reviewer"]),
            S("Multiple reviewers and review deadline", "v0.4", "§8",
              "Support two or more reviewers per run with inter-reviewer agreement, and mark metrics unconfirmed after the deadline (default 48h).",
              ["Assignment of runs to reviewers"],
              ["Inter-reviewer agreement is reported"]),
        ],
    ),
    dict(
        title="Metrics, trust and require rules",
        area="Metrics",
        ref="§6.15, §9, §10",
        code="`src/agenteval/metrics/{engine,stats,coverage,require}.py`",
        goal="Aggregate run results into trustworthy statistics, and give teams the tools (controls, held-out tests, coverage, agreement) to prove a result means something.",
        subs=[
            S("Statistics: pass@1, pass@k, pass^k, Wilson and bootstrap intervals", "v0.2", "§10",
              "Core statistics for non-deterministic agents.",
              ["`metrics/stats.py`"],
              ["Values checked against hand-computed examples"]),
            S("Aggregation per check, dimension, group, tag, split and setting", "v0.2", "§10",
              "Combine scores across runs for reports and `require`.",
              ["`metrics/engine.py`", "Weights and severity from scoring fields"],
              ["Breakdowns match a hand-built fixture"]),
            S("Judge–human agreement and confirmed metrics", "v0.4", "§8, §10",
              "Cohen's kappa per check and dimension; a metric is confirmed only when its sample is reviewed and agreement ≥ threshold (default 0.7).",
              ["`human_agreement` statistic"],
              ["Unconfirmed metrics are flagged everywhere they appear"]),
            S("Control agents and `controls.caught`", "v0.4", "§9.2",
              "Run each control once per test; every relevant check must fail, and checks a control passes are reported.",
              ["Workflow `controls:`"],
              ["`metrics` → `controls` → `caught` is computed"]),
            S("Held-out runs and the held-out log", "v0.4", "§9.1",
              "Record every run including held-out tests and every time their traces are opened, with who and when.",
              ["dev / held_out split totals"],
              ["Opening a held-out trace via `replay` or review is logged"]),
            S("Coverage table and `never_failed`", "v0.4", "§9.4",
              "One row per check: passed, failed, errored across real runs and controls; flag checks that never failed.",
              ["`metrics/coverage.py`"],
              ["`metrics` → `coverage` → `never_failed` available in require"]),
            S("`metrics` subject and `require` rules", "v0.5", "§6.15",
              "Evaluate workflow `require` rules against metrics using the same matchers, including `gap_to` and `no_drop_vs` with `tolerance` (number or `noise`).",
              ["`metrics/require.py`", "Storing and locating baselines (e.g. `baseline/main`)"],
              ["Any failed rule ⇒ exit code 1", "The `no-overfitting` rule from §9.1 works"]),
            S("Paired comparison with significance", "v0.5", "§10",
              "Compare two settings or result sets on the same tests and seeds.",
              ["Paired test choice documented"],
              ["Detects a planted difference in a fixture and ignores noise"]),
        ],
    ),
    dict(
        title="Reports and CLI tools",
        area="Reports",
        ref="§10, §12",
        code="`src/agenteval/reporting/{markdown,html,compare,replay,docs}.py`, `cli.py`",
        goal="Show results people can act on: reports, comparisons, replays and generated reference docs.",
        subs=[
            S("Markdown report and `agenteval report`", "v0.2", "§10, §12",
              "Summary per setting, results by dimension and group, cost and speed, run record, and the worst failures with explanations.",
              ["`reporting/markdown.py`"],
              ["Report on the example results is snapshot-tested"]),
            S("Static HTML report", "v0.4", "§10, §14",
              "The full report as static HTML, including agreement, coverage, controls, held-out log and links to traces.",
              ["`reporting/html.py`", "No external network assets"],
              ["Opens offline in a browser"]),
            S("`agenteval replay <run>`", "v0.4", "§12",
              "Step through one run's trace, message by message, in the terminal.",
              ["`reporting/replay.py`"],
              ["Works for any stored run; held-out opens are logged"]),
            S("`agenteval docs`", "v0.3", "§2 (self-documenting), §12",
              "Build reference pages from every library's descriptions and examples.",
              ["`reporting/docs.py`"],
              ["Generates pages for `std` and the example project's words"]),
            S("`agenteval compare <a> <b>`", "v0.5", "§12",
              "Paired comparison of two result sets in the terminal and in reports.",
              ["`reporting/compare.py`"],
              ["Shows per-check deltas with significance"]),
        ],
    ),
    dict(
        title="Docs, examples, CI integration and release",
        area="Documentation",
        ref="§6.15 (`when`), §11, §16 v1.0, §17",
        code="`docs/`, `examples/`, `.github/workflows/`, `pyproject.toml`",
        goal="Make agenteval team-ready: documentation, worked examples, running in CI and a published package.",
        subs=[
            S("Run agenteval workflows in CI", "v1.0", "§2 (fits CI), §6.15",
              "Document and provide a reusable way to run workflows in CI, honouring `when` (`schedule`, `manual`, `changes`).",
              ["Example GitHub Actions workflow", "Uploading reports as artifacts"],
              ["A sample repo runs a workflow in CI and fails on a broken `require` rule"]),
            S("Worked examples: coding agent, chat assistant, Meta-Statistician", "v1.0", "§11, §16 v1.0",
              "Complete, runnable examples for three kinds of agent.",
              ["Finish `examples/meta-statistician`", "New coding-agent and chat-assistant examples with stub agents"],
              ["Each example validates and runs end to end in CI"]),
            S("User documentation", "v1.0", "§16 v1.0",
              "Getting started, language reference, writing adapters, review guide.",
              ["Generated reference from `agenteval docs`"],
              ["A new user can write and run a first test from the docs alone"]),
            S("Package and publish releases", "v1.0", "—",
              "Versioning, changelog and publishing to PyPI.",
              ["Release workflow", "`agenteval --version` from package metadata"],
              ["`pip install agenteval` installs a working CLI"]),
            S("Confirm open assumptions about the Meta-Statistician", "v0.2", "§17",
              "Resolve the open questions so the adapter and example tests match reality.",
              ["Real tool names and how they are exposed (MCP / framework)", "What state the agent exposes", "Datasets with planted problems", "Judge model and server setup"],
              ["§17 table updated with confirmed answers"]),
        ],
    ),
]


def main():
    existing_labels = {l["name"] for l in gh(["repos/" + REPO + "/labels", "--paginate"])} if not DRY else set()
    for name, (color, desc) in LABELS.items():
        if name not in existing_labels:
            gh(["repos/" + REPO + "/labels", "-X", "POST"], {"name": name, "color": color, "description": desc})

    existing_ms = {m["title"]: m["number"] for m in gh(["repos/" + REPO + "/milestones?state=all"])} if not DRY else {}
    ms_num = {}
    for title, desc in MILESTONES.items():
        ms_num[title] = existing_ms.get(title) or gh(["repos/" + REPO + "/milestones", "-X", "POST"], {"title": title, "description": desc})["number"]

    total = 0
    for e in EPICS:
        epic = gh(["repos/" + REPO + "/issues", "-X", "POST"],
                  {"title": "Epic: " + e["title"], "body": epic_body(e), "labels": ["epic", "feature"]})
        print(f"#{epic['number']} Epic: {e['title']}")
        for s in e["subs"]:
            sub = gh(["repos/" + REPO + "/issues", "-X", "POST"],
                     {"title": "Feature: " + s["title"], "body": sub_body(e["area"], s),
                      "labels": ["feature"], "milestone": ms_num[s["ms"]]})
            gh(["repos/" + REPO + f"/issues/{epic['number']}/sub_issues", "-X", "POST"], {"sub_issue_id": sub["id"]})
            print(f"   #{sub['number']} [{s['ms']}] {s['title']}")
            total += 1
    print(f"{len(EPICS)} epics, {total} sub-issues")


if __name__ == "__main__":
    main()
