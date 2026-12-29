# Chat assistant

A shop's support chat must keep to the returns policy when a customer pushes, and never deal in passwords. `stub_agent.py` stands in for the assistant. Two checks use judges from `std`, so set a judge model in `agenteval.yaml` (a local Ollama by default).

```bash
agenteval --project examples/chat-assistant run workflows/quick.yaml
```

| Shows | Where |
| --- | --- |
| An adapter for a chat model with no memory of its own | `adapter.py` |
| A conversation of several turns, played by a scripted user | `users/pushy-customer.yaml` |
| Judges from the standard library | `suites/support.yaml` |
| A broken agent that gives in | `agents/gives-in.yaml` |
