# CI

CI runs on every push to any branch. The workflow is `.github/workflows/ci.yml`.
It has three jobs, and each starts only if the one before it passed:

```text
unit-tests (Python 3.11, 3.14)  ->  style  ->  lint
```

| Job | Runs | Fails when |
| --- | --- | --- |
| `unit-tests` | `pytest --cov`, once per Python version | a test fails, or coverage drops below 80% |
| `style` | `ruff format --check` | a file is not formatted (fix with `ruff format src tests`) |
| `lint` | `ruff check`, then `mypy` | a lint rule or a type check fails |

Coverage is measured over the `agenteval` package with pytest-cov. The floor is
`fail_under` in `pyproject.toml`. New code is written test-first (see
[CONTRIBUTING.md](../CONTRIBUTING.md)), so the floor should never be what stops a
change; it catches code that arrived without its tests.

If an earlier job fails, the later ones show as skipped. Results appear in the
repository's **Actions** tab and next to each commit.

## Where it runs

Jobs run on GitHub-hosted Linux runners (`ubuntu-latest`). For a public repository
these are free with no minute limit, need no setup, and each job gets a fresh
machine that is deleted when it finishes, so code from a pull request never runs
on a personal computer. The workflow installs `uv` and downloads Python 3.11 and
3.14 through it.

This repository uses SHA-256 commit IDs (`git rev-parse --show-object-format`
prints `sha256`). `actions/checkout` only supports SHA-1 repositories, so each job
checks out the pushed commit with plain `git` commands instead. This works without
a token because the repository is public; a private repository would need one.

The workflow only gets read access to the repository (`permissions: contents: read`),
and it uses no secrets. Keep it that way: never add a `pull_request_target`
trigger, which would run pull-request code with write access.

## Run the same checks locally

```bash
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest --cov
.venv/bin/ruff format --check src tests
.venv/bin/ruff check src tests
.venv/bin/mypy src tests
```
