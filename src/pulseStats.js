// One row per published place. Review triggers maintain average_rating from
// approved, non-deleted reviews. Fall back to the provider only when unrated.
// A featured experience is one place rated >= 4.5 before display rounding.
const pulseSql = `
    WITH active AS (
        SELECT place_id, COALESCE(NULLIF(average_rating, 0), NULLIF(external_rating, 0)) AS rating
        FROM places
        WHERE deleted_at IS NULL AND status = 'approved' AND publication_status = 'published'
    )
    SELECT ROUND(AVG(rating), 1) AS averageRating,
           COUNT(*) AS totalPlaces,
           (
               SELECT c.name_ar
               FROM active a
               JOIN place_categories pc ON pc.place_id = a.place_id
               JOIN categories c ON c.category_id = pc.category_id
               WHERE c.is_active = TRUE
               GROUP BY c.category_id, c.name_ar
               ORDER BY COUNT(*) DESC, c.category_id ASC
               LIMIT 1
           ) AS topCategory,
           COUNT(CASE WHEN rating >= 4.5 THEN 1 END) AS featuredExperiences
    FROM active`;

export async function readPulseStats(database) {
    const [[row]] = await database.query(pulseSql);
    return {
        averageRating: row.averageRating === null ? null : Number(row.averageRating),
        totalPlaces: Number(row.totalPlaces),
        topCategory: row.topCategory,
        featuredExperiences: Number(row.featuredExperiences),
    };
}
