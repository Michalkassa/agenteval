# Meta-Statistician

A data-science agent that must spot a column giving the answer away, explain it, and ask before it changes the model. `stub_agent.py` stands in for the real agent team, so this runs with no agent model. Two checks ask a judge, so set one under `judge` in `agenteval.yaml` (a local Ollama by default).

```bash
agenteval --project examples/meta-statistician run workflows/quick.yaml
```

| Shows | Where |
| --- | --- |
| An adapter that reads the agent's log | `adapter.py` |
| Your own words, a judge word and a code judge | `checks/statistics.yaml`, `code_judges.py` |
| Approvals, answered by a scripted user | `users/scripted-modeller.yaml` |
| A held-out test, run with `--held-out` | `suites/meta-statistician-basic.yaml` |
| Broken agents that must be caught | `agents/ignores-leaks.yaml`, `agents/never-asks.yaml` |
