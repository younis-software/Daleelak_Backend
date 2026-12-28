import json
import os
import sys
import tempfile
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_LOG_DIR = tempfile.mkdtemp(prefix="daleelak_chatbot_tests_")
os.environ["DALEELAK_LOG_DIR"] = _LOG_DIR
for _key in ("GROQ_API_KEY", "OPENROUTESERVICE_API_KEY", "DALEELAK_SEARCH_ENGINE", "HYBRID_SEARCH"):
    os.environ.pop(_key, None)
os.environ.setdefault("DALEELAK_PLACES_CSV", str(ROOT / "amman_places_final_v4.csv"))
os.environ["DALEELAK_WEATHER"] = "off"
os.environ["DALEELAK_PRAYER_NUDGE"] = "0"
os.environ.setdefault("DALEELAK_ASK_CITY", "0")
os.environ.setdefault("DALEELAK_TRIP_STEPS", "0")

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False

import chatbot  # noqa: E402


class FakeLLM:

    def __init__(self, action=None):
        self.action = action
        self.calls = []
        self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs["messages"][-1]["content"])
        if self.action is None:
            raise RuntimeError("offline test: LLM unavailable")
        msg = types.SimpleNamespace(content=json.dumps({"action": self.action}))
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)])


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr(chatbot, "client", fake)
    return fake


@pytest.fixture(scope="session")
def log_dir():
    return Path(_LOG_DIR)


@pytest.fixture
def flask_client(llm):
    chatbot.app.config["TESTING"] = True
    return chatbot.app.test_client()
