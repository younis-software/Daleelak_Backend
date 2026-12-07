import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]

MUTATIONS = [
    ("norm-alef", "text_utils.py", 'text = re.sub(r"[إأآا]", "ا", text)', "pass", "alef variants no longer unified"),
    ("norm-taa", "text_utils.py", 'text = re.sub(r"ة", "ه", text)', "pass", "taa marbuta no longer unified"),
    ("prefix-strip", "text_utils.py", 'if word.startswith(p) and len(word) - len(p) >= 3:', 'if False:', "Arabic prefixes not stripped"),
    ("en-boundary", "text_utils.py", 'return re.search(r"\\b" + re.escape(nt) + r"(?:s|es)?\\b", norm_text) is not None', 'return nt in norm_text', "English terms match inside words"),
    ("en-stem", "text_utils.py", 'return token[:-1]\n    return token', 'return token', "English plural stemming off"),
    ("neg-regex", "resources.py", 'r"(?:^|[\\s،,])(?:بديش|ما بدي|ما بدنا|مش|مو|بدون|غير|ليس|not|no|without|except)', 'r"(?:^|[\\s،,])(?:QQQ)', "negation words ignored"),
    ("price-detect", "query_parser.py", "price = find_price_levels(cleaned)", "price = None", "price words ignored"),
    ("day-detect", "query_parser.py", "p.day = find_day(query)", "p.day = None", "opening day in text ignored"),
    ("nearby-detect", "query_parser.py", "p.nearby = any(", "p.nearby = False and any(", "'near X' no longer detected"),
    ("consume-concepts", "query_parser.py", "kept.extend(t for t in terms if t not in consumed)", "kept.extend(terms)", "concept/category words leak into keyword scoring"),
    ("cat-boundary", "query_parser.py", '")(?!ه)"', '")"', "category word boundary rule removed"),
    ("cuisine-off", "query_parser.py", 'if any(term_in(norm_query, t) for t in rule["terms"]):', 'if False:', "dish rules ignored"),
    ("stopwords", "query_parser.py", "if tok in drop or core_text(tok) in _STOP_CORE:", "if False:", "stop words kept"),
    ("f-exclude", "filters.py", "base &= ~cat_mask(rf.exclude_categories)", "pass", "excluded categories ignored"),
    ("f-include", "filters.py", "mask = with_cats", "pass", "category filter not applied"),
    ("f-hint-relax", "filters.py", 'if with_cats.any() or rf.include_source != "hint":', 'if True:', "hint categories never relaxed"),
    ("f-price", "filters.py", "mask &= price_mask", "pass", "price filter not applied"),
    ("f-price-relax", "filters.py", 'flags["relaxed_price"] = True', 'flags["relaxed_price"] = False', "price relaxation not reported"),
    ("f-open", "filters.py", "base &= self._open_mask(rf.open_on)", "pass", "opening-day filter ignored"),
    ("f-closed-word", "filters.py", 'return "مغلق" not in v', 'return True', "closed days kept"),
    ("f-unknown-hours", "filters.py", 'return self.unknown_hours == "include"', 'return True', "unknown hours always kept"),
    ("f-radius", "filters.py", 'idx = [i for i in idx if distance.get(i, float("inf")) <= rf.near["radius_km"]]', 'pass', "near radius ignored"),
    ("f-within", "filters.py", "inside = [i for i in idx if self.areas.row_in_area(i, rf.area, distance.get(i))]", "inside = list(idx)", "'in area' not restricted"),
    ("f-outside-flag", "filters.py", 'flags["outside_area"] = True', 'pass', "outside-area fallback not flagged"),
    ("f-whitelist", "filters.py", 'base &= df["Place ID"].isin(rf.place_ids).to_numpy()', 'pass', "place_ids whitelist ignored"),
    ("f-impossible", "filters.py", "if rf.impossible:\n            return FilterOutcome([], {}, flags, matched)", "if False:\n            return FilterOutcome([], {}, flags, matched)", "unknown explicit filters silently ignored"),
    ("f-day-unknown", "filters.py", 'rf.warnings.append(f"unknown day: {req_filters.open_on}")', 'pass', "unknown day not reported"),
    ("area-radius", "resources.py", "NEIGHBORHOOD_RADIUS_KM = 2.5", "NEIGHBORHOOD_RADIUS_KM = 0.01", "neighbourhood radius broken"),
    ("area-haversine", "areas.py", "a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2", "a = math.sin(dphi / 2) ** 2 + math.sin(dl / 2) ** 2", "distance formula wrong"),
    ("kw-name-hit", "keyword_engine.py", "if meaningful and meaningful <= tset:", "if False:", "exact-name detection off"),
    ("kw-fuzzy", "keyword_engine.py", "cutoff=0.85", "cutoff=1.01", "typo tolerance off"),
    ("kw-informative", "keyword_engine.py", "INFORMATIVE_DF_RATIO = 0.5", "INFORMATIVE_DF_RATIO = 2.0", "common words count as informative"),
    ("kw-field-weights", "keyword_engine.py", 'FIELD_WEIGHTS = {"name_ar": 3.0, "name_en": 3.0,', 'FIELD_WEIGHTS = {"name_ar": 0.0, "name_en": 0.0,', "names not indexed"),
    ("kw-idf", "keyword_engine.py", "scores[doc] += qw * idf * tf", "scores[doc] += qw * tf", "IDF ignored"),
    ("sem-cap", "semantic_engine.py", "min(best, 0.9)", "best", "category affinity cap removed"),
    ("sem-noisy-or", "semantic_engine.py", "miss[i] *= (1 - min(aff, 0.99))", "miss[i] = min(miss[i], 1 - min(aff, 0.99))", "concepts no longer combine"),
    ("sem-names", "semantic_engine.py", "if normalize_ar(word) in self._name_norm[i]:", "if False:", "name hints ignored"),
    ("sem-tags", "semantic_engine.py", "if tag in self._tags[i]:", "if False:", "tag affinity ignored"),
    ("sem-signal", "semantic_engine.py", "return scores, reasons, bool(scores.max() > 0)", "return scores, reasons, True", "semantic always claims a signal"),
    ("emb-cache", "semantic_engine.py", "if path and path.exists():", "if False:", "embedding cache never used"),
    ("area-earth-radius", "areas.py", "r = 6371.0\n    p1", "r = 6000.0\n    p1", "wrong Earth radius"),
    ("area-dl-degrees", "areas.py", "math.radians(lon2 - lon1)", "(lon2 - lon1)", "longitude difference not converted to radians"),
    ("area-no-factor-2", "areas.py", "return 2 * r * math.asin(math.sqrt(a))", "return r * math.asin(math.sqrt(a))", "haversine missing factor 2"),
    ("area-swap-args", "filters.py", "haversine_km(origin[0], origin[1], lat, lon)", "haversine_km(origin[0], origin[1], lon, lat)", "place lat/lon swapped"),
    ("conf-inverted", "engine.py", "confident = bool(", "confident = not bool(", "confidence inverted"),
    ("conf-no-filter", "engine.py", "rf.has_confident_filter or informative or parsed.cuisine", "informative or parsed.cuisine", "category/price/area no longer confident"),
    ("conf-no-informative", "engine.py", "rf.has_confident_filter or informative or parsed.cuisine", "rf.has_confident_filter or parsed.cuisine", "discriminating keyword no longer confident"),
    ("conf-no-cuisine", "engine.py", "rf.has_confident_filter or informative or parsed.cuisine", "rf.has_confident_filter or informative", "dish rule no longer confident"),
    ("conf-embedding", "engine.py", 'or (sem_res.has_signal and "concept" in sem_res.backends)', "or sem_res.has_signal", "embedding score alone makes it confident"),
    ("conf-no-concept", "engine.py", 'or (sem_res.has_signal and "concept" in sem_res.backends)', "or False", "concept signal no longer confident"),
    ("fc-no-include", "filters.py", "return bool(self.include_categories or self.price_levels or self.area or self.near)", "return bool(self.price_levels or self.area or self.near)", "category filter not confident"),
    ("fc-no-price", "filters.py", "return bool(self.include_categories or self.price_levels or self.area or self.near)", "return bool(self.include_categories or self.area or self.near)", "price filter not confident"),
    ("fc-no-area", "filters.py", "return bool(self.include_categories or self.price_levels or self.area or self.near)", "return bool(self.include_categories or self.price_levels or self.near)", "area filter not confident"),
    ("fc-no-near", "filters.py", "return bool(self.include_categories or self.price_levels or self.area or self.near)", "return bool(self.include_categories or self.price_levels or self.area)", "near filter not confident"),
    ("r-quality", "ranker.py", "return (bayes - lo) / (hi - lo) if hi > lo else np.full(len(bayes), 0.5)", "return np.full(len(bayes), 0.5)", "rating no longer influences order"),
    ("r-prox", "ranker.py", "return math.exp(-distance / cfg.distance_scale_km)", "return 0.0", "proximity ignored"),
    ("r-fuse-both", "ranker.py", "return {i: (wk * kw[i] + ws * sem[i]) / (wk + ws) for i in candidates}", "return {i: kw[i] for i in candidates}", "semantic score ignored in fusion"),
    ("r-fuse-floor", "ranker.py", "base = cfg.filter_floor if has_filters else 0.0", "base = 0.0", "filter-only relevance floor removed"),
    ("r-rrf", "ranker.py", "out[i] = 1.0 / (k + r)", "out[i] = 0.0", "RRF broken"),
    ("e-name-bonus", "ranker.py", "name_match_bonus: float = 0.25", "name_match_bonus: float = 0.0", "exact name no longer wins"),
    ("e-confident", "engine.py", "rf.has_confident_filter or informative or parsed.cuisine", "True or informative", "always confident"),
    ("e-no-understanding", "engine.py", "no_understanding = not (kw_signal or sem_signal or rf.has_structured or parsed.cuisine)", "no_understanding = False", "gibberish returns arbitrary places"),
    ("e-topn", "engine.py", "top = scored[:req.top_n]", "top = scored", "top_n ignored"),
    ("e-sort", "engine.py", "scored.sort(key=lambda t: (-round(t[0], 6), -t[1], t[2]))", "scored.sort(key=lambda t: t[2])", "results not sorted by score"),
    ("e-empty-conf", "engine.py", "if not results:\n            confident = False", "if False:\n            confident = False", "empty results may be confident"),
    ("e-matched-by", "engine.py", 'matched_by.append("semantic")', "pass", "matched_by never reports semantic"),
    ("e-cuisine-names", "engine.py", "idx = [i for i in idx if i in allowed] or [i for i in cuisine_names]", "pass", "dish-in-name restriction removed"),
    ("e-mode-kw", "engine.py", 'any(i in name_hits for i in cand)) and mode != "semantic"', 'any(i in name_hits for i in cand))', "semantic mode still uses keywords"),
    ("e-mode-sem", "engine.py", "sem_signal = sem_res.has_signal and mode != \"keyword\"", "sem_signal = sem_res.has_signal", "keyword mode still uses semantics"),
    ("e-fresh", "engine.py", "if self.repo.version() != self.built_version:", "if False:", "indexes never rebuilt on data change"),
    ("c-topn", "contracts.py", "or not (1 <= top_n <= MAX_TOP_N)", "or False", "top_n not validated"),
    ("c-price", "contracts.py", "if not plist or any(x not in (1, 2, 3) for x in plist):", "if False:", "price_level not validated"),
    ("c-empty", "contracts.py", "if not req.query and not _has_any_filter(filters):", "if False:", "empty request accepted"),
    ("repo-version", "repository.py", "self._version = hashlib.sha1(raw).hexdigest()[:12]", 'self._version = "x"', "version never changes"),
    ("repo-dedupe", "repository.py", "drop_duplicates(subset=[COL_ID], keep=\"first\")", "copy()", "duplicate Place IDs kept"),
    ("svc-note", "service.py", 'note = (resp.note["ar"], resp.note["en"]) if resp.note else None', "note = None", "smart_search drops notes"),
    ("svc-off", "service.py", 'return "keyword" if os.environ.get("HYBRID_SEARCH", "on").lower() == "off" else "hybrid"', 'return "hybrid"', "HYBRID_SEARCH=off switch dead"),
    ("api-400", "api.py", "return jsonify({\"error\": str(exc)}), 400\n\n\n@blueprint", "return jsonify({\"error\": str(exc)}), 200\n\n\n@blueprint", "invalid request returns 200"),
]


