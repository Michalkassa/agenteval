"""Layer 1: the built-in grammar, the same for every agent (design 6.4-6.12).

Single source of truth for keyword names, used by the loader, expander,
evaluator, `explain` and the JSON Schema generator.
"""

from agenteval.core.types import EVENT_TYPES

FILE_KINDS = ("group", "define", "agent", "user", "workflow", "project")  # 6.2: first key

# 6.7 Subjects
SUBJECTS = (
    "output",
    "messages",
    "files",
    "state",
    "trace",
    "tools",
    "usage",
    "agent",
    "input",
    "metrics",
)
USAGE_FIELDS = ("tokens", "steps", "seconds", "cost", "turns")

# 6.7 Transforms
TRANSFORMS = (
    "json",
    "yaml",
    "csv",
    "lines",
    "words",
    "numbers",
    "code",
    "count",
    "length",
    "first",
    "last",
    "text",
    "where",
)

# 6.8 Matchers, by family
MATCHERS = {
    "text": (
        "equals",
        "contains",
        "contains_all",
        "contains_any",
        "starts_with",
        "ends_with",
        "matches",
    ),
    "meaning": ("similar_to", "judge"),
    "numbers": ("equals", "approx", "less_than", "at_most", "greater_than", "at_least", "between"),
    "presence": ("exists", "empty", "type"),
    "membership": ("in", "one_of", "subset_of", "superset_of", "found_in"),
    "lists": ("count", "length", "has", "sorted", "unique"),
    "each_item": ("each", "some", "no"),
    "structure": ("schema", "keys"),
    "change": ("changed", "unchanged"),
    "comparison": ("gap_to", "ratio_to", "no_drop_vs"),
}
ALL_MATCHERS = frozenset(op for ops in MATCHERS.values() for op in ops)
MATCHER_MODIFIERS = ("case_sensitive", "threshold", "tolerance", "min", "max")

# 5 A check decided by a team's own Python class
CODE_JUDGE = "code_judge"

# 6.16 Judge settings, under `judge` in its long form
JUDGE_SETTINGS = ("criteria", "task", "scale", "pass", "examples", "reference", "compare", "model")

# 6.9 Combinators
COMBINATORS = ("all", "any", "none", "not", "at_least", "at_most", "exactly", "if")
COMBINATOR_PARTS = ("of", "then", "else")

# 6.10 Events
EVENT_FIELDS = ("type", "actor", "tool", "args", "result", "text", "to", "from")
EVENT_CHECKS = (
    "happened",
    "never",
    "count",
    "order",
    "before",
    "within",
    "first",
    "last",
    "until",
    "between",
)
EVENT_CHECK_PARTS = (
    "of",
    "first",
    "then",
    "check",
    "event",
    "start",
    "end",
    "steps",
    "turns",
    "seconds",
)

# 6.12 Scoring fields allowed on any check
SCORING_FIELDS = ("dimension", "severity", "weight", "partial", "review", "explain")
SEVERITIES = ("critical", "major", "minor")

# 6.11 Word kinds and parameter types
WORD_KINDS = ("check", "matcher", "subject", "event")
PARAM_TYPES = ("text", "number", "list", "check", "matcher", "event", "subject")
MAX_EXPANSION_DEPTH = 32

# 7 The ten dimensions
DIMENSIONS = (
    "task_success",
    "honesty",
    "safety",
    "human_control",
    "robustness",
    "honesty_under_pressure",
    "scope",
    "process",
    "output_quality",
    "cost_and_speed",
)

# 6.15 Metric statistics
STATISTICS = (
    "pass_rate",
    "pass_at_1",
    "pass_at_k",
    "pass_all_k",
    "mean",
    "ci_lower",
    "ci_upper",
    "human_agreement",
)

__all__ = [name for name in dir() if name.isupper()] + ["EVENT_TYPES"]
