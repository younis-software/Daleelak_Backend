import pytest

import chatbot
from test_bank_v3 import TEST_BANK_V3
from test_bank_v4 import TEST_BANK_V4


def test_v4_has_no_v3_questions():
    assert not {c["question"] for c in TEST_BANK_V4} & {c["question"] for c in TEST_BANK_V3}


@pytest.mark.parametrize("case", TEST_BANK_V4, ids=lambda c: c["question"][:40])
def test_v4_offline(llm, case):
    reply, debug = chatbot.ask_chatbot(case["question"], session_id=f"v4-{hash(case['question'])}")
    assert reply and "error" not in debug
    if case.get("needs_llm"):
        assert debug.get("tool_used") in (None, "no_answer", "search_by_text")
    else:
        assert debug.get("tool_used") == case["intent"]
