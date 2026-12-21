import os
from flask import Flask, request, jsonify
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False


_BASE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.environ.get("DALEELAK_PLACES_CSV") or next(
    (os.path.join(_BASE, n) for n in ("amman_places_final_v4.csv", "amman_places_final_v3.csv")
     if os.path.exists(os.path.join(_BASE, n))), os.path.join(_BASE, "amman_places_final_v3.csv"))
REQUIRED_COLUMNS = ["الاسم بالعربي", "التصنيف", "Tags", "Description"]

try:
    df = pd.read_csv(CSV_PATH)
except FileNotFoundError:
    raise SystemExit(
        f"تعذّر العثور على ملف البيانات \"{CSV_PATH}\". يُرجى التأكد من وجوده في مجلد المشروع "
        f"ومن تطابق اسمه تماماً (بما في ذلك حالة الأحرف)."
    )
except pd.errors.EmptyDataError:
    raise SystemExit(f"ملف البيانات \"{CSV_PATH}\" فارغ أو تالف. يُرجى التأكد من احتوائه على بيانات.")
except Exception as e:
    raise SystemExit(f"حدث خطأ غير متوقع أثناء تحميل ملف البيانات \"{CSV_PATH}\": {e!r}")

missing_cols = [c for c in REQUIRED_COLUMNS if c not in df.columns]
if missing_cols:
    raise SystemExit(
        f"ملف البيانات ينقصه الأعمدة التالية: {missing_cols}. "
        f"يُرجى التأكد من أنه ملف الأماكن الأصلي (amman_places_final_v4.csv أو v3) دون تعديل."
    )

df = df.drop_duplicates(subset=["الاسم بالعربي"], keep="first").reset_index(drop=True)

df['Tags'] = df['Tags'].fillna('')
df['Description'] = df['Description'].fillna('')
df['التصنيف'] = df['التصنيف'].fillna('')

df['التصنيف_قائمة'] = df['التصنيف'].apply(lambda x: [cat.strip() for cat in x.split(',')])

df['combined_features'] = df['التصنيف'] + ' ' + df['Tags'] + ' ' + df['Description']

try:
    tfidf = TfidfVectorizer()
    tfidf_matrix = tfidf.fit_transform(df['combined_features'])
    similarity_matrix = cosine_similarity(tfidf_matrix)
except Exception as e:
    raise SystemExit(f"حدث خطأ أثناء تجهيز محرك البحث (TF-IDF): {e!r}")


def get_recommendations(place_name, place_id=None, top_n=10):
    if not place_name or not isinstance(place_name, str):
        return None

    matches = df[df['الاسم بالعربي'] == place_name]

    if place_id:
        matches = matches[matches['Place ID'] == place_id]

    if matches.empty:
        return None

    idx = matches.index[0]
    scores = [(_similar_score(idx, j), j) for j in df.index if j != idx]
    scores.sort(key=lambda x: (-x[0], x[1]))
    recommended_indices = [j for _, j in scores[:top_n]]
    return df['الاسم بالعربي'].iloc[recommended_indices].tolist()


_CATS = df['التصنيف_قائمة'].apply(lambda cats: {c for c in cats if c})
_TAGS = df['Tags'].apply(lambda t: {x.strip() for x in str(t).replace(',', '،').split('،') if x.strip()})
_RATING = pd.to_numeric(df['التقييم'], errors='coerce').fillna(0)
_COUNT = pd.to_numeric(df['عدد التقييمات'], errors='coerce').fillna(0)
_LAT = pd.to_numeric(df['Latitude'], errors='coerce')
_LON = pd.to_numeric(df['Longitude'], errors='coerce')
_AFFINITY = {}
for _a, _b, _w in [
    ('شوارع ومناطق سياحية', 'اسواق شعبية', 0.7), ('شوارع ومناطق سياحية', 'اماكن أثرية', 0.5),
    ('شوارع ومناطق سياحية', 'حدائق', 0.3), ('متاحف', 'اماكن أثرية', 0.6), ('كافيهات', 'مطاعم', 0.6),
    ('مولات', 'اسواق شعبية', 0.4), ('ملاهي', 'الأماكن المائية', 0.6), ('مسابح', 'الأماكن المائية', 0.7),
    ('حدائق', 'مزارع', 0.4),
]:
    _AFFINITY[(_a, _b)] = _AFFINITY[(_b, _a)] = _w


