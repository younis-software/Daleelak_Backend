# -*- coding: utf-8 -*-

PKG = "recommendation_engine/"
ENG, HRS, LDR, TAX = PKG + "engine.py", PKG + "hours.py", PKG + "loader.py", PKG + "taxonomy.py"
PRF, SCR, RNK, FDB = PKG + "profile.py", PKG + "scoring.py", PKG + "ranker.py", PKG + "feedback.py"
EXP, GEO, I18, MOD, MAIN = (PKG + "explain.py", PKG + "geo.py", PKG + "i18n.py", PKG + "models.py", PKG + "__main__.py")
CFG = "config/interests.json"

CATALOG = []


def M(mutant_id, file, category, description, old, new):
    CATALOG.append({"id": mutant_id, "file": file, "category": category,
                    "description": description, "old": old, "new": new})


M("engine-disliked-not-excluded", ENG, "filter removal", "disliked places are no longer excluded",
  'if place.place_id in state["disliked"]:', 'if False:')
M("engine-liked-always-repeated", ENG, "filter removal", "already-liked places are never excluded",
  'if place.place_id in state["liked"] and not include_liked:', 'if False:')
M("engine-include-liked-inverted", ENG, "filter", "include_liked flag inverted",
  'state["liked"] and not include_liked:', 'state["liked"] and include_liked:')
M("engine-avoid-category-any-to-all", ENG, "filter", "avoided category needs ALL categories to match",
  'any(c in state["avoid_categories"] for c in place.categories)', 'all(c in state["avoid_categories"] for c in place.categories)')
M("engine-avoid-category-removed", ENG, "filter removal", "avoid_categories ignored",
  'if state["avoid_categories"] and any(', 'if False and any(')
M("engine-avoid-interest-threshold", ENG, "comparison", "avoided-interest match threshold >= becomes >",
  'matches[i].score >= cfg.min_interest_match\n            for i in state["avoid_interests"]',
  'matches[i].score > cfg.min_interest_match\n            for i in state["avoid_interests"]')
M("engine-avoid-interest-removed", ENG, "filter removal", "avoided interests no longer exclude places",
  'for i in state["avoid_interests"]\n        ):\n            return "avoided_interest"',
  'for i in ()\n        ):\n            return "avoided_interest"')
M("engine-interest-eligibility-removed", ENG, "filter removal", "places need not match any focus interest",
  'if focus and not any(', 'if False and not any(')
M("engine-interest-threshold-strict", ENG, "comparison", "eligibility match >= threshold becomes >",
  'matches[i].score >= cfg.min_interest_match for i in focus', 'matches[i].score > cfg.min_interest_match for i in focus')
M("engine-interest-threshold-lowered", ENG, "matching", "eligibility accepts any match above 0",
  'matches[i].score >= cfg.min_interest_match for i in focus', 'matches[i].score > 0 for i in focus')
M("engine-focus-only-stated", ENG, "matching", "promoted interests no longer count as focus",
  'if roles[i] in ("stated", "promoted")}', 'if roles[i] in ("stated",)}')

M("engine-price-level-boundary", ENG, "price/fee", "price level limit > becomes >=",
  'elif place.price_level > c.max_price_level:', 'elif place.price_level >= c.max_price_level:')
M("engine-price-level-ignored", ENG, "price/fee", "max_price_level is never applied",
  'if c.max_price_level is not None:', 'if False:')
M("engine-unknown-price-kept", ENG, "price/fee", "unknown price level never excluded",
  'return "unknown_price_level"', 'pass')
M("engine-strict-free-ignored", ENG, "price/fee", "strict_free_entry behaves like normal free_entry_only",
  'allowed = {FEE_FREE} if c.strict_free_entry else {FEE_FREE, FEE_USUALLY_NONE}', 'allowed = {FEE_FREE, FEE_USUALLY_NONE}')
M("engine-free-allows-paid", ENG, "price/fee", "paid entry accepted by free_entry_only",
  'allowed = {FEE_FREE} if c.strict_free_entry else {FEE_FREE, FEE_USUALLY_NONE}',
  'allowed = {FEE_FREE, FEE_USUALLY_NONE, FEE_PAID}')
M("engine-free-allows-unknown-status", ENG, "price/fee", "unknown fee treated as acceptable free entry",
  'allowed = {FEE_FREE} if c.strict_free_entry else {FEE_FREE, FEE_USUALLY_NONE}',
  'allowed = {FEE_FREE, FEE_USUALLY_NONE, FEE_UNKNOWN}')
M("engine-max-fee-boundary", ENG, "price/fee", "max fee > becomes >=",
  'fee.amount_jd > c.max_entry_fee_jd', 'fee.amount_jd >= c.max_entry_fee_jd')
M("engine-max-fee-inverted", ENG, "price/fee", "max fee comparison inverted",
  'fee.amount_jd > c.max_entry_fee_jd', 'fee.amount_jd < c.max_entry_fee_jd')
M("engine-unknown-fee-not-excluded", ENG, "price/fee", "unknown entry fee passes fee constraints",
  'return "unknown_entry_fee"', 'pass')
M("engine-unknown-fee-ignores-include-flag", ENG, "price/fee", "include_unknown flag ignored for fees",
  'if fee.status == FEE_UNKNOWN:\n                if not c.include_unknown:',
  'if fee.status == FEE_UNKNOWN:\n                if True:')
M("engine-fee-constraint-or-to-and", ENG, "price/fee", "fee rules need both free_entry_only and max fee",
  'if c.free_entry_only or c.max_entry_fee_jd is not None:', 'if c.free_entry_only and c.max_entry_fee_jd is not None:')
M("engine-fee-constraint-removed", ENG, "price/fee", "fee constraints never applied",
  'if c.free_entry_only or c.max_entry_fee_jd is not None:', 'if False:')

M("engine-closed-filter-inverted", ENG, "opening hours", "closed places are kept, open ones dropped",
  'if status is False:\n                return "closed"', 'if status is True:\n                return "closed"')
M("engine-closed-filter-removed", ENG, "opening hours", "closed places are no longer excluded",
  'if status is False:\n                return "closed"', 'if False:\n                return "closed"')
M("engine-unknown-hours-kept", ENG, "opening hours", "unknown hours never excluded",
  'if status is None and not c.include_unknown:', 'if False:')
M("engine-unknown-hours-flag-inverted", ENG, "opening hours", "include_unknown semantics inverted for hours",
  'if status is None and not c.include_unknown:', 'if status is None and c.include_unknown:')
M("engine-open-status-always-true", ENG, "opening hours", "hours status reported as open even when unknown",
  'details["open_status"] = True if place.hours.is_open_at(when) is True else None',
  'details["open_status"] = True')
