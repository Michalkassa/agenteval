Closes #

<!--
One "Closes #N" line per issue this pull request finishes, for example:

Closes #12
Closes #13

GitHub closes them only when this pull request merges into main, not into another
branch. For an issue it only moves forward, write "Part of #N" instead.
-->

## What changed

## Tests first

<!--
The tests failing before the code, then the whole suite after it (docs/reference.md, section 20).
For docs or configuration alone, write "No code changed" instead.
-->

RED:
GREEN:

## Left out or follow-ups

## Checks

- [ ] The tests were written first, by someone other than the implementer, and are unchanged since
- [ ] `pytest --cov` (coverage at least 80%), `ruff format --check`, `ruff check` and `mypy` pass locally
- [ ] At most about 200 lines of code and tests
- [ ] Docs updated (Status in spec.md / docs/reference.md / README)