def _jaccard(a, b):
    return len(a & b) / len(a | b) if (a or b) else 0.0


def _category_similarity(a, b):
    if not a or not b:
        return 0.0
    aff = lambda x, y: 1.0 if x == y else _AFFINITY.get((x, y), 0.0)
    ab = sum(max(aff(x, y) for y in b) for x in a) / len(a)
    ba = sum(max(aff(y, x) for x in a) for y in b) / len(b)
    return (ab + ba) / 2


def _quality(j):
    import math
    return max(0.0, (_RATING.iloc[j] - 3) / 2) * min(1.0, math.log1p(_COUNT.iloc[j]) / math.log1p(5000))


def _nearness(i, j):
    import math
    if pd.isna(_LAT.iloc[i]) or pd.isna(_LAT.iloc[j]):
        return 0.0
    dy = (_LAT.iloc[i] - _LAT.iloc[j]) * 111.0
    dx = (_LON.iloc[i] - _LON.iloc[j]) * 94.0
    return math.exp(-math.hypot(dx, dy) / 3.0)


def _similar_score(i, j):
    return (0.5 * _category_similarity(_CATS.iloc[i], _CATS.iloc[j]) + 0.25 * _jaccard(_TAGS.iloc[i], _TAGS.iloc[j])
            + 0.1 * _nearness(i, j) + 0.15 * _quality(j))


def filter_by_category(category):
    filtered = df[df['التصنيف_قائمة'].apply(lambda cats: category in cats)]
    return filtered['الاسم بالعربي'].tolist()


_IDF_BY_TERM = dict(zip(tfidf.get_feature_names_out(), tfidf.idf_))
_MIN_INFORMATIVE_IDF = 1.5


def has_informative_terms(user_query):
    for token in tfidf.build_analyzer()(user_query):
        if token in ENGLISH_STOP_WORDS:
            continue
        if _IDF_BY_TERM.get(token, 0) >= _MIN_INFORMATIVE_IDF:
            return True
    return False


def search_by_text(user_query, top_n=5, include_categories=None, exclude_categories=None, price_level=None):
    user_vector = tfidf.transform([user_query])
    scores = cosine_similarity(user_vector, tfidf_matrix)[0]
    mask = pd.Series(True, index=df.index)
    if include_categories:
        include = set(include_categories)
        mask &= df['التصنيف_قائمة'].apply(lambda cats: bool(include.intersection(cats)))
    if exclude_categories:
        exclude = set(exclude_categories)
        mask &= ~df['التصنيف_قائمة'].apply(lambda cats: bool(exclude.intersection(cats)))
    if price_level:
        mask &= df['مستوى السعر'] == price_level
    ratings = pd.to_numeric(df['التقييم'], errors='coerce').fillna(0)
    candidates = [(i, scores[i], ratings.iloc[i]) for i in range(len(df)) if mask.iloc[i]]
    candidates.sort(key=lambda c: (-round(c[1], 6), -c[2]))
    return df['الاسم بالعربي'].iloc[[c[0] for c in candidates[:top_n]]].tolist()


@app.route('/recommend', methods=['GET'])
def recommend():
    place_name = request.args.get('place')
    place_id = request.args.get('place_id')

    if not place_name:
        return jsonify({'error': 'يجب إرسال معامل place'}), 400

    result = get_recommendations(place_name, place_id=place_id)

    if result is None:
        return jsonify({'error': f'لم يتم العثور على مكان باسم: {place_name}'}), 404

    return jsonify({'recommendations': result})


@app.route('/filter', methods=['GET'])
def filter_category():
    category = request.args.get('category')

    if not category:
        return jsonify({'error': 'يجب إرسال معامل category'}), 400

    return jsonify({'places': filter_by_category(category)})


@app.route('/search', methods=['GET'])
def search():
    query = request.args.get('query')

    if not query:
        return jsonify({'error': 'يجب إرسال معامل query'}), 400

    return jsonify({'results': search_by_text(query)})


if __name__ == '__main__':
    app.run(debug=False)