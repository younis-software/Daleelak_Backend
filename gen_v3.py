import chatbot as chatbot

cat_cases = [
    ("عندي فضول، عرضيلي كل المطعمين المسجلين عندكم", "مطاعم"),
    ("بدي قائمة بكل أماكن الأكل الموجودة", "مطاعم"),
    ("Show me all the restaurants you have", "مطاعم"),
    ("وريني جميع الكوفيات يلي عندكم", "كافيهات"),
    ("Show me all the coffee shops you have", "كافيهات"),
    ("بدي أشوف كل المتنزهات الموجودة بالنظام", "حدائق"),
    ("عندكم كل المتنزهات؟ وريني ياها", "حدائق"),
    ("عندكم كل مراكز التسوق؟ وريني ياها الموجودة", "مولات"),
    ("List all the shopping centers you have", "مولات"),
    ("شو كل المتاحف يلي مسجلة بالنظام؟", "متاحف"),
    ("Show me all the museums you have registered", "متاحف"),
    ("عندكم كل الجوامع؟ وريني ياها", "مساجد و اماكن دينية"),
    ("بدي أشوف كل الكنائس الموجودة عندكم", "مساجد و اماكن دينية"),
    ("وريني جميع الأماكن الدينية المتوفرة", "مساجد و اماكن دينية"),
    ("شو عندكم بازارات؟ ابغى اشوفها كلها", "اسواق شعبية"),
    ("Show me all the souqs you have", "اسواق شعبية"),
    ("بدي كل الألعاب المائية الموجودة عندكم", "الأماكن المائية"),
    ("عندكم كل الأماكن التاريخية؟ وريني ياها", "اماكن أثرية"),
    ("Show me all the archaeological sites you have", "اماكن أثرية"),
    ("وريني جميع ملاعب الكورة المسجلة", "اماكن كرة قدم (رياضة)"),
    ("عندكم كل الأماكن الرياضية؟ وريني ياها", "اماكن كرة قدم (رياضة)"),
    ("شو كل المزارع الموجودة بالقائمة عندكم بالضبط؟", "مزارع"),
    ("List all the farms you have", "مزارع"),
    ("Show me all the pools you have", "مسابح"),
    ("عندكم كل الملاهي؟ وريني ياها بالكامل", "ملاهي"),
    ("وريني جميع أماكن الأراجيح الموجودة", "ملاهي"),
    ("بدي قائمة بكل الشوارع السياحية المسجلة", "شوارع ومناطق سياحية"),
    ("عندكم كل المناطق السياحية؟ وريني ياها", "شوارع ومناطق سياحية"),
]

price_cases = [
    ("وريني كل الكافيهات الرخيصة عندكم", "مطاعم" if False else "كافيهات", 1),
    ("بدي أماكن أكل اقتصادية، شو عندكم؟", "مطاعم", 1),
    ("عندكم كل المساجد الرخيصة؟", "مساجد و اماكن دينية", 1),
    ("بدي مطاعم بسعر معقول، وريني ياها", "مطاعم", 2),
    ("عندكم مولات بسعر متوسط؟ وريني ياها", "مولات", 2),
    ("شو كل الملاعب متوسطة السعر؟", "اماكن كرة قدم (رياضة)", 2),
    ("بدي مسابح فخمة، شو عندكم؟", "مسابح", 3),
    ("عندكم كل المزارع الغالية؟ وريني ياها", "مزارع", 3),
    ("وريني كل الملاهي الراقية عندكم", "ملاهي", 3),
]

