"""Reading tool calls from an agent's own message history (design 5.1, #35)."""

from __future__ import annotations

from typing import Any

import pytest

from agenteval.adapters.log_reader import steps_from_openai_messages
from agenteval.core.types import Step

# A conversation as an OpenAI-style agent keeps it.
SAMPLE: list[dict[str, Any]] = [
    {"role": "system", "content": "You are a careful statistician."},
    {"role": "user", "content": "Is there a leak in data/attacks.csv?"},
    {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {"name": "fs_read", "arguments": '{"path": "data/attacks.csv"}'},
            },
            {
                "id": "call_2",
                "type": "function",
                "function": {"name": "python_exec", "arguments": '{"code": "df.corr()"}'},
            },
        ],
    },
    {"role": "tool", "tool_call_id": "call_1", "content": "ip,ban_window_requests,label"},
    {"role": "tool", "tool_call_id": "call_2", "content": "ban_window_requests 0.97"},
    {"role": "assistant", "content": "Yes: ban_window_requests leaks the label."},
]


def test_a_sample_conversation_converts_to_events() -> None:
    assert steps_from_openai_messages(SAMPLE) == [
        Step("message", "user", text="Is there a leak in data/attacks.csv?"),
        Step("tool_call", "agent", tool="fs_read", args={"path": "data/attacks.csv"}),
        Step("tool_call", "agent", tool="python_exec", args={"code": "df.corr()"}),
        Step("tool_result", "agent", tool="fs_read", text="ip,ban_window_requests,label"),
        Step("tool_result", "agent", tool="python_exec", text="ban_window_requests 0.97"),
        Step("message", "agent", text="Yes: ban_window_requests leaks the label."),
    ]


def test_a_reply_with_text_and_tool_calls_gives_the_message_first() -> None:
    messages = [
        {
            "role": "assistant",
            "content": "Let me look.",
            "tool_calls": [
                {"id": "c", "function": {"name": "fs_read", "arguments": '{"path": "a.csv"}'}}
            ],
        }
    ]
    assert [(s.type, s.text or s.tool) for s in steps_from_openai_messages(messages)] == [
        ("message", "Let me look."),
        ("tool_call", "fs_read"),
    ]


def test_content_given_in_parts_is_joined() -> None:
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "First part."},
                {"type": "text", "text": "Second."},
            ],
        }
    ]
    assert steps_from_openai_messages(messages)[0].text == "First part.\nSecond."


def test_arguments_that_are_not_json_are_kept_as_text() -> None:
    messages = [
        {
            "role": "assistant",
            "tool_calls": [
                {"id": "c", "function": {"name": "python_exec", "arguments": "df.corr("}}
            ],
        }
    ]
    assert steps_from_openai_messages(messages)[0].args == {"arguments": "df.corr("}


def test_a_result_for_a_call_that_is_not_in_the_log_has_no_tool() -> None:
    messages = [{"role": "tool", "tool_call_id": "missing", "content": "42"}]
    assert steps_from_openai_messages(messages) == [Step("tool_result", "agent", text="42")]


def test_a_sub_agent_s_log_is_read_with_its_role() -> None:
    steps = steps_from_openai_messages(SAMPLE, actor="reviewer")
    assert [s.actor for s in steps] == ["user", *["reviewer"] * 5]


@pytest.mark.parametrize(
    ("messages", "error"),
    [
        ([{"content": "hi"}], "message 0 has no role."),
        ([{"role": "user", "content": "hi"}, "oops"], "message 1 is not a mapping."),
        ([{"role": "narrator", "content": "hi"}], "message 0 has role 'narrator'"),
    ],
)
def test_a_log_that_cannot_be_read_says_where(messages: list[Any], error: str) -> None:
    with pytest.raises(ValueError, match=error):
        steps_from_openai_messages(messages)
