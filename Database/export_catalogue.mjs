// npm run backup:places — export the public catalogue only. Never execute the output here.
import { readFile, writeFile, rename, unlink } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { pathToFileURL } from 'node:url';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';

const file = name => new URL(name, import.meta.url);
const output = file('05_real_data_backup.sql');

// Explicit allowlist. No account links, interaction counters, private storage keys or review data.
const columns = {
  countries: 'country_id country_code name_ar name_en is_active created_at updated_at',
  cities: 'city_id country_id name_ar name_en latitude longitude is_active created_at updated_at',
  areas: 'area_id city_id parent_area_id name_ar name_en latitude longitude is_active created_at updated_at',
  categories: 'category_id parent_category_id name_ar name_en slug description_ar description_en is_active created_at updated_at',
  tags: 'tag_id name_ar name_en slug is_active created_at updated_at',
  amenities: 'amenity_id name_ar name_en slug description_ar description_en icon_name is_active created_at updated_at',
  places: 'place_id external_id area_id name_ar name_en description_ar description_en slug address place_location ' +
    'phone email website google_maps_url price_level entry_fee_text estimated_spend_text price_notes ' +
    'external_rating external_review_count is_featured is_verified publication_status status created_at updated_at',
  place_categories: 'place_id category_id is_primary created_at',
  place_tags: 'place_id tag_id created_at',
  place_amenities: 'place_id amenity_id created_at',
  opening_hours: 'opening_hours_id place_id day_of_week period_number opens_at closes_at closes_next_day is_closed is_24_hours created_at updated_at',
  place_contacts: 'contact_id place_id contact_type contact_value label is_primary display_order created_at updated_at',
  place_images: 'image_id place_id image_url title alt_text display_order is_primary created_at',
};
const links = { place_categories: 'category_id', place_tags: 'tag_id', place_amenities: 'amenity_id' };

function check(ok, message) {
  if (!ok) throw new Error(message);
}

// Include only referenced rows and their ancestors. Each level becomes a separate FK-safe batch.
function hierarchy(rows, key, parent, ids) {
  const byId = new Map(rows.map(r => [r[key], r]));
  const levels = new Map();
  function depth(id) {
    if (levels.has(id)) {
      check(levels.get(id) !== -1, 'Circular reference in ' + key);
      return levels.get(id);
    }
    const row = byId.get(id);
    check(row, 'Missing reference in ' + key);
    levels.set(id, -1);
    const level = parent && row[parent] != null ? depth(row[parent]) + 1 : 0;
    levels.set(id, level);
    return level;
  }
  ids.forEach(depth);
  const groups = [];
  for (const row of rows) {
    if (levels.has(row[key])) (groups[levels.get(row[key])] ??= []).push(row);
  }
  return groups;
}

async function readCatalogue(db) {
  const data = {};
  const scope = "co.country_code='JO' AND c.name_en IN ('Amman','Maan')";
  const cityJoin = ' JOIN countries co ON co.country_id=c.country_id';
  const areaJoin = ' JOIN cities c ON c.city_id=a.city_id' + cityJoin;
  const placeJoin = ' JOIN areas a ON a.area_id=p.area_id' + areaJoin;
  const visible = scope + " AND p.deleted_at IS NULL AND p.status='approved' AND p.publication_status='published'";
  const sources = {
    countries: ["countries co WHERE co.country_code='JO'", 'co'],
    cities: ['cities c' + cityJoin + ' WHERE ' + scope, 'c'],
    areas: ['areas a' + areaJoin + ' WHERE ' + scope, 'a'],
    categories: ['categories t', 't'], tags: ['tags t', 't'], amenities: ['amenities t', 't'],
    places: ['places p' + placeJoin + ' WHERE ' + visible, 'p'],
  };

  for (const [name, fields] of Object.entries(columns)) {
    const active = ['place_contacts','place_images'].includes(name) ? ' AND t.deleted_at IS NULL' : '';
    const [source, alias] = sources[name] ?? [
      name + ' t JOIN places p ON t.place_id=p.place_id' + placeJoin + ' WHERE ' + visible + active, 't',
    ];
    const projection = fields.split(' ').map(col => col === 'place_location'
      ? 'HEX(ST_AsWKB(p.place_location)) AS place_location' : alias + '.' + col);
    const order = links[name] ? '1,2' : '1';
    const [rows] = await db.query('SELECT ' + projection.join(',') + ' FROM ' + source + ' ORDER BY ' + order);
    data[name] = [rows];
  }

  const places = data.places[0];
  check(data.cities[0].length === 2 && places.length > 0, 'Expected Amman, Maan and a nonempty catalogue. Previous file kept.');
  data.areas = hierarchy(data.areas[0], 'area_id', 'parent_area_id', places.map(r => r.area_id));
  for (const [link, key] of Object.entries(links)) {
    const table = link.slice('place_'.length);
    data[table] = hierarchy(data[table][0], key, table === 'categories' ? 'parent_category_id' : null,
      data[link][0].map(r => r[key]));
  }
  return data;
}