nearby_cases = [
    ("وين أقرب مول للشميساني؟", "الشميساني", "مولات"),
    ("بدي كافيه قريب من عبدون", "عبدون", "كافيهات"),
    ("أقرب حديقة للدوار الأول", "الدوار الاول", "حدائق"),
    ("في مطعم قريب من الدوار السابع؟", "الدوار السابع", "مطاعم"),
    ("وين أقرب مسجد لجبل الحسين؟", "جبل الحسين", "مساجد و اماكن دينية"),
    ("بدي سوق شعبي قريب من الرابية", "الرابية", "اسواق شعبية"),
    ("أقرب متحف لتلاع العلي", "تلاع العلي", "متاحف"),
    ("في ملعب كرة قدم قريب من صويلح؟", "صويلح", "اماكن كرة قدم (رياضة)"),
    ("وين أقرب حديقة لوسط البلد؟", "وسط البلد", "حدائق"),
    ("بدي كافيه قريب من الصويفية", "الصويفية", "كافيهات"),
    ("أقرب سوق شعبي لماركا", "ماركا", "اسواق شعبية"),
    ("في مول قريب من طبربور؟", "طبربور", "مولات"),
    ("وين أقرب مطعم لأبو نصير؟", "أبو نصير", "مطاعم"),
    ("أقرب مزرعة لدابوق", "دابوق", "مزارع"),
    ("بدي مسبح قريب من ناعور", "ناعور", "مسابح"),
    ("أقرب حديقة لمرج الحمام", "مرج الحمام", "حدائق"),
    ("Nearest mall to Khalda", "خلدا", "مولات"),
    ("Nearest museum to Downtown", "وسط البلد", "متاحف"),
    ("Cafe near Sweifieh please", "الصويفية", "كافيهات"),
]

info_cases = [
    ("كم تقييم متحف السيارات الملكي؟", "متحف السيارات الملكي"),
    ("رقم هاتف مطعم ليفانت شو؟", "مطعم ليفانت"),
    ("عنوان سيتي مول وين بالضبط؟", "سيتي مول"),
    ("احكيلي عن مسجد الملك عبد الله", "مسجد الملك عبد الله"),
    ("هل سوق جارا مفتوح يوم السبت؟", "سوق جارا"),
    ("تفاصيل تاج مول شو ممكن تعرفيني عليها؟", "تاج مول"),
    ("Jordan Museum rating please?", "متحف الأردن"),
    ("مزرعة سكاي فارم مفتوحة يوم الجمعة؟", "مزرعة سكاي فارم"),
    ("تفاصيل عن رومي كافيه لو سمحتِ", "رومي كافيه"),
    ("كم تقييم العبدلي مول؟", "العبدلي مول"),
    ("Address of Royal Automobile Museum please", "متحف السيارات الملكي"),
    ("مسبح المدينة المغطى مفتوح يوم الاثنين؟", "مسبح المدينة المغطى"),
]

rec_cases = [
    ("رشحلي أماكن متل متحف السيارات الملكي", "متحف السيارات الملكي"),
    ("جربت مطعم ليفانت وعجبني كتير، في متله؟", "مطعم ليفانت"),
    ("لو حبيت تاج مول وين بعد ممكن أروح؟", "تاج مول"),
    ("عجبتني حدائق الحسين، شو تقترح كمان؟", "حدائق الحسين"),
    ("أماكن بتشبه سوق الوحدات الشعبي", "سوق الوحدات الشعبي"),
    ("Any places similar to Luna park?", "لونا بارك"),
    ("قترحلي كافيهات متل ذا أوك كافيه", "ذا أوك كافيه"),
    ("عجبني نادي عمان لكرة القدم، في متله؟", "نادي عمان لكرة القدم"),
]

combined_cases = [
    ("بدي مطعم مفتوح يوم الجمعة", None),
    ("كافيه رخيص مفتوح يوم السبت", None),
    ("بدي مكان قريب من الشميساني مفتوح يوم الاحد", None),
    ("بدي مول فخم قريب من خلدا", None),
    ("مطعم رخيص قريب من عبدون", None),
    ("كافيه متوسط السعر قريب من تلاع العلي", None),
    ("مسجد مفتوح يوم الجمعة قريب من الرابية", None),
    ("مسبح غالي قريب من الجبيهة مفتوح يوم السبت", None),
    ("مطعم متوسط السعر مفتوح يوم الخميس", None),
    ("بدي حديقة مفتوحة يوم الاثنين قريبة من وسط البلد", None),
]

compound_cases = [
    "احكيلي عن متحف السيارات الملكي وبعدين احكيلي عن كافيهات قريبة منه",
    "شو رأيك بسوق جارا وبعدين قول لي مطاعم قريبة منه",
    "عجبني رومي كافيه وبعدين قول لي حدائق قريبة منه",
    "بدي أشوف كل المتاحف وكمان قول لي تقييم متحف الأردن",
    "أقرب مطعم لعبدون وبعدين احكيلي عن كافيهات قريبة منه",
    "عجبتني حدائق الملك عبدالله الثاني وكمان احكيلي عن مطاعم قريبة منها",
    "تاج مول تقييمه كم and then tell me about cafes near it",
    "عجبني سيتي مول وبعدين قول لي مطاعم قريبة منه",
    "احكيلي عن متحف الأردن ثم قول لي كافيهات قريبة منه",
    "عجبني تاج مول وبعدها قول لي مطاعم قريبة منه",
    "tell me about Taj Mall and after that show me cafes near it",
]

