MESSAGES = {
    "invalid_request_type": ("The request must be a JSON object.", "يجب أن يكون الطلب كائن JSON."),
    "unknown_request_key": (
        "Unknown request field '{key}'. Allowed fields: {allowed}.",
        "حقل غير معروف في الطلب: '{key}'. الحقول المسموحة: {allowed}.",
    ),
    "invalid_value": (
        "Invalid value for '{field}': {detail}",
        "قيمة غير صالحة للحقل '{field}': {detail}",
    ),
    "selection_missing": (
        "Provide either 'place_ids' or 'filters' together with 'limit'.",
        "يجب تحديد 'place_ids' أو 'filters' مع 'limit'.",
    ),
    "selection_conflict": (
        "'place_ids' cannot be combined with 'filters' or 'limit'.",
        "لا يمكن الجمع بين 'place_ids' و'filters' أو 'limit'.",
    ),
    "limit_required": ("'limit' is required when 'filters' is used.", "الحقل 'limit' مطلوب عند استخدام 'filters'."),
    "too_many_places": (
        "{count} places requested; the maximum per trip is {maximum}.",
        "عدد الأماكن المطلوبة {count} والحد الأقصى للرحلة {maximum}.",
    ),
    "unknown_place_id": (
        "Place ID '{place_id}' was not found in the dataset.",
        "معرّف المكان '{place_id}' غير موجود في مجموعة البيانات.",
    ),
    "no_places_matched": ("No places matched the given filters.", "لا توجد أماكن تطابق عوامل التصفية المحددة."),
    "start_place_unknown": (
        "Start place ID '{place_id}' was not found in the dataset.",
        "معرّف مكان البداية '{place_id}' غير موجود في مجموعة البيانات.",
    ),
    "start_place_also_stop": (
        "The start place '{place_id}' is also listed as a stop. Remove it from the stops or from 'start'.",
        "مكان البداية '{place_id}' موجود أيضًا ضمن المحطات. احذفه من المحطات أو من 'start'.",
    ),
    "capacity_exceeded": (
        "{count} places cannot fit in {days} day(s) with at most {max_per_day} stops per day.",
        "لا يمكن توزيع {count} أماكن على {days} يوم/أيام بحد أقصى {max_per_day} محطات في اليوم.",
    ),
    "schedule_incomplete": (
        "'schedule' needs both 'start_time' and 'visit_minutes' to compute clock times; missing: {missing}.",
        "يحتاج 'schedule' إلى 'start_time' و'visit_minutes' معًا لحساب الأوقات؛ الناقص: {missing}.",
    ),
    "dataset_error": ("Dataset could not be loaded: {detail}", "تعذّر تحميل مجموعة البيانات: {detail}"),
    "config_error": ("Invalid configuration: {detail}", "إعدادات غير صالحة: {detail}"),
    "duplicate_place_ids_removed": (
        "Duplicate place IDs were removed: {place_ids}.",
        "تمت إزالة معرّفات أماكن مكررة: {place_ids}.",
    ),
    "fewer_places_than_limit": (
        "Only {matched} places matched the filters (limit was {limit}).",
        "تطابق {matched} أماكن فقط مع عوامل التصفية (الحد المطلوب {limit}).",
    ),
    "days_reduced": (
        "{requested} days were requested but there are only {places} places; using {used} day(s).",
        "تم طلب {requested} أيام لكن عدد الأماكن {places} فقط؛ سيتم استخدام {used} يوم/أيام.",
    ),
    "straight_line_legs_present": (
        "{count} of {total} legs use straight-line distance (no cached road distance). These are NOT road distances.",
        "{count} من أصل {total} مقاطع تستخدم المسافة الخطية (لا توجد مسافة طريق محفوظة). هذه ليست مسافات طرق.",
    ),
    "long_leg": (
        "Leg to '{place_id}' is {km} km in a straight line (above {threshold_km} km); real travel will be longer.",
        "المقطع المؤدي إلى «{place_label}» يبلغ {km} كم بخط مستقيم (أكثر من {threshold_km} كم)؛ المسافة الفعلية أطول.",
    ),
    "hours_unknown": (
        "Opening hours for '{place_id}' on {weekday} are unknown or could not be parsed.",
        "ساعات عمل «{place_label}» يوم {weekday_ar} غير معروفة أو تعذّر تحليلها.",
    ),
    "closed_on_day": (
        "'{place_id}' is listed as closed on {weekday}.",
        "«{place_label}» مسجّل كمغلق يوم {weekday_ar}.",
    ),
    "visit_outside_hours": (
        "The planned visit to '{place_id}' on {weekday} is outside its listed opening hours.",
        "الزيارة المخطط لها إلى «{place_label}» يوم {weekday_ar} خارج ساعات العمل المسجّلة.",
    ),
    "schedule_partially_unknown": (
        "Clock times could not be computed for {count} stop(s) because travel time or visit duration is unknown.",
        "تعذّر حساب الأوقات لـ {count} محطة بسبب عدم معرفة زمن التنقل أو مدة الزيارة.",
    ),
    "schedule_entry_unused": (
        "Schedule entry '{entry}' does not match any stop in this trip and was ignored.",
        "إدخال الجدول '{entry}' لا يطابق أي محطة في هذه الرحلة وتم تجاهله.",
    ),
    "road_cache_unavailable": (
        "The road-distance cache could not be used ({reason}); all legs use straight-line distance.",
        "تعذّر استخدام ذاكرة مسافات الطرق ({reason})؛ جميع المقاطع تستخدم المسافة الخطية.",
    ),
    "road_cache_invalid_entries": (
        "{count} cache entries were ignored because they failed validation.",
        "تم تجاهل {count} إدخالات من الذاكرة لفشلها في التحقق.",
    ),
    "ordering_metric_straight_line": (
        "Stops are ordered by straight-line distance (a consistent metric). Road distances exist only for a few cached pairs, so mixing them would bias the order.",
        "يتم ترتيب المحطات بالمسافة الخطية (مقياس موحّد). مسافات الطرق متوفرة لأزواج قليلة فقط، ودمجها سيحرّف الترتيب.",
    ),
    "ordering_metric_road": (
        "Stops are ordered by actual road distance (km on the road network) because every pair in this plan is in the road cache.",
        "تم ترتيب المحطات حسب المسافة الفعلية على الطريق (كم على شبكة الطرق) لأن كل الأزواج في هذه الخطة موجودة في ذاكرة مسافات الطرق.",
    ),
    "cache_semantics": (
        "Cached road distances come from a pre-existing cache that records no provider, date or traffic conditions; durations are not live-traffic values.",
        "مسافات الطرق المحفوظة مصدرها ذاكرة سابقة لا تسجّل المزوّد أو التاريخ أو حالة الازدحام؛ والأزمنة ليست بيانات مرور حيّة.",
    ),
    "no_travel_time_estimates": (
        "Travel time is reported only when a cached road duration or a user-supplied value exists. No speed-based estimates are made.",
        "يُعرض زمن التنقل فقط عند وجود زمن طريق محفوظ أو قيمة من المستخدم. لا تُجرى أي تقديرات مبنية على سرعة افتراضية.",
    ),
    "dataset_hours_unverified": (
        "Opening hours and prices come from the dataset as-is; they carry no timestamp and may be outdated. Dataset prices are estimates.",
        "ساعات العمل والأسعار مأخوذة كما هي من مجموعة البيانات؛ لا تحمل تاريخًا وقد تكون قديمة. الأسعار تقديرية.",
    ),
}


def _jsonable(value):
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in (sorted(value) if isinstance(value, set) else value)]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


WEEKDAYS_AR = {
    "sunday": "الأحد", "monday": "الاثنين", "tuesday": "الثلاثاء", "wednesday": "الأربعاء",
    "thursday": "الخميس", "friday": "الجمعة", "saturday": "السبت",
}


def make(code, **params):
    en, ar = MESSAGES[code]
    shown = {k: (", ".join(map(str, v)) if isinstance(v, (list, tuple, set)) else v) for k, v in params.items()}
    shown_ar = dict(shown)
    shown_ar["place_label"] = params.get("place_name") or params.get("place_id")
    shown_ar["weekday_ar"] = WEEKDAYS_AR.get(str(params.get("weekday", "")).lower(), params.get("weekday"))
    return {
        "code": code,
        "message": en.format(**shown),
        "message_ar": ar.format(**shown_ar),
        "params": _jsonable(params),
    }