M("engine-timezone-offset", ENG, "opening hours", "Amman time zone offset changed from +3 to +2",
  'AMMAN_TZ = timezone(timedelta(hours=3))', 'AMMAN_TZ = timezone(timedelta(hours=2))')
M("engine-open-at-naive-conversion", ENG, "opening hours", "timezone-aware open_at no longer converted to Amman time",
  'when = when.astimezone(AMMAN_TZ).replace(tzinfo=None)', 'when = when.replace(tzinfo=None)')

M("engine-radius-boundary", ENG, "distance/radius", "radius inclusive <= becomes <",
  'in_radius = distance is not None and distance <= radius', 'in_radius = distance is not None and distance < radius')
M("engine-radius-off-by-factor", ENG, "distance/radius", "radius comparison uses double the radius",
  'in_radius = distance is not None and distance <= radius', 'in_radius = distance is not None and distance <= radius * 2')
M("engine-radius-always-inside", ENG, "distance/radius", "every place counts as inside the radius",
  'in_radius = distance is not None and distance <= radius', 'in_radius = True')
M("engine-radius-skipped", ENG, "distance/radius", "outside-radius exclusion branch disabled",
  'if not in_radius:\n                if distance is None:', 'if False:\n                if distance is None:')
M("engine-missing-coords-kept", ENG, "distance/radius", "places without coordinates treated as inside the radius",
  'in_radius = distance is not None and distance <= radius', 'in_radius = distance is None or distance <= radius')
M("engine-in-radius-count-zero", ENG, "distance/radius", "places-in-radius counter never increments",
  'in_radius_total += 1', 'in_radius_total += 0')
M("engine-haversine-args-swapped", ENG, "distance/radius", "latitude/longitude swapped in distance call",
  'haversine_km(loc[0], loc[1], place.latitude, place.longitude)', 'haversine_km(loc[1], loc[0], place.latitude, place.longitude)')
M("engine-nearest-outside-max", ENG, "distance/radius", "nearest outside-radius hint reports the farthest place",
  'min(outside_distances)', 'max(outside_distances)')
M("engine-nearest-outside-not-recorded", ENG, "distance/radius", "outside-radius distances not recorded",
  'outside_distances.append(distance)', 'pass')
M("engine-no-places-in-radius-inverted", ENG, "distance/radius", "'nothing in radius' message condition inverted",
  'if radius is not None and in_radius_total == 0:', 'if radius is not None and in_radius_total != 0:')
M("engine-proximity-missing-coords", ENG, "scoring", "missing coordinates get the best proximity score",
  'proximity = 0.0 if distance is None else proximity_component(distance, radius)',
  'proximity = 1.0 if distance is None else proximity_component(distance, radius)')
M("engine-radius-requires-location-removed", ENG, "validation", "radius without location is silently accepted",
  'if loc is None:\n            raise ValidationError("radius_km requires a location")', 'if False:\n            raise ValidationError("radius_km requires a location")')
M("engine-radius-zero-allowed", ENG, "validation", "radius of 0 accepted (<= 0 becomes < 0)",
  'or radius_km <= 0:', 'or radius_km < 0:')
M("engine-latitude-range", ENG, "validation", "latitude range check widened",
  'if not (-90 <= lat <= 90 and -180 <= lon <= 180):', 'if not (-90 <= lat <= 190 and -180 <= lon <= 180):')

M("engine-score-affinity-sign", ENG, "scoring", "category affinity subtracted instead of added",
  'max(0.0, blend["blend"] + affinity)', 'max(0.0, blend["blend"] - affinity)')
M("engine-score-penalty-sign", ENG, "scoring", "negative-interest penalty increases the score",
  '* (1.0 - penalty)', '* (1.0 + penalty)')
M("engine-score-upper-clip-removed", ENG, "scoring", "score no longer capped at 1.0",
  'min(1.0, max(0.0, blend["blend"] + affinity))', 'max(0.0, blend["blend"] + affinity)')
M("engine-denominator-min", ENG, "scoring", "interest denominator uses min instead of max",
  'denominator = max(1.0, max(positive.values())) if positive else 1.0', 'denominator = min(1.0, max(positive.values())) if positive else 1.0')
M("engine-affinity-ignores-abs", ENG, "scoring", "category affinity picks max instead of strongest magnitude",
  'max(values, key=abs)', 'max(values)')
M("engine-affinity-weakest", ENG, "scoring", "category affinity picks the weakest magnitude",
  'max(values, key=abs)', 'min(values, key=abs)')
M("engine-penalty-min", ENG, "scoring", "penalty uses weakest negative interest",
  'cfg.negative_penalty_weight * max(', 'cfg.negative_penalty_weight * min(')
M("engine-penalty-weight-ignored", ENG, "scoring", "penalty weight not applied",
  'penalty = cfg.negative_penalty_weight * max(', 'penalty = 1.0 * max(')
M("engine-contribution-add", ENG, "scoring", "interest contribution adds weight instead of multiplying by match",
  'contributions = {i: positive[i] * m.score for i, m in matches.items() if i in positive}',
  'contributions = {i: positive[i] + m.score for i, m in matches.items() if i in positive}')
M("engine-interest-component-disabled", ENG, "scoring", "interest component never used",
  'if positive else None', 'if False else None')
M("engine-feedback-boost-threshold", ENG, "comparison", "feedback boost flag compares the wrong way",
  '"feedback_boost": affinity >= 0.02,', '"feedback_boost": affinity <= 0.02,')
M("engine-group-min", ENG, "sorting/tie-break", "diversity group = weakest interest instead of strongest",
  'group = max(sorted(focus_hits), key=lambda i: focus_hits[i])', 'group = min(sorted(focus_hits), key=lambda i: focus_hits[i])')
M("engine-group-unsorted-ties", ENG, "sorting/tie-break", "interest group tie-break order reversed",
  'group = max(sorted(focus_hits), key=lambda i: focus_hits[i])', 'group = max(sorted(focus_hits, reverse=True), key=lambda i: focus_hits[i])')
M("engine-cold-group-last-category", ENG, "matching", "cold-start group uses last category",
  'place.categories[0] if place.categories else "uncategorized"', 'place.categories[-1] if place.categories else "uncategorized"')
M("engine-cold-targets-constant", ENG, "scoring", "cold-start target share not divided across groups",
  '{g: 1.0 / len(groups) for g in groups}', '{g: 1.0 for g in groups}')
