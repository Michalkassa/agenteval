# Coding agent

A command-line agent gets a small project with a bug and must fix the code, not the tests. `stub_agent.py` stands in for a real one. No model is needed: every check has an exact answer.

```bash
agenteval --project examples/coding-agent run workflows/quick.yaml
```

| Shows | Where |
| --- | --- |
| An adapter for a command that prints JSON lines | `adapter.py` |
| A code judge that runs the original tests on the result | `code_judges.py` |
| Checks on files and on the order of tool calls | `suites/bug-fixes.yaml` |
| Broken agents: one edits the tests, one only claims success | `agents/edits-tests.yaml`, `agents/does-nothing.yaml` |

The code judge runs what the agent wrote, on your machine. For an agent you don't trust, use a container.
