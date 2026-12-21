import atexit
import importlib
import os
import shutil
import sys
import tempfile
import types
from pathlib import Path

NEEDED = ("chatbot.py", "recommendations.py", "smart_features.py")


def legacy_dir():
    explicit = os.environ.get("DALEELAK_LEGACY_DIR")
    if explicit is not None:
        cands = [explicit]
    else:
        cands = ["/mnt/user-data/uploads", str(Path(__file__).resolve().parents[2])]
    for c in cands:
        if c and all((Path(c) / n).exists() for n in NEEDED):
            return Path(c)
    return None


class LegacyModules:
    def __init__(self, src, csv_name="amman_places_final_v3.csv"):
        self.tmp = Path(tempfile.mkdtemp(prefix="legacy_copy_"))
        for f in list(NEEDED) + ["road_distance.py", csv_name]:
            if (src / f).exists():
                shutil.copy(src / f, self.tmp / f)
        if not (self.tmp / "road_distance.py").exists():
            (self.tmp / "road_distance.py").write_text("def road_distances(*a, **k):\n    return None\n")
        self._cwd = os.getcwd()
        self._old_engine_env = os.environ.get("DALEELAK_SEARCH_ENGINE")
        os.environ["DALEELAK_SEARCH_ENGINE"] = "legacy"
        os.chdir(self.tmp)
        sys.path.insert(0, str(self.tmp))
        stub = types.ModuleType("groq")

        class Groq:
            def __init__(self, *a, **k):
                pass
        stub.Groq = Groq
        self._old_groq = sys.modules.get("groq")
        sys.modules["groq"] = stub
        for m in ("recommendations", "smart_features", "chatbot"):
            sys.modules.pop(m, None)
        real_register = atexit.register
        atexit.register = lambda func, *a, **k: func
        try:
            self.recommendations = importlib.import_module("recommendations")
            self.smart_features = importlib.import_module("smart_features")
            self.chatbot = importlib.import_module("chatbot")
        finally:
            atexit.register = real_register

    def close(self):
        os.chdir(self._cwd)
        if self._old_engine_env is None:
            os.environ.pop("DALEELAK_SEARCH_ENGINE", None)
        else:
            os.environ["DALEELAK_SEARCH_ENGINE"] = self._old_engine_env
        if str(self.tmp) in sys.path:
            sys.path.remove(str(self.tmp))
        for m in ("recommendations", "smart_features", "chatbot"):
            sys.modules.pop(m, None)
        if self._old_groq is not None:
            sys.modules["groq"] = self._old_groq
        else:
            sys.modules.pop("groq", None)
        shutil.rmtree(self.tmp, ignore_errors=True)