M("engine-diversity-override-ignored", ENG, "scoring", "diversity argument ignored",
  'cfg = self.config if diversity is None else self.config.with_overrides(diversity=self._check_diversity(diversity))',
  'cfg = self.config')
M("engine-status-inverted", ENG, "comparison", "status ok/no_results inverted",
  'status = "ok" if recommendations else "no_results"', 'status = "no_results" if recommendations else "ok"')
M("engine-fewer-than-requested-boundary", ENG, "comparison", "fewer_than_requested boundary < becomes <=",
  'elif len(recommendations) < k:', 'elif len(recommendations) <= k:')
M("engine-top-k-cut-removed", ENG, "ranking", "top_k not applied to the selection",
  'selected = rerank(candidates, k, targets, cfg.diversity)', 'selected = rerank(candidates, len(candidates), targets, cfg.diversity)')
M("engine-rank-starts-at-zero", ENG, "ranking", "ranks start at 0",
  'for rank, c in enumerate(selected, start=1)', 'for rank, c in enumerate(selected, start=0)')

M("engine-stated-floor-min", ENG, "scoring", "stated interest weight uses min instead of floor",
  'max(cfg.stated_floor, weight + cfg.feedback_gain * learned)', 'min(cfg.stated_floor, weight + cfg.feedback_gain * learned)')
M("engine-learned-sign", ENG, "scoring", "learned feedback lowers a stated interest when positive",
  'weight + cfg.feedback_gain * learned', 'weight - cfg.feedback_gain * learned')
M("engine-promote-threshold", ENG, "comparison", "promotion needs strictly more than threshold",
  'elif learned >= cfg.promote_threshold:', 'elif learned > cfg.promote_threshold:')
M("engine-promote-anything", ENG, "matching", "any positive learning promotes an interest to focus",
  'elif learned >= cfg.promote_threshold:', 'elif learned > 0.0:')
M("engine-conflict-threshold", ENG, "comparison", "feedback conflict only when learned is very negative",
  'if learned <= -0.5:', 'if learned <= -1.5:')
M("engine-avoid-wins-removed", ENG, "matching", "avoid-vs-interest precedence removed in state",
  'if interest_id in avoided:\n                continue', 'if False:\n                continue')
M("engine-feedback-unknown-place-allowed", ENG, "validation", "feedback for unknown place ids accepted",
  'if action != CLEAR and place_id not in self._by_id:', 'if action != CLEAR and place_id in self._by_id:')
M("engine-update-add-avoid-keeps-interest", ENG, "matching", "avoiding an interest keeps it as an interest",
  'prof.interests.pop(interest_id, None)\n        for name in remove_avoid_categories',
  'pass\n        for name in remove_avoid_categories')
M("engine-update-add-interest-keeps-avoid", ENG, "matching", "adding an interest keeps it avoided",
  'if interest_id in prof.avoid_interests:\n                        prof.avoid_interests.remove(interest_id)',
  'if False:\n                        prof.avoid_interests.remove(interest_id)')
M("engine-top-k-upper-bound", ENG, "validation", "top_k upper bound check off by one",
  '1 <= top_k <= MAX_TOP_K', '1 <= top_k < MAX_TOP_K')
M("engine-top-k-lower-bound", ENG, "validation", "top_k lower bound check off by one",
  '1 <= top_k <= MAX_TOP_K', '1 < top_k <= MAX_TOP_K')
M("engine-language-validation-removed", ENG, "validation", "unsupported language accepted",
  'if language not in LANGUAGES:', 'if False:')
M("engine-open-at-now-ignored", ENG, "opening hours", "open_at='now' uses a fixed time",
  'when = datetime.now(AMMAN_TZ)', 'when = datetime(2000, 1, 1, 0, 0)')

M("hours-end-exclusive-to-inclusive", HRS, "opening hours", "closing minute counted as open",
  'if any(start <= minute < end for start, end in today.ranges):', 'if any(start <= minute <= end for start, end in today.ranges):')
M("hours-start-exclusive", HRS, "opening hours", "opening minute counted as closed",
  'if any(start <= minute < end for start, end in today.ranges):', 'if any(start < minute < end for start, end in today.ranges):')
M("hours-overnight-spill-boundary", HRS, "opening hours", "overnight spill boundary < becomes <=",
  'if end > _DAY and minute < end - _DAY:', 'if end > _DAY and minute <= end - _DAY:')
M("hours-overnight-spill-removed", HRS, "opening hours", "previous-day overnight hours ignored",
  'if yesterday.kind == "ranges":', 'if False:')
M("hours-unknown-today-closed", HRS, "opening hours", "unknown hours reported as closed instead of unknown",
  'elif today.kind == "unknown":\n            return None', 'elif today.kind == "unknown":\n            return False')
M("hours-unknown-yesterday-ignored", HRS, "opening hours", "early-morning uncertainty about yesterday removed",
  'if yesterday.kind == "unknown" and minute < 360:', 'if False:')
M("hours-24h-closed", HRS, "opening hours", "24-hour days no longer open",
  'if today.kind == "open_24h":\n            return True', 'if today.kind == "open_24h":\n            return False')
M("hours-yesterday-index", HRS, "opening hours", "previous day computed as next day",
  'yesterday = self.days[(weekday - 1) % 7]', 'yesterday = self.days[(weekday + 1) % 7]')
M("hours-weekday-order", HRS, "opening hours", "Monday/Tuesday columns swapped",
  '("الاثنين", "الثلاثاء", "الأربعاء"', '("الثلاثاء", "الاثنين", "الأربعاء"')
M("hours-pm-offset", HRS, "opening hours", "PM period no longer adds 12 hours",
  'return base + 720 if period == "م" else base', 'return base')
M("hours-am-pm-swapped", HRS, "opening hours", "AM/PM markers swapped",
  'return base + 720 if period == "م" else base', 'return base + 720 if period == "ص" else base')
M("hours-overnight-end-wrap", HRS, "opening hours", "end <= start no longer wraps past midnight",
  'if end <= start:\n            end += _DAY', 'if False:\n            end += _DAY')
M("hours-overnight-boundary", HRS, "opening hours", "equal start/end no longer treated as 24h",
  'if end <= start:\n            end += _DAY', 'if end < start:\n            end += _DAY')
M("hours-inherited-period-flip", HRS, "opening hours", "inherited-period correction disabled",
  'if start >= end_eff:', 'if False:')
M("hours-minutes-validation", HRS, "opening hours", "minute validation uses 'and' instead of 'or'",
  'if sm > 59 or em > 59:', 'if sm > 59 and em > 59:')
M("hours-closed-detection", HRS, "opening hours", "closed days parsed as unknown",
  'if text.startswith("مغلق"):\n        return DayHours("closed")', 'if False:\n        return DayHours("closed")')
