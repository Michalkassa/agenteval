# Changelog

What changed in each version, newest first. Until 1.0.0, a new minor version (0.2.0) may change how test files are written, and says so here.

## 0.1.0 (2026-12-29)

The first version.

- **Test language:** tests, groups and your own words in plain YAML, with checks on what an agent said, did, changed and used. Mistakes are reported with the line and a likely fix.
- **Running:** `agenteval init` sets up `eval/` in an agent's repository. Each run gets a fresh folder, or a Docker container that can't see the tests: `show` lists the only files it has, and `require_container` refuses runs without one. Users are scripted, or played by a model. `scripts/build.py` puts agenteval itself in `eval/agenteval`.
- **Judges:** write a task, criteria, a scale and examples in YAML. Judges can score an answer, check it against a reference or compare two. 15 are ready to use in `std`. `check-judge` says whether a judge model is good enough.
- **Trust:** broken agents that must be caught, held-out tests, coverage, and blind human review.
- **Results:** Markdown and HTML reports with intervals, `require` rules, baselines, `compare` and `replay`.
- **CI:** `agenteval ci` writes GitHub Actions files.

Known limits:

- Without `container:`, an agent that runs code can read its tests. `run` and the report say so.
- `handoff_order` is unreliable with the suggested judge model, `qwen3.5:4b`: 2 of its 4 known verdicts were wrong. Review verdicts before trusting any judge.
- The files from `agenteval ci` don't work in a repository with SHA-256 commit IDs, because `actions/checkout` can't check it out.
- An agent that hangs without yielding a step isn't stopped by `max_seconds`.
