// npm run db:setup — explicit fresh Docker install. Never invoked by the server or exporter.
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';

const container = process.env.DALEELAK_SETUP_CONTAINER || 'dalilak_mysql_db';
function mysql(input) {
  // Keep credentials inside the container and pass UTF-8 bytes directly, including on Windows.
  return execFileSync('docker', ['exec', '-i', container, 'sh', '-c',
    'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --default-character-set=utf8mb4 --batch --skip-column-names -uroot dalilak_db'],
    { input, encoding: 'utf8', stdio: ['pipe', 'pipe', 'inherit'] }).trim();
}

try {
  const files = ['01_schema.sql', '02_indexes.sql', '03_views_procedures.sql', 'migrations/004_password_reset.sql', '05_real_data_backup.sql'];
  const scripts = files.map(name => readFileSync(new URL(name, import.meta.url), 'utf8'));
  if (mysql('SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE();') !== '0') {
    throw new Error('Setup refused. dalilak_db must be empty. No changes made.');
  }
  const result = mysql(scripts.join('\n'));
  if (result !== 'Imported') throw new Error('Expected a fresh catalogue import.');
  console.log('Published places by city\n' + mysql(
    'SELECT city_name_en,COUNT(*) FROM v_active_places GROUP BY city_name_en ORDER BY city_name_en;'));
} catch (error) {
  console.error(error.status ? 'Check Docker, MySQL readiness and SQL errors above.' : error.message);
  process.exitCode = 1;
}