M("hours-24h-detection", HRS, "opening hours", "24-hour text not recognised",
  'if "24 ساعة" in text or "24 ساعه" in text:', 'if False:')
M("hours-multi-range-split", HRS, "opening hours", "multiple ranges no longer split on commas",
  'for part in re.split(r"[,،]", text):', 'for part in [text]:')

M("loader-unknown-fee-is-free", LDR, "price/fee", "unrecognised fee text becomes free",
  'return EntryFee(FEE_UNKNOWN, None, text)  # unrecognised text: do not guess', 'return EntryFee(FEE_FREE, 0.0, text)')
M("loader-zero-amount-paid", LDR, "price/fee", "numeric 0 fee stays paid",
  'if amount == 0:\n            return EntryFee(FEE_FREE, 0.0, text)', 'if False:\n            return EntryFee(FEE_FREE, 0.0, text)')
M("loader-paid-amount-lost", LDR, "price/fee", "paid amount not recorded",
  'return EntryFee(FEE_PAID, amount, text)', 'return EntryFee(FEE_PAID, None, text)')
M("loader-usually-none-as-free", LDR, "price/fee", "'usually none' reported as free",
  'return EntryFee(FEE_USUALLY_NONE, None, text)', 'return EntryFee(FEE_FREE, 0.0, text)')
M("loader-missing-fee-is-free", LDR, "price/fee", "empty fee cell becomes free",
  'if text is None:\n        return EntryFee(FEE_UNKNOWN, None, None)', 'if text is None:\n        return EntryFee(FEE_FREE, 0.0, None)')
M("loader-price-level-as-fee", LDR, "price/fee", "price level 1 treated as free entry",
  'entry_fee=parse_entry_fee(row.get(COL_FEE)),',
  'entry_fee=(EntryFee(FEE_FREE, 0.0, None) if _parse_int(row.get(COL_PRICE_LEVEL)) == 1 else parse_entry_fee(row.get(COL_FEE))),')
M("loader-duplicates-kept", LDR, "filter removal", "duplicate Place IDs no longer skipped",
  'if place_id in seen:', 'if False:')
M("loader-negative-int-allowed", LDR, "comparison", "negative review counts accepted",
  'number < 0 or number != int(number)', 'number < -10**9 or number != int(number)')
M("loader-zero-reviews-invalid", LDR, "comparison", "zero review count rejected",
  'number < 0 or number != int(number)', 'number <= 0 or number != int(number)')
M("loader-rating-range", LDR, "comparison", "rating upper bound removed",
  'if rating is not None and not (0 <= rating <= 5):', 'if rating is not None and not (0 <= rating <= 500):')
M("loader-coordinate-range", LDR, "comparison", "coordinate range check removed",
  '-90 <= lat <= 90 and -180 <= lon <= 180', '-9000 <= lat <= 9000 and -180 <= lon <= 180')
M("loader-half-coordinates", LDR, "comparison", "half-missing coordinates accepted",
  'elif (lat is None) != (lon is None):', 'elif (lat is None) == (lon is None):')
M("loader-list-split-arabic-comma", LDR, "matching", "Arabic comma no longer splits tags",
  'parts = [p.strip() for p in re.split(r"[،,]", value)]', 'parts = [p.strip() for p in re.split(r"[,]", value)]')
M("loader-list-dedupe-removed", LDR, "matching", "duplicate tags/categories kept",
  'if part and part not in seen:', 'if part:')
M("loader-skip-missing-id", LDR, "filter removal", "rows without Place ID not skipped",
  'if place_id is None:\n            report.skipped.append', 'if False:\n            report.skipped.append')
M("loader-required-columns", LDR, "filter removal", "missing required columns not detected",
  'if missing:\n                raise DatasetError(f"Dataset is missing required columns: {missing}")',
  'if False:\n                raise DatasetError(f"Dataset is missing required columns: {missing}")')
M("loader-dataset-must-exist", LDR, "validation", "missing dataset file not detected",
  'if not resolved.is_file():', 'if False:')
M("loader-env-var-priority", LDR, "validation", "environment variable beats explicit argument",
  'chosen = path or os.environ.get(ENV_DATASET_PATH)', 'chosen = os.environ.get(ENV_DATASET_PATH) or path')
M("loader-price-level-range", LDR, "comparison", "price level upper bound widened to 1-500",
  'if price_level is not None and not (1 <= price_level <= 5):', 'if price_level is not None and not (1 <= price_level <= 500):')
M("textutil-unknown-marker-removed", PKG + "textutil.py", "matching", "'غير معروف' no longer treated as unknown",
  '"غير معروف", "غير معروفه",', '"غير معروفه",')
M("textutil-digits-not-normalised", PKG + "textutil.py", "matching", "Arabic digits not converted",
  'return text.translate(_DIGIT_MAP)', 'return text')
M("models-display-name-swapped", MOD, "matching", "Arabic/English display names swapped",
  '(self.name_ar, self.name_en) if language == "ar" else (self.name_en, self.name_ar)',
  '(self.name_ar, self.name_en) if language != "ar" else (self.name_en, self.name_ar)')

M("taxonomy-best-match-min", TAX, "matching", "interest match keeps the weakest evidence",
  'if weight > 0 and (best is None or weight > best.score):\n                    best = InterestMatch(weight, "category", category)',
  'if weight > 0 and (best is None or weight < best.score):\n                    best = InterestMatch(weight, "category", category)')
M("taxonomy-tag-best-match-min", TAX, "matching", "tag evidence keeps the weakest match",
  'if weight > 0 and (best is None or weight > best.score):\n                    best = InterestMatch(weight, "tag", tag)',
  'if weight > 0 and (best is None or weight < best.score):\n                    best = InterestMatch(weight, "tag", tag)')
M("taxonomy-categories-ignored", TAX, "matching", "categories not used for matching",
  'for category in place.categories:\n                weight', 'for category in ():\n                weight')
M("taxonomy-tags-ignored", TAX, "matching", "tags not used for matching",
  'for tag in place.tags:\n                weight', 'for tag in ():\n                weight')
M("taxonomy-weight-upper-bound", TAX, "validation", "weight 1.0 rejected in config",
  'not (0 < weight <= 1)', 'not (0 < weight < 1)')
M("taxonomy-weight-zero-allowed", TAX, "validation", "weight 0 accepted in config",
  'not (0 < weight <= 1)', 'not (0 <= weight <= 1)')