tricky_cases = [
    ("عندكم    كل    المتاحف   ", "filter_by_category", "متاحف"),
    ("عَنْدَكُمْ كُلّ الْمَطَاعِمِ", "filter_by_category", "مطاعم"),
    ("مطعمممممم", None, None),
]

regression_cases = [
    ("في ملعب كرة قدم قريب من الجامعة الأردنية؟", "nearby_search", {"neighborhood": "الجامعة الاردنية", "category": "اماكن كرة قدم (رياضة)"}),
    ("What's the rating of Jordan Museum?", "place_info", {"place_name": "متحف الأردن"}),
    ("الموقع الإلكتروني لتاج مول", "place_info", {"place_name": "تاج مول"}),
    ("متحف الأردن قريب من جبل عمان؟", "distance_check", {"place_name": "متحف الأردن", "neighborhood": "جبل عمان"}),
    ("ليش سوق جارا مشهور هيك؟", "place_info", {"place_name": "سوق جارا", "fields": ["rating"]}),
]

print("=" * 70)
print("FILTER_BY_CATEGORY")
fails = 0
for q, exp_cat in cat_cases:
    tool, args = chatbot.rule_based_classify(q)
    ok = (tool == "filter_by_category" and args and args.get("category") == exp_cat)
    if not ok:
        fails += 1
        print(f"  [FAIL] {q!r} -> got {tool}, {args} (expected category={exp_cat})")
print(f"  {len(cat_cases)-fails}/{len(cat_cases)} passed")

print("\nFILTER_BY_PRICE")
fails = 0
for q, exp_cat, exp_price in price_cases:
    tool, args = chatbot.rule_based_classify(q)
    ok = (tool == "filter_by_price" and args.get("category") == exp_cat and args.get("price_level") == exp_price)
    if not ok:
        fails += 1
        print(f"  [FAIL] {q!r} -> got {tool}, {args} (expected cat={exp_cat}, price={exp_price})")
print(f"  {len(price_cases)-fails}/{len(price_cases)} passed")

print("\nNEARBY_SEARCH")
fails = 0
for q, exp_hood, exp_cat in nearby_cases:
    tool, args = chatbot.rule_based_classify(q)
    ok = (tool == "nearby_search" and args.get("neighborhood") == exp_hood and args.get("category") == exp_cat)
    if not ok:
        fails += 1
        print(f"  [FAIL] {q!r} -> got {tool}, {args} (expected hood={exp_hood}, cat={exp_cat})")
print(f"  {len(nearby_cases)-fails}/{len(nearby_cases)} passed")

print("\nPLACE_INFO")
fails = 0
for q, exp_place in info_cases:
    tool, args = chatbot.rule_based_classify(q)
    ok = (tool == "place_info" and args.get("place_name") == exp_place)
    if not ok:
        fails += 1
        print(f"  [FAIL] {q!r} -> got {tool}, {args} (expected place={exp_place})")
print(f"  {len(info_cases)-fails}/{len(info_cases)} passed")

print("\nGET_RECOMMENDATIONS")
fails = 0
for q, exp_place in rec_cases:
    tool, args = chatbot.rule_based_classify(q)
    ok = (tool == "get_recommendations" and args.get("place_name") == exp_place)
    if not ok:
        fails += 1
        print(f"  [FAIL] {q!r} -> got {tool}, {args} (expected place={exp_place})")
print(f"  {len(rec_cases)-fails}/{len(rec_cases)} passed")

print("\nCOMBINED_SEARCH")
fails = 0
for q, _ in combined_cases:
    tool, args = chatbot.rule_based_classify(q)
    ok = (tool == "combined_search")
    if not ok:
        fails += 1
        print(f"  [FAIL] {q!r} -> got {tool}, {args}")