function literal(key, value) {
  if (value === null) return 'NULL';
  if (key === 'place_location') {
    check(/^[A-F0-9]{42}$/.test(value), 'Invalid point geometry');
    return "ST_GeomFromWKB(X'" + value + "',4326)";
  }
  if (typeof value === 'number' && Number.isFinite(value)) return String(value);
  check(typeof value === 'string', 'Unexpected value in ' + key);
  check(!/(?:[?&](?:access_token|token|api_?key|key|password|signature|x-amz-signature)=|https?:\/\/[^/\s]+:[^/\s]+@)/i.test(value),
    'Check potentially private URL in ' + key + ' before exporting');
  // Protect backslashes, line breaks and control bytes under either MySQL escaping mode.
  if (/[\\\x00-\x1f\x7f]/.test(value)) {
    return "CONVERT(X'" + Buffer.from(value).toString('hex') + "' USING utf8mb4)";
  }
  return "'" + value.replaceAll("'", "''") + "'";
}

function render(data) {
  const guard = Object.keys(columns).map(t => 'NOT EXISTS (SELECT 1 FROM ' + t + ')').join('\n  AND ');
  const sql = [
    '-- Public catalogue only. Generated with npm run backup:places.',
    '-- Fresh MySQL 8.0.19+ only. Run 01, 02, 03, then 05. Skip demo file 04.',
    '-- Use npm run db:setup for a new Docker database. Never use --force.',
    'USE dalilak_db;', 'SET NAMES utf8mb4;', "SET time_zone = '+00:00';",
    'START TRANSACTION;', 'SET @empty_catalogue = ' + guard + ';',
  ];
  for (const [table, groups] of Object.entries(data)) {
    const keys = columns[table].split(' ');
    sql.push('', '-- ' + table + ' (' + groups.reduce((sum, rows) => sum + rows.length, 0) + ')');
    for (const rows of groups) {
      for (let i = 0; i < rows.length; i += 100) {
        const values = rows.slice(i, i + 100).map(row =>
          '  ROW(' + keys.map(key => literal(key, row[key])).join(',') + ')');
        sql.push('INSERT INTO ' + table + ' (' + keys.join(',') + ')',
          'SELECT * FROM (VALUES', values.join(',\n'), ') AS seed WHERE @empty_catalogue = 1;');
      }
    }
  }
  sql.push('COMMIT;', "SELECT IF(@empty_catalogue, 'Imported', 'Skipped nonempty catalogue') AS catalogue_result;", '');
  return sql.join('\n');
}

export async function snapshot(env) {
  check(env.DB_NAME === 'dalilak_db' && env.DB_HOST && env.DB_USER, 'Check database settings in .env');
  const db = await mysql.createConnection({
    host: env.DB_HOST, port: Number(env.DB_PORT || 3306), user: env.DB_USER, password: env.DB_PASSWORD,
    database: env.DB_NAME, charset: 'UTF8MB4_0900_AI_CI', dateStrings: true,
    supportBigNumbers: true, bigNumberStrings: true,
  });
  try {
    await db.query("SET time_zone = '+00:00'");
    await db.query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ');
    await db.query('START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY');
    const data = await readCatalogue(db);
    await db.rollback();
    return render(data);
  } finally {
    await db.end();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const sql = await snapshot(dotenv.parse(await readFile(file('../.env'))));
    const tmp = file('05_real_data_backup.' + randomUUID() + '.tmp');
    try {
      await writeFile(tmp, sql, { flag: 'wx' });
      await rename(tmp, output);
    } catch (error) {
      await unlink(tmp).catch(() => {});
      throw error;
    }
    console.log('Database/05_real_data_backup.sql', sql.match(/^-- \w+ \(\d+\)$/gm).join('\n'));
  } catch (error) {
    console.error('Export failed:', error.code || error.message);
    process.exitCode = 1;
  }
}