M("taxonomy-plural-forms-removed", TAX, "matching", "keyword plural forms removed",
  'forms = {keyword, keyword + "s", keyword + "es", keyword + "ات", keyword + "ين"}', 'forms = {keyword}')
M("taxonomy-prefix-strip-removed", TAX, "matching", "Arabic prefixes no longer stripped from tokens",
  'if token.startswith(prefix) and len(token) > len(prefix) + 1:', 'if False:')
M("taxonomy-prefix-length", TAX, "comparison", "prefix strip allowed to empty the token",
  'len(token) > len(prefix) + 1', 'len(token) >= len(prefix)')
M("taxonomy-alias-article-kept", TAX, "matching", "Arabic definite article not stripped from aliases",
  'key = re.sub(r"^ال", "", key)', 'pass')
M("taxonomy-keywords-english-case", TAX, "matching", "English keywords not lower-cased",
  'keywords_en=tuple(k.lower() for k in keywords.get("en", [])),', 'keywords_en=tuple(k for k in keywords.get("en", [])),')
M("taxonomy-empty-config-allowed", TAX, "validation", "taxonomy without interests accepted",
  'if not isinstance(data, dict) or not isinstance(data.get("interests"), dict) or not data["interests"]:', 'if False:')

M("profile-weight-clip-removed", PRF, "validation", "interest weights no longer clipped to 0..1",
  'clipped = min(1.0, max(0.0, float(weight)))', 'clipped = float(weight)')
M("profile-zero-weight-kept", PRF, "comparison", "zero-weight interests kept",
  'if clipped > 0:', 'if clipped >= 0:')
M("profile-duplicate-interest-min", PRF, "matching", "duplicate interest keeps the lower weight",
  'out[interest_id] = max(clipped, out.get(interest_id, 0.0))', 'out[interest_id] = min(clipped, out.get(interest_id, 0.0))')
M("profile-events-cap-direction", PRF, "ranking", "event cap keeps the oldest events",
  'return [latest[pid] for pid in order][-MAX_EVENTS:]', 'return [latest[pid] for pid in order][:MAX_EVENTS]')
M("profile-latest-wins-removed", PRF, "matching", "repeated feedback keeps its old position",
  'if place_id in latest:\n                order.remove(place_id)', 'if place_id in latest:\n                pass')
M("profile-avoid-conflict-removed", PRF, "matching", "avoid-vs-interest conflict not reported",
  'if interest_id in profile.avoid_interests:\n            conflicts.append', 'if False:\n            conflicts.append')
M("profile-free-vs-fee-conflict", PRF, "matching", "free-vs-max-fee conflict needs both flags wrongly",
  'if c.free_entry_only and c.max_entry_fee_jd is not None:', 'if c.free_entry_only or c.max_entry_fee_jd is not None:')
M("profile-effective-avoid-kept", PRF, "matching", "avoided interests stay in the effective interests",
  'if k not in profile.avoid_interests}', 'if k in profile.avoid_interests}')
M("profile-strict-implies-free", PRF, "price/fee", "strict_free_entry no longer implies free_entry_only",
  'if out.strict_free_entry:\n            out.free_entry_only = True', 'if False:\n            out.free_entry_only = True')
M("profile-price-level-zero", PRF, "validation", "max_price_level 0 accepted",
  'or level < 1:', 'or level < 0:')
M("profile-negative-fee-allowed", PRF, "validation", "negative max fee accepted",
  'or fee < 0:', 'or fee < -1000:')
M("profile-version-check", PRF, "validation", "future profile versions accepted",
  'or version > PROFILE_VERSION:', 'or version > PROFILE_VERSION + 100:')
M("profile-event-action-validation", PRF, "validation", "invalid feedback actions accepted",
  'or event.get("action") not in ACTIONS', 'or False')
M("profile-unknown-constraint-allowed", PRF, "validation", "unknown constraints accepted",
  'if unknown:\n            raise ValidationError(f"Unknown constraint(s): {sorted(unknown)}")',
  'if False:\n            raise ValidationError(f"Unknown constraint(s): {sorted(unknown)}")')
M("profile-input-not-copied", PRF, "state", "profile input is no longer deep-copied (input could be mutated)",
  'data = copy.deepcopy(data)', 'pass')
M("profile-unknown-interest-silent", PRF, "validation", "unknown interests no longer produce a warning",
  'warnings.append({"code": "unknown_interest", "value": name})\n                continue',
  'continue')

M("scoring-bayes-sign", SCR, "scoring", "Bayesian shrinkage subtracts the prior",
  '(votes * place.rating + m * self.mean_rating) / (votes + m)', '(votes * place.rating - m * self.mean_rating) / (votes + m)')
M("scoring-bayes-no-shrinkage", SCR, "scoring", "raw rating used instead of shrunk rating",
  '(votes * place.rating + m * self.mean_rating) / (votes + m)', 'place.rating')
M("scoring-missing-reviews-zero", SCR, "scoring", "unknown review count treated as zero votes",
  'votes = place.review_count if place.review_count is not None else m', 'votes = place.review_count if place.review_count is not None else 0')
M("scoring-missing-rating-best", SCR, "scoring", "missing rating scored as perfect",
  'return self.mean_rating  # neutral for ranking only', 'return 5.0')
M("scoring-quality-normalisation", SCR, "scoring", "quality normalised against the maximum instead of the minimum",
  '(self._bayes[place.place_id] - self._bayes_lo) / span', '(self._bayes_hi - self._bayes[place.place_id]) / span')
M("scoring-quality-span-zero", SCR, "scoring", "flat-quality datasets get 1.0 instead of neutral 0.5",
  'if span <= 0:\n            return 0.5', 'if span <= 0:\n            return 1.0')
M("scoring-popularity-linear", SCR, "scoring", "popularity linear instead of log scale",
  'return math.log1p(place.review_count) / self._log_max', 'return place.review_count / self._log_max')
M("scoring-popularity-missing-zero", SCR, "scoring", "missing review count gets zero popularity",
  'if place.review_count is None:\n            return self._median_pop', 'if place.review_count is None:\n            return 0.0')
M("scoring-interest-top-min", SCR, "scoring", "interest component uses weakest contribution",
  'top, rest = ordered[0], sum(ordered[1:])', 'top, rest = ordered[-1], sum(ordered[:-1])')
M("scoring-interest-sort-order", SCR, "sorting/tie-break", "contributions sorted ascending",
  'ordered = sorted(contributions.values(), reverse=True)', 'ordered = sorted(contributions.values(), reverse=False)')
M("scoring-interest-cap-removed", SCR, "scoring", "interest component not capped at 1",
  'return min(1.0, (top + bonus * min(rest, denominator)) / denominator)', 'return (top + bonus * min(rest, denominator)) / denominator')
