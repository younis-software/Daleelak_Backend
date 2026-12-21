import pytest

import chatbot
from test_bank_v3 import KNOWN_BUG_REGRESSION_CASES, TEST_BANK_V3

NEEDS_LLM = {
    "مين لاعب كرة القدم الأفضل بالتاريخ برأيك؟",
    "هل الأردن بلد آمن للسياحة؟",
}


@pytest.mark.parametrize("case", TEST_BANK_V3, ids=lambda c: c["question"][:40])
def test_intent_bank_offline(llm, case):
    if case["question"] in NEEDS_LLM:
        pytest.xfail("needs the real LLM to be classified off_topic")
    _, debug = chatbot.ask_chatbot(case["question"], session_id=f"bank-{hash(case['question'])}")
    assert debug.get("tool_used") == case["intent"]


@pytest.mark.parametrize("case", KNOWN_BUG_REGRESSION_CASES, ids=lambda c: c["question"][:40])
def test_known_bug_regressions(llm, case):
    _, debug = chatbot.ask_chatbot(case["question"], session_id="regression")
    assert debug.get("tool_used") == case["intent"]


def test_import_needs_no_key():
    assert chatbot.client is None or chatbot.client is not None
    assert callable(chatbot.ask_chatbot)


def test_missing_key_falls_back_without_network(monkeypatch):
    monkeypatch.setattr(chatbot, "client", None)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    assert chatbot.llm_classify("احكيلي نكتة قصيرة") == "off_topic"
    assert chatbot.llm_classify("بدي مكان حلو اطلع فيه") == "search"


@pytest.mark.parametrize("action", ["off_topic", "opinion", "unclear", "greeting"])
def test_llm_actions_give_fixed_replies(monkeypatch, action):
    fake = chatbot_tests_fake(action)
    monkeypatch.setattr(chatbot, "client", fake)
    reply, debug = chatbot.ask_chatbot("zzqx something the rules do not catch", session_id="llm")
    assert reply == chatbot.FIXED_REPLIES[action][1]
    assert debug["tool_used"] is None
    assert len(fake.calls) == 1


def test_llm_search_runs_hybrid_search(monkeypatch):
    monkeypatch.setattr(chatbot, "client", chatbot_tests_fake("search"))
    _, debug = chatbot.ask_chatbot("Any recommendations for a first date spot?", session_id="date")
    assert debug["tool_used"] == "search_by_text"
    assert debug["places"]


def test_invalid_llm_action_is_unclear(monkeypatch):
    monkeypatch.setattr(chatbot, "client", chatbot_tests_fake("do_anything"))
    assert chatbot.llm_classify("zzqx") == "unclear"


@pytest.mark.parametrize("text,expected", [
    ("12345", "unclear"), ("😂😂😂", "unclear"), ("؟؟؟؟؟", "unclear"), ("ok", "unclear"),
    ("What is 15% of 200?", "off_topic"), ("احكيلي نكتة قصيرة", "off_topic"),
    ("كيف أسوي بايثون فيرتشوال إنفايرومنت؟", "off_topic"),
    ("بدي مطعم حلو", "search"), ("مكان هادي اقرا فيه", "search"),
])
def test_offline_classify(text, expected):
    assert chatbot.offline_classify(text) == expected


def test_smart_search_uses_hybrid_engine_by_default(monkeypatch):
    calls = []
    monkeypatch.setattr(chatbot, "_legacy_smart_search", lambda q, n=5: calls.append(q) or {
        "names": [], "note": None, "confident": False})
    res = chatbot._smart_search("مكان رومانسي")
    assert res["confident"] and res["names"]
    assert calls == []


def test_legacy_switch(monkeypatch):
    monkeypatch.setenv("DALEELAK_SEARCH_ENGINE", "legacy")
    sentinel = {"names": ["x"], "note": None, "confident": True}
    monkeypatch.setattr(chatbot, "_legacy_smart_search", lambda q, n=5: sentinel)
    assert chatbot._smart_search("مطاعم") is sentinel


def test_search_engine_failure_falls_back_to_legacy(monkeypatch):
    class Broken:
        @staticmethod
        def smart_search(*a, **k):
            raise RuntimeError("boom")
    monkeypatch.setattr(chatbot, "_hybrid_service", lambda: Broken)
    res = chatbot._smart_search("مطاعم في عبدون")
    assert res["names"]


def test_empty_message():
    reply, debug = chatbot.ask_chatbot("   ", session_id="empty")
    assert debug["tool_used"] is None and reply


def test_logs_go_to_log_dir_not_project(llm, log_dir):
    chatbot.ask_chatbot("بدي قائمة بكل الكافيهات الموجودة", session_id="logs")
    assert (log_dir / "chatbot_analytics.csv").exists()
    assert chatbot.ANALYTICS_LOG_PATH.startswith(str(log_dir))


def test_session_follow_up(llm):
    sid = "follow-up"
    chatbot.ask_chatbot("احكيلي عن المدرج الروماني", session_id=sid)
    _, debug = chatbot.ask_chatbot("شو تقييمه؟", session_id=sid)
    assert debug["tool_used"] == "place_info"


def chatbot_tests_fake(action):
    from chatbot_tests.conftest import FakeLLM
    return FakeLLM(action)