print(f"  {len(combined_cases)-fails}/{len(combined_cases)} passed")

print("\nCOMPOUND_QUERY (via full ask_chatbot, offline)")
fails = 0
for i, q in enumerate(compound_cases):
    reply, dbg = chatbot.ask_chatbot(q, session_id=f"v3-comp-{i}")
    ok = (dbg.get("tool_used") == "compound_query")
    if not ok:
        fails += 1
        print(f"  [FAIL] {q!r} -> got {dbg.get('tool_used')}")
print(f"  {len(compound_cases)-fails}/{len(compound_cases)} passed")

print("\nTRICKY / ROBUSTNESS")
for q, exp_tool, exp_cat in tricky_cases:
    tool, args = chatbot.rule_based_classify(q)
    print(f"  {q!r} -> tool={tool}, args={args}")

print("\nREGRESSION")
for q, exp_tool, exp_args in regression_cases:
    tool, args = chatbot.rule_based_classify(q)
    match = (tool == exp_tool) and all(args.get(k) == v for k, v in exp_args.items())
    print(f"  {'[PASS]' if match else '[FAIL]'} {q!r} -> {tool}, {args}")

print("\nSMART SEARCH")
search_cases = [
    ("بديش مطعم، بدي مكان فيه طبيعة بس", lambda r: r["note"] is None and not any("مطعم" in n for n in r["names"])),
    ("بدور على مطعم إيطالي كويس", lambda r: r["names"] == ["أوليفا بيتزا وباستا - الشميساني"]),
    ("Where can I get authentic Jordanian mansaf?", lambda r: r["note"] is not None),
    ("Where can I try local Jordanian sweets?", lambda r: r["note"] is not None),
    ("بدي مكان مناسب لجلسة عمل مع فريقي", lambda r: len(r["names"]) > 0),
]
for q, check in search_cases:
    r = chatbot._smart_search(q)
    print(f"  {'[PASS]' if check(r) else '[FAIL]'} {q!r} -> {r['names'][:3]}")

print("\nLISTS AND LOGGING")
import types, json, threading
def _create(**kw):
    m = types.SimpleNamespace(content=json.dumps({"action": "search"}))
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=m)])
chatbot.client = types.SimpleNamespace(chat=types.SimpleNamespace(completions=types.SimpleNamespace(create=_create)))
reply, dbg = chatbot.ask_chatbot("عندكم كل المطاعم المسجلة؟ وريني ياها", session_id="lists-1")
count = reply.count("•")
print(f"  {'[PASS]' if count == 20 and '(العدد: 20)' in reply else '[FAIL]'} full category list shows all places ({count})")
reply, dbg = chatbot.ask_chatbot("عنوان قلعة عمان وين بالضبط؟", session_id="addr-1")
print(f"  {'[PASS]' if 'العنوان:' in reply and 'خرائط جوجل:' in reply else '[FAIL]'} address question includes the map link")
errors = []
def _worker(i):
    try:
        chatbot._log_interaction(f"t{i}", "q", "tool", 0.1)
    except Exception as e:
        errors.append(e)
threads = [threading.Thread(target=_worker, args=(i,)) for i in range(20)]
[t.start() for t in threads]
[t.join() for t in threads]
print(f"  {'[PASS]' if not errors else '[FAIL]'} concurrent analytics logging")
chatbot.ask_chatbot("كم تقييم حدائق الحسين", session_id="persist-1")
chatbot._save_sessions(force=True)
print(f"  {'[PASS]' if chatbot._load_sessions().get('persist-1') else '[FAIL]'} session state persisted to disk")

print("\nFOLLOW-UPS")
follow_up_cases = [
    ("اعطيني موقع الاستقلال مول", "place_info", None),
    ("وين مكانه؟", "place_info", "خرائط جوجل:"),
    ("كافيهات قريبة منه", "nearby_to_place", "الاستقلال مول"),
    ("رقمه؟", "place_info", "الهاتف:"),
    ("في مثله؟", "get_recommendations", "أماكن مشابهة"),
    ("سعره؟", "place_info", "مستوى السعر:"),
    ("متى اوقات دوامه؟", "place_info", "أوقات الدوام:"),
    ("هل هو مفتوح اليوم؟", "place_info", "أوقات الدوام يوم"),
    ("احكيلي عنه", "place_info", "الاستقلال مول"),
]
for q, exp_tool, exp_text in follow_up_cases:
    reply, dbg = chatbot.ask_chatbot(q, session_id="follow-1")
    ok = dbg.get("tool_used") == exp_tool and (exp_text is None or exp_text in reply)
    print(f"  {'[PASS]' if ok else '[FAIL]'} {q!r} -> {dbg.get('tool_used')}")