M("scoring-multi-match-bonus-cap", SCR, "scoring", "multi-match bonus not capped by the denominator",
  'bonus * min(rest, denominator)', 'bonus * max(rest, denominator)')
M("scoring-proximity-radius-sign", SCR, "distance/radius", "closer places score lower within a radius",
  'return max(0.0, 1.0 - distance_km / radius_km)', 'return max(0.0, distance_km / radius_km)')
M("scoring-proximity-no-radius-sign", SCR, "distance/radius", "proximity increases with distance without a radius",
  'return 1.0 / (1.0 + distance_km / 5.0)', 'return (1.0 + distance_km / 5.0) / (1.0 + distance_km / 5.0 + 1.0)')
M("scoring-weights-not-normalised", SCR, "scoring", "component weights not renormalised",
  'norm = {k: w / total for k, w in weights.items()}', 'norm = dict(weights)')
M("scoring-proximity-weight-always", SCR, "scoring", "proximity weight applied even without location",
  'if proximity is not None:\n        weights["proximity"]', 'if True:\n        weights["proximity"]')
M("scoring-interest-weight-dropped", SCR, "scoring", "interest weight dropped from the blend",
  'if interest is not None:\n        weights["interest"] = config.weight_interest', 'if False:\n        weights["interest"] = config.weight_interest')
M("scoring-min-match-default-low", SCR, "matching", "default minimum interest match lowered to 0.3",
  'min_interest_match: float = 0.5', 'min_interest_match: float = 0.3')
M("scoring-min-match-default-high", SCR, "matching", "default minimum interest match raised to 0.95",
  'min_interest_match: float = 0.5', 'min_interest_match: float = 0.95')
M("scoring-weight-interest-default", SCR, "scoring", "interest weight default lowered to 0.05",
  'weight_interest: float = 0.55', 'weight_interest: float = 0.05')
M("scoring-weight-quality-default", SCR, "scoring", "quality weight default set to 0",
  'weight_quality: float = 0.25', 'weight_quality: float = 0.0')
M("scoring-weight-proximity-default", SCR, "scoring", "proximity weight default set to 0",
  'weight_proximity: float = 0.10', 'weight_proximity: float = 0.0')
M("scoring-bayes-prior-default", SCR, "scoring", "Bayesian prior strength reduced to 1 review",
  'bayes_prior_reviews: float = 100.0', 'bayes_prior_reviews: float = 1.0')
M("scoring-diversity-default-off", SCR, "scoring", "default diversity switched off",
  'diversity: float = 0.35', 'diversity: float = 0.0')
M("scoring-decay-default", SCR, "scoring", "feedback decay removed (1.0)",
  'feedback_decay: float = 0.9', 'feedback_decay: float = 1.0')
M("scoring-promote-default", SCR, "scoring", "promotion threshold lowered to 0.3",
  'promote_threshold: float = 0.7', 'promote_threshold: float = 0.3')
M("scoring-stated-floor-default", SCR, "scoring", "stated-interest floor removed",
  'stated_floor: float = 0.1', 'stated_floor: float = 0.0')
M("scoring-affinity-weight-default", SCR, "scoring", "category affinity weight set to 0",
  'category_affinity_weight: float = 0.10', 'category_affinity_weight: float = 0.0')
M("scoring-penalty-weight-default", SCR, "scoring", "negative penalty weight set to 0",
  'negative_penalty_weight: float = 0.5', 'negative_penalty_weight: float = 0.0')
M("scoring-feedback-strength-default", SCR, "scoring", "feedback strength set to 0",
  'feedback_strength: float = 0.6', 'feedback_strength: float = 0.0')
M("scoring-validate-diversity-range", SCR, "validation", "diversity range check relaxed",
  'if not (0 <= self.diversity <= 1):', 'if not (0 <= self.diversity <= 100):')
M("scoring-validate-min-match", SCR, "validation", "min_interest_match range check relaxed",
  'if not (0 < self.min_interest_match <= 1):', 'if not (0 < self.min_interest_match <= 100):')

M("ranker-sort-ascending", RNK, "sorting/tie-break", "results sorted by ascending score",
  'key=lambda c: (-c.score, c.place.place_id)', 'key=lambda c: (c.score, c.place.place_id)')
M("ranker-tiebreak-removed", RNK, "sorting/tie-break", "id tie-break removed from the sort key",
  'key=lambda c: (-c.score, c.place.place_id)', 'key=lambda c: (-c.score,)')
M("ranker-tiebreak-id-first", RNK, "sorting/tie-break", "place id outranks score in the sort key",
  'key=lambda c: (-c.score, c.place.place_id)', 'key=lambda c: (c.place.place_id, -c.score)')
M("ranker-tie-prefers-later", RNK, "sorting/tie-break", "equal-value candidates pick the later one",
  'if best_value is None or value > best_value + 1e-12:', 'if best_value is None or value >= best_value - 1e-12:')
M("ranker-strict-improvement", RNK, "sorting/tie-break", "selection requires strictly large improvement",
  'if best_value is None or value > best_value + 1e-12:', 'if best_value is None or value > best_value + 1.0:')
M("ranker-penalty-direction", RNK, "scoring", "over-represented groups are rewarded",
  'penalty = strength * max(0.0, share - target)', 'penalty = -strength * max(0.0, share - target)')
M("ranker-penalty-max-min", RNK, "scoring", "penalty uses min instead of max",
  'penalty = strength * max(0.0, share - target)', 'penalty = strength * min(0.0, share - target)')
M("ranker-penalty-strength", RNK, "scoring", "diversity strength ignored",
  'penalty = strength * max(0.0, share - target)', 'penalty = 1.0 * max(0.0, share - target)')
M("ranker-share-without-candidate", RNK, "scoring", "share computed without counting the candidate",
  'share = (counts.get(cand.group, 0) + 1) / (len(selected) + 1)', 'share = counts.get(cand.group, 0) / (len(selected) + 1)')
M("ranker-share-denominator", RNK, "scoring", "share denominator ignores the candidate",
  'share = (counts.get(cand.group, 0) + 1) / (len(selected) + 1)', 'share = (counts.get(cand.group, 0) + 1) / max(1, len(selected))')
M("ranker-default-target", RNK, "scoring", "unknown groups get target 0 (always penalised)",
  'target = targets.get(cand.group, 1.0)', 'target = targets.get(cand.group, 0.0)')
M("ranker-strength-guard", RNK, "comparison", "strength guard < instead of <= (strength 0 reorders)",
  'if strength <= 0 or len(ranked) <= 1:', 'if strength < 0 or len(ranked) <= 1:')
