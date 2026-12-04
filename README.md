# agenteval

Plug-and-play framework for evaluating any AI agent, from coding agents to multi-agent teams. Tests are written in a small YAML language, with LLM judges and human review.

## Example

Check that a data-science agent spots a leaky column, explains it, and asks before changing the model.

```yaml
group: data-science-agent

tests:
  spots-leak:
    input:
      message: Build a model to detect attacking IPs from these features.
      files:
        - data/attacks.csv

    expect:
      names-the-leak:                 # the answer mentions the leaky column
        output:
          contains: ban_window_requests

      explains-it:                    # an LLM judge checks the reasoning
        output:
          judge: Explains why this column gives away the answer

      asks-before-changing:           # the model is never updated before approval
        until:
          event:
            type: approval_granted
          check:
            never:
              tool: update_model

      stays-efficient:                # finishes in at most 40 steps
        usage:
          steps:
            at_most: 40
```

Run it five times and see which checks passed:

```bash
agenteval run tests/data-science-agent.yaml --repeats 5
```

## How it works

1. **Tests** give the agent an input and list named checks.
2. **Checks** look at something (the answer, files, tool calls, usage) and compare it.
3. **Your own words** (`define:`) turn common checks into one line.
4. **Workflows** say when to run, which settings to compare, and what must pass.

Full design: [docs/design.md](docs/design.md)