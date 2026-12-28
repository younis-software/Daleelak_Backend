// Read-only rehearsal. The Python converter supplies rows in memory, never SQL.
// node Database/check_catalogue.mjs
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';

const file = name => fileURLToPath(new URL(name, import.meta.url));
const venv = file(process.platform === 'win32' ? '../venv/Scripts/python.exe' : '../venv/bin/python');
const python = existsSync(venv) ? venv : (process.platform === 'win32' ? 'python' : 'python3');
const { cities, records } = JSON.parse(execFileSync(python, ['-B', file('prepare_places.py'), '--json'],
  { encoding: 'utf8', maxBuffer: 32 * 1024 * 1024 }));
const env = dotenv.parse(readFileSync(file('../.env')));
assert.equal(env.DB_NAME, 'dalilak_db');
const db = await mysql.createConnection({ host: env.DB_HOST, user: env.DB_USER, password: env.DB_PASSWORD,
  port: Number(env.DB_PORT || 3306), database: env.DB_NAME, charset: 'UTF8MB4_0900_AI_CI' });
const read = async (sql,args) => {
  assert.ok(/^SELECT\s/i.test(sql));
  return (await db.query(sql,args))[0];
};
try {
  const columns = await read(`SELECT table_name AS tbl, column_name AS col, character_maximum_length AS size,
    is_nullable AS nullable, column_default AS def, extra AS extra
    FROM information_schema.columns WHERE table_schema=DATABASE()`);
  const schema = new Map(columns.map(c => [c.tbl+'.'+c.col,c]));
  const required = columns.filter(c=>c.nullable==='NO' && c.def===null && !c.extra.includes('auto_increment'));
  const counts = {};
  function check(table, data) {
    for (const col of required) {
      if (col.tbl===table) assert.ok(data[col.col]!=null, table+'.'+col.col+' is required');
    }
    for (const [key,value] of Object.entries(data)) {
      const col = schema.get(table+'.'+key);
      assert.ok(col,table+'.'+key);
      if (typeof value === 'string' && col.size) {
        assert.ok([...value].length <= col.size && (col.size!==65535 || Buffer.byteLength(value)<=65535),key);
      }
    }
    counts[table]=(counts[table]||0)+1;
  }
  // These reference numbers live only in this validation process.
  const keys = new Map();
  function parent(table,key,data) {
    const name=table+':'+key;
    if (!keys.has(name)) {
      check(table,data);
      keys.set(name,{id:counts[table], data});
    }
    assert.deepEqual(keys.get(name).data,data);
    return keys.get(name).id;
  }
  const country_id=parent('countries','JO',{country_code:'JO',name_ar:'الأردن',name_en:'Jordan'});
  for (const item of records) {
    assert.ok(cities[item.city]);
    const city_id=parent('cities',item.city,{country_id,name_ar:cities[item.city],name_en:item.city});
    const area_id=parent('areas',city_id+'/'+item.area,{city_id,name_ar:item.area_ar,name_en:item.area});
    const place_id=parent('places',item.place.external_id,{...item.place,area_id,place_location:[item.longitude,item.latitude]});
    assert.ok(item.categories.length);
    item.categories.forEach((label,i)=>{
      const category_id=parent('categories',label.slug,label);
      check('place_categories',{place_id,category_id,is_primary:i===0});
    });
    for (const tag of item.tags) {
      const tag_id=parent('tags',tag.slug,tag);
      check('place_tags',{place_id,tag_id});
    }
    for (const period of item.opening_hours) check('opening_hours',{place_id,...period});
  }

  // Apply MySQL's own collation rules and SRID handling to a derived result set.
  const payload=records.map(r=>[r.place.external_id,r.place.slug,r.latitude,r.longitude,
    r.place.external_rating,r.place.external_review_count]);
  const [result]=await read(`SELECT COUNT(*) AS n,
    COUNT(DISTINCT x.ext) AS ids, COUNT(DISTINCT x.slug) AS slugs,
    SUM(EXISTS(SELECT 1 FROM places p WHERE p.external_id=x.ext AND p.slug=x.slug)) AS already_imported,
    SUM(EXISTS(SELECT 1 FROM places p WHERE (p.external_id=x.ext OR p.slug=x.slug)
        AND NOT ((p.external_id <=> x.ext) AND p.slug=x.slug))) AS collisions,
    SUM(ABS(ST_Latitude(ST_SRID(POINT(x.lon,x.lat),4326))-x.lat)>0.00000001 OR
        ABS(ST_Longitude(ST_SRID(POINT(x.lon,x.lat),4326))-x.lon)>0.00000001) AS bad_points,
    SUM(NOT ((x.rating IS NULL AND x.reviews=0) OR
        (x.rating IS NOT NULL AND x.rating BETWEEN 1 AND 5 AND x.reviews>0))) AS bad_ratings,
    COUNT(x.rating) AS rated
    FROM JSON_TABLE(?, '$[*]' COLUMNS(
      ext VARCHAR(128) COLLATE utf8mb4_0900_bin PATH '$[0]' ERROR ON ERROR,
      slug VARCHAR(255) COLLATE utf8mb4_0900_ai_ci PATH '$[1]' ERROR ON ERROR,
      lat DOUBLE PATH '$[2]' ERROR ON ERROR, lon DOUBLE PATH '$[3]' ERROR ON ERROR,
      rating DECIMAL(3,2) PATH '$[4]' ERROR ON ERROR, reviews INT UNSIGNED PATH '$[5]' ERROR ON ERROR
    )) AS x`, [JSON.stringify(payload)]);
  for(const key of ['ids','slugs','n']) assert.equal(result[key],records.length,key);
  for(const key of ['bad_points','bad_ratings','collisions']) assert.equal(Number(result[key]),0,key);
  assert.ok([0,records.length].includes(Number(result.already_imported)), 'Partial import. Review before proceeding.');
  console.log('Read-only catalogue preflight', counts, result);
} finally {
  await db.end();
}