def run_suite(pkg_dir, csv, extra=()):
    env = dict(os.environ, DALEELAK_PLACES_CSV=str(csv), PYTHONDONTWRITEBYTECODE="1")
    if "--ignore-legacy" in extra:
        env["DALEELAK_LEGACY_DIR"] = "/nonexistent"
        extra = [e for e in extra if e != "--ignore-legacy"]
    cmd = [sys.executable, "-m", "pytest", str(pkg_dir / "tests"), "-q", "-x", "-p", "no:cacheprovider", *extra]
    r = subprocess.run(cmd, cwd=pkg_dir.parent, env=env, capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip().splitlines()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", default=os.environ.get("DALEELAK_PLACES_CSV"))
    ap.add_argument("--only")
    ap.add_argument("--without-legacy", action="store_true",
                    help="skip tests/test_legacy_parity.py (reproduces a machine that has no old chatbot files)")
    args = ap.parse_args()
    if not args.csv or not Path(args.csv).exists():
        sys.exit("pass --csv or set DALEELAK_PLACES_CSV to the real places file")
    killed, survived, invalid = [], [], []
    with tempfile.TemporaryDirectory(prefix="mut_") as tmp:
        tmp = Path(tmp)
        base = tmp / "base" / "search_engine"
        shutil.copytree(PKG, base, ignore=shutil.ignore_patterns("__pycache__", "tools", ".pytest_cache"))
        extra = ["--ignore-legacy"] if args.without_legacy else []
        rc, out = run_suite(base, args.csv, extra)
        print(f"baseline (unmutated): {'PASS' if rc == 0 else 'FAIL'} - {out[-1] if out else ''}")
        if out and "skipped" in out[-1]:
            print("NOTE: some tests are skipped (legacy parity needs the old chatbot files). Mutants that only those "
                  "tests catch will SURVIVE here - the suite must kill every mutant on its own.")
        if rc != 0:
            sys.exit("baseline must pass before mutating")
        for mid, fname, old, new, what in MUTATIONS:
            if args.only and args.only != mid:
                continue
            work = tmp / mid / "search_engine"
            shutil.copytree(base, work)
            f = work / fname
            src = f.read_text(encoding="utf-8")
            if src.count(old) != 1:
                invalid.append((mid, f"pattern found {src.count(old)} times in {fname}"))
                continue
            f.write_text(src.replace(old, new), encoding="utf-8")
            rc, out = run_suite(work, args.csv, extra)
            failed = next((l for l in out if l.startswith("FAILED") or l.startswith("ERROR")), "")
            (killed if rc != 0 else survived).append((mid, what, failed.split(" - ")[0].replace("FAILED ", "")))
            print(f"{'KILLED  ' if rc != 0 else 'SURVIVED'} {mid:18} {what}" + (f"   <- {killed[-1][2].split('::')[-1]}" if rc != 0 else ""))
            shutil.rmtree(tmp / mid)
    total = len(killed) + len(survived)
    print(f"\n{len(killed)}/{total} mutations killed; {len(survived)} survived; {len(invalid)} invalid patterns")
    for mid, why in invalid:
        print("INVALID", mid, why)
    for mid, what, _ in survived:
        print("SURVIVED", mid, "-", what)
    sys.exit(1 if survived or invalid else 0)


if __name__ == "__main__":
    main()
