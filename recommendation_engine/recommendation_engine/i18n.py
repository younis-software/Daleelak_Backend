LANGUAGES = ("ar", "en")

MESSAGES = {
    "interest_match_category": {
        "ar": "يتوافق مع اهتمامك بـ«{interest}» (التصنيف: {via})",
        "en": "Matches your interest in {interest} (category: {via})",
    },
    "interest_match_tag": {
        "ar": "يتوافق مع اهتمامك بـ«{interest}» (الوسم: {via})",
        "en": "Matches your interest in {interest} (tag: {via})",
    },
    "rating": {
        "ar": "تقييم {rating} من 5 بناءً على {reviews} تقييم",
        "en": "Rated {rating}/5 from {reviews} reviews",
    },
    "rating_no_reviews": {
        "ar": "تقييم {rating} من 5 (عدد التقييمات غير متوفر)",
        "en": "Rated {rating}/5 (review count not available)",
    },
    "rating_missing": {
        "ar": "التقييم غير متوفر في البيانات",
        "en": "Rating is not available in the data",
    },
    "fee_free": {
        "ar": "الدخول مجاني (حسب البيانات)",
        "en": "Free entry (per the dataset)",
    },
    "fee_usually_none": {
        "ar": "لا توجد رسوم دخول عادةً (حسب البيانات)",
        "en": "No entry fee usually (per the dataset)",
    },
    "fee_paid": {
        "ar": "رسوم الدخول {amount} دينار",
        "en": "Entry fee {amount} JD",
    },
    "fee_unknown": {
        "ar": "رسوم الدخول غير معروفة",
        "en": "Entry fee is unknown",
    },
    "distance": {
        "ar": "يبعد {distance} كم عن موقعك",
        "en": "{distance} km from your location",
    },
    "distance_in_radius": {
        "ar": "يبعد {distance} كم (ضمن نطاق {radius} كم)",
        "en": "{distance} km away (within your {radius} km radius)",
    },
    "open_yes": {
        "ar": "مفتوح في الوقت المطلوب",
        "en": "Open at the requested time",
    },
    "open_unknown": {
        "ar": "ساعات العمل غير معروفة في الوقت المطلوب",
        "en": "Opening hours are unknown for the requested time",
    },
    "feedback_boost": {
        "ar": "ارتفع ترتيبه بسبب إعجابك بأماكن مشابهة",
        "en": "Ranked higher because you liked similar places",
    },
    "feedback_penalty": {
        "ar": "انخفض ترتيبه بسبب عدم إعجابك بأماكن مشابهة",
        "en": "Ranked lower because you disliked similar places",
    },
    "cold_start_reason": {
        "ar": "ترشيح عام حسب التقييم والشعبية (لا توجد اهتمامات محددة)",
        "en": "General pick by rating and popularity (no interests specified)",
    },
    "cold_start": {
        "ar": "لم تُحدَّد اهتمامات؛ الترتيب حسب التقييم والشعبية مع تنويع بين التصنيفات.",
        "en": "No interests were specified; ranking by rating and popularity, spread across categories.",
    },
    "no_places_in_radius": {
        "ar": "لا توجد أماكن في البيانات ضمن {radius} كم من الموقع المحدد.",
        "en": "There are no places in the dataset within {radius} km of the given location.",
    },
    "no_match_in_radius": {
        "ar": "توجد أماكن ضمن {radius} كم لكن لا يوجد منها ما يناسب اهتماماتك وقيودك.",
        "en": "There are places within {radius} km, but none match your interests and constraints.",
    },
    "nearest_outside_radius": {
        "ar": "أقرب مكان مناسب خارج النطاق يبعد {distance} كم (لم يُضَف إلى النتائج).",
        "en": "The nearest matching place outside the radius is {distance} km away (not included in the results).",
    },
    "no_match": {
        "ar": "لا توجد أماكن تناسب اهتماماتك وقيودك.",
        "en": "No places match your interests and constraints.",
    },
    "fewer_than_requested": {
        "ar": "عُثر على {found} فقط من أصل {requested} مطلوبة تناسب شروطك.",
        "en": "Only {found} of the {requested} requested places match your criteria.",
    },
    "unknown_excluded": {
        "ar": "استُبعد {count} مكان لأن بيانات «{field}» غير معروفة ولا يمكن التحقق من مطابقتها لقيودك.",
        "en": "{count} place(s) were excluded because their '{field}' data is unknown, so they cannot be verified against your constraints.",
    },
    "avoid_wins": {
        "ar": "«{interest}» موجود في الاهتمامات وفي قائمة التجنّب؛ تم اعتماد التجنّب.",
        "en": "'{interest}' is both an interest and an avoided interest; the avoid rule was applied.",
    },
    "feedback_vs_interest": {
        "ar": "إشاراتك متعارضة بخصوص «{interest}»: ذكرتَه كاهتمام لكنك لم تُعجَب بأماكن مشابهة؛ خُفِّض وزنه دون إلغائه.",
        "en": "Mixed signals about '{interest}': you listed it, but disliked similar places; its weight was lowered, not removed.",
    },
    "interest_unsatisfied": {
        "ar": "لا توجد أماكن لاهتمام «{interest}» ضمن قيودك الحالية.",
        "en": "No places for '{interest}' satisfy your current constraints.",
    },
    "free_overrides_max_fee": {
        "ar": "تم تحديد «رسوم دخول مجانية فقط» مع حد أقصى للرسوم؛ طُبِّق شرط المجانية.",
        "en": "'Free entry only' was combined with a maximum fee; the free-entry rule was applied.",
    },
    "unknown_interest": {
        "ar": "اهتمام غير معروف تم تجاهله: {value}",
        "en": "Unknown interest ignored: {value}",
    },
    "unknown_category": {
        "ar": "تصنيف غير معروف تم تجاهله: {value}",
        "en": "Unknown category ignored: {value}",
    },
    "weight_clipped": {
        "ar": "وزن الاهتمام «{value}» خارج المجال 0–1 وتم تقييده.",
        "en": "Weight for '{value}' was outside 0-1 and was clipped.",
    },
    "feedback_unknown_place": {
        "ar": "تقييم لمكان غير موجود في البيانات تم تجاهله: {value}",
        "en": "Feedback for a place not in the dataset was ignored: {value}",
    },
}


def tr(code: str, language: str, **kwargs) -> str:
    entry = MESSAGES.get(code)
    if entry is None:
        return code
    template = entry.get(language) or entry.get("en") or code
    return template.format(**kwargs)