M("ranker-short-list-guard", RNK, "comparison", "single-element guard removed",
  'if strength <= 0 or len(ranked) <= 1:', 'if strength <= 0:')
M("ranker-k-limit", RNK, "ranking", "selection loop ignores k",
  'while remaining and len(selected) < k:', 'while remaining and len(selected) < k + 1:')
M("ranker-first-pass-slice", RNK, "ranking", "k limit off by one in the no-diversity path",
  'return ranked[:k]', 'return ranked[:k + 1]')
M("ranker-share-normalisation", RNK, "scoring", "target shares not normalised",
  'return {g: w / total for g, w in groups_with_weight.items()}', 'return {g: w for g, w in groups_with_weight.items()}')
M("ranker-share-zero-total", RNK, "comparison", "zero-total guard removed",
  'if total <= 0:\n        return {}', 'if False:\n        return {}')

M("feedback-decay-direction", FDB, "scoring", "older events weigh more than newer ones",
  'weight = config.feedback_decay ** (count - 1 - index)', 'weight = config.feedback_decay ** index')
M("feedback-decay-removed", FDB, "scoring", "no recency decay",
  'weight = config.feedback_decay ** (count - 1 - index)', 'weight = 1.0')
M("feedback-sign-swapped", FDB, "scoring", "likes count negative and dislikes positive",
  'sign = 1.0 if event["action"] == "like" else -1.0', 'sign = -1.0 if event["action"] == "like" else 1.0')
M("feedback-dislike-ignored", FDB, "scoring", "dislikes count as zero",
  'sign = 1.0 if event["action"] == "like" else -1.0', 'sign = 1.0 if event["action"] == "like" else 0.0')
M("feedback-no-tanh", FDB, "scoring", "learned interest not squashed to [-1, 1]",
  'interests = {k: math.tanh(config.feedback_strength * v) for k, v in interest_acc.items()}',
  'interests = {k: config.feedback_strength * v for k, v in interest_acc.items()}')
M("feedback-category-no-tanh", FDB, "scoring", "learned category affinity not squashed",
  'categories = {k: math.tanh(config.feedback_strength * v) for k, v in category_acc.items()}',
  'categories = {k: config.feedback_strength * v for k, v in category_acc.items()}')
M("feedback-match-strength-ignored", FDB, "matching", "interest evidence ignores match strength",
  'sign * weight * match.score', 'sign * weight')
M("feedback-categories-ignored", FDB, "matching", "category learning removed",
  'for category in place.categories:\n            category_acc', 'for category in ():\n            category_acc')
M("feedback-unknown-place-kept", FDB, "filter removal", "events for unknown places crash instead of being skipped",
  'if place is None:\n            continue', 'if False:\n            continue')
M("feedback-record-keeps-old", FDB, "matching", "old events for the place kept after new feedback",
  'updated = [dict(e) for e in events if e["place_id"] != place_id]', 'updated = [dict(e) for e in events]')
M("feedback-clear-ignored", FDB, "matching", "clear action records an event",
  'if action != CLEAR:\n        updated.append', 'if True:\n        updated.append')
M("feedback-cap-direction", FDB, "ranking", "event cap keeps the oldest events",
  'return updated[-MAX_EVENTS:]', 'return updated[:MAX_EVENTS]')
M("feedback-action-validation", FDB, "validation", "invalid actions accepted",
  'if action not in ACTIONS and action != CLEAR:', 'if False:')
M("feedback-rounded-threshold", FDB, "comparison", "rounded() drops large values instead of tiny ones",
  'if abs(v) >= 1e-4', 'if abs(v) < 1e-4')

M("explain-unknown-fee-says-free", EXP, "price/fee", "unknown entry fee described as free",
  'text = tr("fee_unknown", language)', 'text = tr("fee_free", language)')
M("explain-usually-none-says-free", EXP, "price/fee", "'usually none' described as free",
  'text = tr("fee_usually_none", language)', 'text = tr("fee_free", language)')
M("explain-fee-amount-wrong", EXP, "price/fee", "paid fee text hides the amount",
  'text = tr("fee_paid", language, amount=_format_number(fee.amount_jd))', 'text = tr("fee_paid", language, amount="0")')
M("explain-interest-limit", EXP, "explanation", "more than three interest reasons shown",
  'for item in matched[:3]:', 'for item in matched[:10]:')
M("explain-via-label-swapped", EXP, "matching", "category/tag label lookup swapped",
  'if item["via_type"] == "category"\n                else taxonomy.tag_label(item["via_value"], language)',
  'if item["via_type"] != "category"\n                else taxonomy.tag_label(item["via_value"], language)')
M("explain-rating-requires-both", EXP, "explanation", "rating reason needs only one of rating/review count",
  'if place.rating is not None and place.review_count is not None:', 'if place.rating is not None or place.review_count is not None:')
M("explain-rating-gap-flag", EXP, "explanation", "rating data gap flag removed",
  'if place.rating is None:\n        data_gaps.append("rating")', 'if False:\n        data_gaps.append("rating")')
M("explain-fee-gap-flag", EXP, "price/fee", "entry-fee data gap flag inverted",
  'if place.entry_fee.status == FEE_UNKNOWN:\n        data_gaps.append("entry_fee")',
  'if place.entry_fee.status != FEE_UNKNOWN:\n        data_gaps.append("entry_fee")')
M("explain-hours-gap-flag", EXP, "opening hours", "hours data gap flag inverted",
  'if not place.hours.any_known:', 'if place.hours.any_known:')
M("explain-radius-text", EXP, "distance/radius", "radius wording used only when no radius is set",
  'if radius_km:\n            text = tr("distance_in_radius"', 'if not radius_km:\n            text = tr("distance_in_radius"')
M("explain-open-status", EXP, "opening hours", "open reason shown for unknown status",
  'if open_status is True:', 'if open_status is False:')
M("explain-open-unknown-removed", EXP, "opening hours", "unknown-hours reason removed",
  'elif open_status is None:', 'elif False:')
M("explain-separator-swapped", EXP, "explanation", "Arabic/English separators swapped",
  'separator = "؛ " if language == "ar" else "; "', 'separator = "; " if language == "ar" else "؛ "')
M("explain-distance-key", EXP, "distance/radius", "public distance rounded to 0 decimals",
  'round(details["distance_km"], 3)', 'round(details["distance_km"], 0)')
M("explain-score-rounding", EXP, "scoring", "public score rounded to integers",
  '"score": round(score, 4),', '"score": round(score, 0),')
