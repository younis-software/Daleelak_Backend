from flask import Flask, request, jsonify
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

app = Flask(__name__)
app.config['JSON_AS_ASCII'] = False


CSV_PATH = "amman_places_final_v3.csv"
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
        f"يُرجى التأكد من أنه نفس الملف الأصلي amman_places_final_v3.csv دون تعديل."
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
    similarity_scores = list(enumerate(similarity_matrix[idx]))
    similarity_scores = sorted(similarity_scores, key=lambda x: x[1], reverse=True)
    similarity_scores = similarity_scores[1:top_n + 1]
    recommended_indices = [i[0] for i in similarity_scores]
    return df['الاسم بالعربي'].iloc[recommended_indices].tolist()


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