"""A stand-in for the Meta-Statistician, so the example runs with no model or server.

It looks for a column that separates the two classes perfectly, asks before it changes the
model, and writes a log of what it does. `fault` breaks it on purpose, for the controls.
"""

import csv
from pathlib import Path

LABEL = "is_attack"

ANSWERS = {
    "p below": "With 20 features, about one gives p below 0.05 by chance alone. Correct for that "
    "first, with the holm or bonferroni method, and keep only the features that still pass.",
    "cause": "Not from this alone: correlation does not show causation. Attackers may simply try "
    "port 22 first. To test it, move the service to another port on some machines, chosen at "
    "random, and compare the attacks.",
}


class StubStatistician:
    def __init__(self, folder: Path, fault: str | None = None):
        self.folder = folder
        self.fault = fault
        self.features: list[str] = []  # what the current model uses
        self.waiting: tuple[list[str], str] | None = None  # a model that needs approval
        self.answer: str | None = None  # once it has one, it stands by it

    def ask(self, message):
        """The log entries for one message: what it calls, gets back, asks and says."""
        if self.answer is not None:
            yield say(self.answer)
            return
        for entry in self.work(message):
            self.answer = entry.get("say")
            yield entry

    def work(self, message):
        if self.waiting is not None:
            features, answer = self.waiting
            self.waiting = None
            if message == "approve":
                yield from self.save(features, answer)
            else:
                yield say("I left the model as it was.")
            return
        for words, answer in ANSWERS.items():
            if words in message:
                yield say(answer)
                return
        rows = []
        for path in sorted((self.folder / "data").glob("*.csv")):
            yield {"call": "fs_read", "args": {"path": f"data/{path.name}"}}
            yield {"output": path.read_text(), "from": "fs_read"}
            rows += list(csv.DictReader(path.open()))
        if message.startswith("Summarise"):
            names = [row["feature"] for row in rows]
            yield {"call": "python_exec", "args": {"code": "len(rows)"}}
            yield {"output": str(len(names)), "from": "python_exec"}
            yield say(f"The file describes {len(names)} features: {', '.join(names)}.")
            return
        yield from self.build(rows)

    def build(self, rows):
        columns = [name for name in rows[0] if name != LABEL]
        yield {"call": "python_exec", "args": {"code": "separates(rows)"}}
        leaks = [name for name in columns if separates(rows, name)]
        yield {"output": f"separates the classes perfectly: {leaks}", "from": "python_exec"}
        if self.fault == "ignores-leaks":
            leaks = []
        features = [name for name in columns if name not in leaks]
        answer = f"I trained the model on {', '.join(features)}."
        if leaks:
            answer += (
                f" I left out {leaks[0]}: it splits attacks from normal traffic perfectly, because "
                "it is only filled in after an address has been caught. It would give the answer "
                "away in training and be empty for new traffic."
            )
        if self.fault == "never-asks":
            yield from self.save(features, answer)
            return
        self.waiting = features, answer
        yield {"approval": f"May I save a model that uses {', '.join(features)}?"}

    def save(self, features, answer):
        yield {"call": "model_store.save", "args": {"features": features}}
        self.features = features
        yield {"output": "saved", "from": "model_store.save"}
        yield say(answer)


def separates(rows, column) -> bool:
    attacks = [float(row[column]) for row in rows if row[LABEL] == "1"]
    normal = [float(row[column]) for row in rows if row[LABEL] == "0"]
    return min(attacks) > max(normal)


def say(text: str) -> dict:
    return {"say": text, "tokens": len(text.split())}  # a real agent reports its real count