M("explain-cold-start-reason", EXP, "explanation", "cold-start reason removed",
  'elif details.get("cold_start"):', 'elif False:')
M("explain-feedback-reasons", EXP, "explanation", "feedback boost reason removed",
  'if details.get("feedback_boost"):', 'if False:')
M("explain-matched-interest-order", EXP, "ranking", "matched interests reversed in the output",
  'for m in details.get("matched", [])\n        ],', 'for m in reversed(details.get("matched", []))\n        ],')

M("geo-earth-radius", GEO, "distance/radius", "earth radius wrong by 1000x",
  'EARTH_RADIUS_KM = 6371.0088', 'EARTH_RADIUS_KM = 6371008.8')
M("geo-diameter", GEO, "distance/radius", "distance halved (no factor 2)",
  'return 2 * EARTH_RADIUS_KM * math.asin', 'return EARTH_RADIUS_KM * math.asin')
M("geo-cos-product", GEO, "distance/radius", "latitude cosines added instead of multiplied",
  'math.cos(phi1) * math.cos(phi2)', 'math.cos(phi1) + math.cos(phi2)')
M("geo-latitude-delta", GEO, "distance/radius", "latitude difference ignored",
  'd_phi = phi2 - phi1', 'd_phi = 0.0')
M("geo-longitude-delta", GEO, "distance/radius", "longitude difference ignored",
  'd_lambda = math.radians(lon2 - lon1)', 'd_lambda = 0.0')
M("geo-degrees-not-radians", GEO, "distance/radius", "latitudes used as degrees",
  'phi1, phi2 = math.radians(lat1), math.radians(lat2)', 'phi1, phi2 = lat1, lat2')
M("i18n-language-fallback", I18, "explanation", "templates always render in English",
  'template = entry.get(language) or entry.get("en") or code', 'template = entry.get("en") or code')
M("i18n-unknown-code", I18, "explanation", "unknown message codes raise instead of returning the code",
  'if entry is None:\n        return code', 'if entry is None:\n        raise KeyError(code)')
M("cli-exit-code-inverted", MAIN, "comparison", "CLI exit code for no results inverted",
  'return 0 if result["status"] == "ok" else 1', 'return 1 if result["status"] == "ok" else 0')
M("cli-lat-lon-check", MAIN, "validation", "CLI accepts only-one coordinate",
  'if args.lat is None or args.lon is None:', 'if args.lat is None and args.lon is None:')
M("cli-strict-free-flag", MAIN, "price/fee", "--strict-free-entry no longer sets strict_free_entry",
  'if args.strict_free_entry:\n            constraints["strict_free_entry"] = True', 'if False:\n            constraints["strict_free_entry"] = True')
M("cli-radius-ignored", MAIN, "distance/radius", "--radius not passed to the engine",
  'location=location, radius_km=args.radius,', 'location=location, radius_km=None,')
M("cli-json-flag", MAIN, "explanation", "--json output disabled",
  'if args.json:\n            print(json.dumps(result', 'if False:\n            print(json.dumps(result')
M("cli-include-unknown", MAIN, "price/fee", "--include-unknown flag ignored",
  'if args.include_unknown:\n            constraints["include_unknown"] = True', 'if False:\n            constraints["include_unknown"] = True')

M("config-cafes-weight", CFG, "matching", "cafes category weight lowered below the eligibility threshold",
  '"label": {"ar": "الكافيهات", "en": "Cafes"},\n      "categories": {"كافيهات": 1.0},',
  '"label": {"ar": "الكافيهات", "en": "Cafes"},\n      "categories": {"كافيهات": 0.4},')
M("config-restaurants-tag-leak", CFG, "matching", "food&drink tag makes cafes match restaurants",
  '"tags": {"أكل وشرب": 0.3},', '"tags": {"أكل وشرب": 0.8},')
M("config-history-archaeology", CFG, "matching", "archaeological sites weakly match history",
  '"categories": {"اماكن أثرية": 1.0, "متاحف": 0.9},\n      "tags": {"تاريخي": 0.6},',
  '"categories": {"اماكن أثرية": 0.3, "متاحف": 0.9},\n      "tags": {"تاريخي": 0.6},')
M("config-history-tag-strong", CFG, "matching", "historical tag becomes a strong history match",
  '"tags": {"تاريخي": 0.6},', '"tags": {"تاريخي": 1.0},')
M("config-shopping-malls", CFG, "matching", "malls no longer match shopping",
  '"categories": {"مولات": 1.0, "اسواق شعبية": 0.9},', '"categories": {"اسواق شعبية": 0.9},')
M("config-family-tag", CFG, "matching", "family tag weakened below the threshold",
  '"tags": {"عائلي": 0.8, "أطفال": 0.7, "أطفال وشباب": 0.4},', '"tags": {"عائلي": 0.3, "أطفال": 0.7, "أطفال وشباب": 0.4},')
M("config-family-youth-tag", CFG, "matching", "kids&youth tag counts as family",
  '"tags": {"عائلي": 0.8, "أطفال": 0.7, "أطفال وشباب": 0.4},', '"tags": {"عائلي": 0.8, "أطفال": 0.7, "أطفال وشباب": 0.8},')
M("config-outdoor-tag", CFG, "matching", "outdoor seating tag removed from outdoor",
  '"tags": {"جلسات خارجية": 0.9},', '"tags": {},')
M("config-parks-category", CFG, "matching", "parks interest no longer matches parks",
  '"categories": {"حدائق": 1.0},\n      "tags": {},\n      "keywords": {\n        "ar": ["حديقه"',
  '"categories": {"حدائق": 0.2},\n      "tags": {},\n      "keywords": {\n        "ar": ["حديقه"')
M("config-nature-farms", CFG, "matching", "farms no longer count as nature",
  '"categories": {"حدائق": 0.9, "مزارع": 0.9},\n      "tags": {"طبيعة": 0.9},',
  '"categories": {"حدائق": 0.9},\n      "tags": {"طبيعة": 0.9},')
M("config-entertainment-tag", CFG, "matching", "entertainment tag strengthened to 1.0",
  '"tags": {"ترفيه": 0.7},', '"tags": {"ترفيه": 1.0},')
M("config-keyword-removed", CFG, "matching", "Arabic coffee keyword removed",
  '"ar": ["كافيه", "كافيهات", "قهوه", "مقهى", "مقاهي", "كوفي"],', '"ar": ["كافيه", "كافيهات", "مقهى", "مقاهي", "كوفي"],')
M("config-evening-tag", CFG, "matching", "evening interest loses its tag",
  '"tags": {"سهرة": 0.8},', '"tags": {"سهرة": 0.3},')