reply, dbg = chatbot.ask_chatbot("رقمه؟", session_id="follow-new")
print(f"  {'[PASS]' if 'لم يتضح المكان' in reply else '[FAIL]'} follow-up without any previous place asks for the name")
chatbot.ask_chatbot("وريني كل الحدائق", session_id="follow-list")
reply, dbg = chatbot.ask_chatbot("رقمه؟", session_id="follow-list")
print(f"  {'[PASS]' if 'لم يتضح المكان' in reply else '[FAIL]'} follow-up after a list does not guess a place")

print("\nNEARBY TO A PLACE")
nearby_place_cases = [
    ("بدي مطعم قريب عن حديقة الملك عبد الله الثاني", "nearby_to_place", "(مطاعم) إلى حدائق الملك عبدالله الثاني"),
    ("بدي مطعم قريب من الحديقة", "nearby_to_place", "(مطاعم) إلى حدائق الملك عبدالله الثاني"),
    ("restaurants near Taj Mall", "nearby_to_place", "(مطاعم) to تاج مول"),
    ("places near Luna Park", "nearby_to_place", "Nearest places to لونا بارك"),
    ("أماكن قريبة من سوق جارا", "nearby_to_place", "أقرب الأماكن إلى سوق جارا"),
    ("cafe near Sweifieh please", "nearby_search", None),
]
for i, (q, exp_tool, exp_text) in enumerate(nearby_place_cases):
    sid = "nearplace-1" if i < 2 else f"nearplace-{i}"
    reply, dbg = chatbot.ask_chatbot(q, session_id=sid)
    ok = dbg.get("tool_used") == exp_tool and (exp_text is None or exp_text in reply)
    print(f"  {'[PASS]' if ok else '[FAIL]'} {q!r} -> {dbg.get('tool_used')}")

print("\nPLURAL FOLLOW-UPS")
plural_cases = [
    ("بدي مطعم قريب عن حديقة الملك عبد الله الثاني", "nearby_to_place", None),
    ("وين اماكنهم ب اي منطقه؟", "results_info", "المنطقة التقريبية"),
    ("ارقامهم؟", "results_info", "الهاتف:"),
    ("تقييماتهم؟", "results_info", "التقييم:"),
    ("رابط مواقعهم", "results_info", "خرائط جوجل:"),
]
for q, exp_tool, exp_text in plural_cases:
    reply, dbg = chatbot.ask_chatbot(q, session_id="plural-1")
    ok = dbg.get("tool_used") == exp_tool and (exp_text is None or exp_text in reply)
    print(f"  {'[PASS]' if ok else '[FAIL]'} {q!r} -> {dbg.get('tool_used')}")
reply, dbg = chatbot.ask_chatbot("وين اماكنهم؟", session_id="plural-empty")
print(f"  {'[PASS]' if 'لا توجد قائمة سابقة' in reply else '[FAIL]'} plural follow-up with no previous list asks for names")

print("\nNO ANSWER")
import os
if os.path.exists(chatbot.UNANSWERED_LOG_PATH):
    os.remove(chatbot.UNANSWERED_LOG_PATH)
reply, dbg = chatbot.ask_chatbot("بدي مكان حلو اليوم ضروري", session_id="noanswer-1")
print(f"  {'[PASS]' if dbg.get('tool_used') == 'no_answer' and 'لا تتوفر لدي معلومات كافية' in reply else '[FAIL]'} vague request says it does not know")
print(f"  {'[PASS]' if os.path.exists(chatbot.UNANSWERED_LOG_PATH) else '[FAIL]'} unanswered question is logged to a file")
reply, dbg = chatbot.ask_chatbot("بدي مكان هادي", session_id="noanswer-2")
print(f"  {'[PASS]' if dbg.get('tool_used') == 'search_by_text' else '[FAIL]'} request with a clear intent is still answered")