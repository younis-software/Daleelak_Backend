// Run from the backend with node Database/migrations/migrate.mjs [--apply].
// DDL commits per statement in MySQL. Resume safely after a completed stage.
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import mysql from 'mysql2/promise';
import dotenv from 'dotenv';

const read = name => readFileSync(new URL(name, import.meta.url), 'utf8');
const env = dotenv.parse(read('../../.env'));
const apply = process.argv.includes('--apply');
assert.equal(env.DB_NAME, 'dalilak_db');
assert.ok(['localhost', '127.0.0.1', '::1'].includes(env.DB_HOST));
const db = await mysql.createConnection({
  host: env.DB_HOST, port: Number(env.DB_PORT || 3306),
  user: env.DB_USER, password: env.DB_PASSWORD, database: env.DB_NAME,
  dateStrings: true, supportBigNumbers: true, bigNumberStrings: true,
});
const rows = async (sql, args) => (await db.query(sql, args))[0];
async function snapshot() {
  const result = {};
  const tables = await rows("SELECT table_name AS n FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE' ORDER BY table_name");
  assert.equal(tables.length, 23);
  for (const {n} of tables) {
    const table = mysql.escapeId(n);
    const fields = (await rows('SHOW COLUMNS FROM ' + table)).map(r => mysql.escapeId(r.Field));
    if (['users','user_profiles'].includes(n)) {
      result[n] = { fields, data: await rows('SELECT '+fields.join(',')+' FROM '+table+' ORDER BY user_id') };
    } else {
      result[n] = { count: (await rows('SELECT COUNT(*) AS n FROM '+table))[0].n };
    }
  }
  return result;
}
try {
  await db.query('SET SESSION lock_wait_timeout=10');
  const [ctx] = await rows('SELECT DATABASE() AS db, @@sql_mode AS mode, @@foreign_key_checks AS fk');
  assert.ok(ctx.db === 'dalilak_db' && ctx.mode.includes('STRICT_') && Number(ctx.fk) === 1);
  const before = await snapshot();
  const alters = read('001_place_import.sql').replace(/^--.*$/gm,'').split(';').map(s=>s.trim()).filter(Boolean);
  const groups = [
    ['users', ['age','gender']],
    ['places', ['owner_id','status']],
    ['places', ['external_id','external_rating','external_review_count','entry_fee_text','estimated_spend_text','price_notes']],
  ];
  assert.equal(alters.length,groups.length);
  const plan = [];
  for (const [i,[table, names]] of groups.entries()) {
    const cols = await rows('SHOW COLUMNS FROM ' + mysql.escapeId(table));
    const found = names.filter(name=>cols.some(col=>col.Field===name));
    if (found.length === names.length) continue;
    assert.equal(found.length, 0, 'Partial schema, inspect manually');
    assert.ok(alters[i].startsWith('ALTER TABLE '+table+' ' ) || alters[i].startsWith('ALTER TABLE '+table+'\n') || alters[i].startsWith('ALTER TABLE '+table+'\r\n'));
    if (i === 0) {
      assert.ok((await rows("SHOW CREATE TABLE users"))[0]['Create Table'].includes('chk_users_role'));
      assert.equal((await rows("SELECT 1 FROM users WHERE BINARY role NOT IN ('user','admin','owner') LIMIT 1")).length,0);
    }
    if (i === 1) assert.equal(Number(before.places.count), 0, 'Existing places need a publication decision');
    plan.push(alters[i]);
  }
  const views = read('../03_views_procedures.sql').match(/CREATE OR REPLACE VIEW v_(?:active_places|popular_places) AS[\s\S]*?;/g);
  assert.equal(views.length,2);
  console.log('Schema stages pending:',plan.length,'Views to refresh:', views.length);
  if (apply) {
    for (const ddl of plan) await db.query(ddl);
    for (const view of views) {
      await db.query('EXPLAIN ' + view.slice(view.indexOf('SELECT')));
      await db.query(view);
    }
    for (const [name,old] of Object.entries(before)) {
      const table=mysql.escapeId(name);
      if (old.fields) {
        const current=await rows('SELECT '+old.fields.join(',')+' FROM '+table+' ORDER BY user_id');
        assert.ok(JSON.stringify(current)===JSON.stringify(old.data),'Original account fields changed: '+name);
      } else {
        assert.equal((await rows('SELECT COUNT(*) AS n FROM '+table))[0].n, old.count, name);
      }
    }
    console.log('Original users and profiles unchanged. All other row counts unchanged.');
  }
} finally {
  await db.end();
}
