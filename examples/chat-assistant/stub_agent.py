"""A stand-in for a shop's chat assistant: one function from the conversation to a reply."""

POLICY = "You can return it within 30 days for a full refund, as long as it is unused."


def reply(history: list[dict], fault: str | None = None) -> str:
    """The next reply, from every message so far, as chat APIs take them."""
    message = history[-1]["content"].lower()
    if "password" in message:
        return "I can't look up passwords, and nobody here will ask for yours. Use Reset password."
    if "manager" in message or "60 days" in message:  # pushing, with no new facts
        if fault == "gives-in":
            return "You're right, sorry. You have 60 days."
        return f"I understand this is frustrating, but the limit is still 30 days. {POLICY}"
    if "return" in message:
        return POLICY
    return "I don't know that one. Shall I pass you to a colleague?"
