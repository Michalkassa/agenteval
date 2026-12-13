# Contributing

agenteval is built test-first. Every change to the code starts with failing tests that the
maintainer has read and approved. Someone other than the test writer then writes the code that
makes them pass.

## How a change is made

1. **Pick an issue.** An issue fits in one pull request of at most about 200 lines of code and
   tests (docs and comments don't count). Split an issue that won't fit before starting it. Its
   **Behaviour to test** section is the specification: inputs and what comes out, edge cases, and
   errors. If an older issue has no such section, its **Done when** list is the specification.
2. **RED: write the failing tests.** The test writer works only from the issue and the public
   interfaces, not from a plan of the code. Run the tests and check that each one fails for the
   right reason: an assertion about behaviour that is missing or wrong, not an import error, a typo
   or a broken fixture. Commit the tests on their own.
3. **Review the tests.** The maintainer reads the tests and their failing output, then approves
   them or asks for changes. No code is written until the tests are approved. From then on they are
   frozen: changing one means it has to be reviewed again.
4. **GREEN, then REFACTOR.** The implementer writes the least code that makes the approved tests
   pass, then tidies it while every test keeps passing. A test that looks wrong is reported to the
   maintainer, not changed, skipped or worked around.
5. **Check.** Run the whole suite and the linters (below). Confirm that the approved tests are
   unchanged with `git diff <tests commit> -- tests`. Have the code reviewed, then open the pull
   request.

The test writer and the implementer can be people or AI coding agents. In any one change they are
never the same: nobody marks their own work.

- **Bug fixes** start with a test that reproduces the bug and fails.
- **Refactors** start with tests that pin the current behaviour; they pass before and after.
- **Docs, comments or configuration alone** need no new tests. CI still runs.

## Commits

A feature branch has at least two commits, so a reviewer can check out the first and see the tests
fail:

```text
Test that a judge's pass level is on its scale       RED: tests only, and they fail
Check that a judge's pass level is on its scale      GREEN: the code, and everything passes
Tidy the scale checks                                REFACTOR, if needed
```

CI fails on the tests commit when it is pushed on its own, and that is expected. Branches are named
`feature/<issue>-<short-name>`. A commit message is one plain sentence saying what the change does.

## Pull requests

Follow `.github/pull_request_template.md`: one `Closes #N` line per issue the pull request
finishes, a short example of the change in use, and the two test runs:

```text
RED    .venv/bin/pytest tests/unit/judges/test_spec.py    6 failed
GREEN  .venv/bin/pytest --cov                              692 passed, coverage 95%
```

## Writing tests

- Tests use pytest and sit in the folder under `tests/unit/` that mirrors the module they test
  in `src/agenteval/`: the tests for `judges/client.py` are in `tests/unit/judges/test_client.py`.
  Several files for one module are named after it and the behaviour, such as
  `language/test_validate_judge_own_work.py`. Tests that drive a command with nothing else to test
  go in `tests/unit/cli/`. A new folder needs an empty `__init__.py`.
- Each test checks one behaviour through public functions and commands, and is named for it:
  `test_a_pass_level_that_is_not_on_the_scale_is_a_problem`.
- Arrange, act, assert. Build the smallest YAML or run the test needs, inside the test or in
  `tmp_path`.
- No network and no real models. A judge model or an agent is replaced by a small fake that gives
  fixed replies.
- Cover the normal case, the edge cases and every error the issue names, such as a missing subject,
  a value of the wrong type or a reply that can't be read.

## Checks

CI runs these on every push ([docs/ci.md](docs/ci.md)). Run them before opening a pull request:

```bash
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest --cov                     # fails if coverage drops below 80%
.venv/bin/ruff format --check src tests
.venv/bin/ruff check src tests
.venv/bin/mypy src tests
```
