// Run from the backend: node Database/import_v4.mjs --publish
// Without --publish, verify an existing import. No demo SQL is executed.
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
const publish = process.argv.length === 3 && process.argv[2] === '--publish';
const env = dotenv.parse(readFileSync(file('../.env')));
assert.equal(env.DB_NAME, 'dalilak_db');
assert.ok(['localhost','127.0.0.1','::1'].includes(env.DB_HOST));
const ids = new Set(records.map(r=>r.place.external_id));
assert.equal(records.length,1468);
assert.equal(ids.size,1468);
assert.equal(records.filter(r=>r.city==='Amman').length,1310);
assert.equal(records.filter(r=>r.city==='Maan').length,158);
const db = await mysql.createConnection({ host: env.DB_HOST, user: env.DB_USER, password: env.DB_PASSWORD,
  port: Number(env.DB_PORT || 3306), database: env.DB_NAME, charset:'UTF8MB4_0900_AI_CI' });
const read = async (sql,args) => {
  assert.ok(/^SELECT\s/i.test(sql));
  return (await db.query(sql,args))[0];
};
const inserted = {};
const esc = mysql.escapeId;
async function append(table, rows, points=false) {
  if (!rows.length) return;
  assert.ok(publish, 'Missing rows in '+table+' during verification');
  const cols = Object.keys(rows[0]).filter(k=>!points || !['latitude','longitude'].includes(k));
  const names = cols.map(k=>esc(k)).join(',')+(points?',place_location':'');
  const params = '(' + cols.map(()=>'?').join(',') + (points?',ST_SRID(POINT(?,?),4326)':'') + ')';
  for (let i=0; i<rows.length; i+=100) {
    const batch=rows.slice(i,i+100);
    const values=batch.flatMap(r=>[...cols.map(k=>r[k]),...(points?[r.longitude,r.latitude]:[])]);
    assert.ok(!values.includes(undefined));
    const [result]=await db.query('INSERT INTO '+esc(table)+' ('+names+') VALUES '+batch.map(()=>params).join(','), values);
    assert.equal(result.affectedRows,batch.length);
    assert.equal(result.warningStatus,0,table+' warning');
    inserted[table]=(inserted[table]||0)+result.affectedRows;
  }
}
function verify(actual, expected, label) {
  assert.ok(actual,'Missing '+label);
  for (const [key,value] of Object.entries(expected)) {
    const a=actual[key];
    const ok = key==='external_rating' && value!==null ? a!=null && Number(a)===Number(value)
      : ['latitude','longitude'].includes(key) ? a!=null && Math.abs(a-value)<1e-8
      : a===(typeof value==='boolean'?Number(value):value);
    assert.ok(ok, 'Mismatch in '+label+'.'+key);
  }
}
async function parents(table, rows, key, pk) {
  const wanted = new Map();
  for (const row of rows) {
    const k=key(row);
    if(wanted.has(k)) assert.deepEqual(wanted.get(k),row);
    wanted.set(k,row);
  }
  const find=async()=>new Map((await read('SELECT * FROM '+esc(table))).map(r=>[key(r),r]));
  const existing=await find();
  await append(table,[...wanted.values()].filter(r=>!existing.has(key(r))));
  const current=await find();
  for(const [k,r] of wanted) verify(current.get(k),r,table);
  return k=>current.get(k)[pk];
}
async function checkLinks(table, rows, key) {
  const actual=(await read('SELECT * FROM '+esc(table))).filter(r=>importedKeys.has(r.place_id));
  assert.equal(actual.length,rows.length,table);
  const mapped=new Map(actual.map(r=>[key(r),r]));
  assert.equal(mapped.size,rows.length);
  for (const r of rows) verify(mapped.get(key(r)),r,table);
}
const importedKeys=new Set();
try {
  const [ctx]=await read('SELECT DATABASE() AS db, @@sql_mode AS mode, @@foreign_key_checks AS fk');
  assert.ok(ctx.db===env.DB_NAME && ctx.fk===1 && ctx.mode.includes('STRICT_') && !ctx.mode.includes('NO_BACKSLASH_ESCAPES'));
  if (publish) assert.equal((await read("SELECT GET_LOCK('dalilak_db.v4.import',5) AS taken"))[0].taken,1);
  await db.beginTransaction();
  const selectPlaces = 'SELECT p.*,ST_Latitude(place_location) AS latitude,ST_Longitude(place_location) AS longitude FROM places p';
  const before = await read(selectPlaces+(publish?' FOR UPDATE':''));
  const known=new Set(before.map(p=>p.external_id));
  const pending=records.filter(r=>!known.has(r.place.external_id));
  // This initial catalogue only accepts a clean first run or an exact replay.
  assert.ok(!pending.length || !before.length, 'Unexpected pre-existing places. Review collisions before merging.');
  const country=await parents('countries',[{country_code:'JO',name_ar:'الأردن',name_en:'Jordan'}],r=>r.country_code,'country_id');
  const city=await parents('cities',Object.entries(cities).map(([name_en,name_ar])=>({name_en,name_ar,country_id:country('JO')})),
    r=>r.country_id+'/'+r.name_en,'city_id');
  const cityId=r=>city(country('JO')+'/'+r.city);
  const area=await parents('areas',records.map(r=>({city_id:cityId(r),name_en:r.area,name_ar:r.area_ar})),
    r=>r.city_id+'/'+r.name_en,'area_id');
  const category=await parents('categories',records.flatMap(r=>r.categories),r=>r.slug,'category_id');
  const tag=await parents('tags',records.flatMap(r=>r.tags),r=>r.slug,'tag_id');
  const venue=r=>({...r.place,area_id:area(cityId(r)+'/'+r.area),status:'approved',publication_status:'published',
    latitude:r.latitude,longitude:r.longitude});
  await append('places',pending.map(venue),true);
  const stored=new Map((await read(selectPlaces)).map(r=>[r.external_id,r]));
  const links={place_categories:[],place_tags:[],opening_hours:[]};
  for(const item of records){
    const row=stored.get(item.place.external_id);
    verify(row,venue(item),'places '+item.place.external_id);
    assert.equal(row.deleted_at,null);
    const place_id=row.place_id;
    importedKeys.add(place_id);
    item.categories.forEach((label,i)=>links.place_categories.push({place_id,category_id:category(label.slug),is_primary:i===0}));
    for(const label of item.tags) links.place_tags.push({place_id,tag_id:tag(label.slug)});
    for(const h of item.opening_hours) links.opening_hours.push({place_id,...h});
  }
  assert.equal(importedKeys.size,records.length);
  if (pending.length) for (const [table, rows] of Object.entries(links)) await append(table,rows);
  await checkLinks('place_categories',links.place_categories,r=>r.place_id+'/'+r.category_id);
  await checkLinks('place_tags',links.place_tags,r=>r.place_id+'/'+r.tag_id);
  await checkLinks('opening_hours',links.opening_hours,r=>[r.place_id,r.day_of_week,r.period_number].join('/'));
  const active=(await read('SELECT external_id,city_name_en FROM v_active_places')).filter(p=>ids.has(p.external_id));
  assert.equal(active.length,records.length);
  for (const c of Object.keys(cities)) assert.equal(active.filter(p=>p.city_name_en===c).length,records.filter(r=>r.city===c).length);
  await db.commit();
  console.log({inserted,verified:importedKeys.size,visible:active.length});
} catch (e) {
  await db.rollback();
  console.error('Import not completed:',e.code || e.message);
  process.exitCode=1;
} finally { await db.end(); }
