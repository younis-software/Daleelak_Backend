import assert from 'node:assert/strict';
import test from 'node:test';
import { bootstrapAdmin } from '../src/adminBootstrap.js';

function fakeConnection({ admins = [], existing = [], failProfile = false } = {}) {
    const calls = [];
    const connection = {
        async query(sql, params = []) {
            calls.push({ sql, params });
            if (sql.includes('GET_LOCK')) return [[{ acquired: 1 }]];
            if (sql.includes("WHERE role = 'admin'")) return [admins];
            if (sql.includes('WHERE email = ?')) return [existing];
            if (sql.includes('INSERT INTO users')) return [{ insertId: 42 }];
            if (sql.includes('INSERT INTO user_profiles')) {
                if (failProfile) throw new Error('profile insert failed');
                return [{ affectedRows: 1 }];
            }
            throw new Error('Unexpected query: ' + sql);
        },
        async beginTransaction() {
            calls.push({ sql: 'BEGIN' });
        },
        async commit() {
            calls.push({ sql: 'COMMIT' });
        },
        async rollback() {
            calls.push({ sql: 'ROLLBACK' });
        },
    };
    return { connection, calls };
}

const account = {
    email: '  ADMIN@DALEELAK.COM ',
    firstName: '  Daleelak ',
    lastName: 'Administrator ',
    password: 'A-secure-admin-password-2026',
};

test('bootstrap creates a hashed active admin and profile in one transaction', async () => {
    const { connection, calls } = fakeConnection();
    const created = await bootstrapAdmin(connection, account);
    const userInsert = calls.find(call => call.sql.includes('INSERT INTO users'));
    const profileInsert = calls.find(call => call.sql.includes('INSERT INTO user_profiles'));

    assert.deepEqual(created, { userId: 42, email: 'admin@daleelak.com' });
    assert.equal(userInsert.params[0], 'Daleelak');
    assert.equal(userInsert.params[1], 'Administrator');
    assert.equal(userInsert.params[2], 'admin@daleelak.com');
    assert.match(userInsert.params[3], /^scrypt\$v1\$/);
    assert.notEqual(userInsert.params[3], account.password);
    assert.deepEqual(profileInsert.params, [42, 'Daleelak Administrator', 'ar']);
    assert.equal(calls.at(-1).sql, 'COMMIT');
});

test('bootstrap refuses a second admin and rolls back without inserting an account', async () => {
    const { connection, calls } = fakeConnection({ admins: [{ user_id: 7 }] });

    await assert.rejects(
        bootstrapAdmin(connection, account),
        /administrator already exists/i,
    );
    assert.equal(calls.some(call => call.sql.includes('INSERT INTO users')), false);
    assert.equal(calls.at(-1).sql, 'ROLLBACK');
});

test('bootstrap rolls back a partially created account if profile creation fails', async () => {
    const { connection, calls } = fakeConnection({ failProfile: true });

    await assert.rejects(bootstrapAdmin(connection, account), /profile insert failed/);
    assert.equal(calls.at(-1).sql, 'ROLLBACK');
});

test('bootstrap validates credentials before taking a lock or writing', async () => {
    const { connection, calls } = fakeConnection();

    await assert.rejects(
        bootstrapAdmin(connection, { ...account, password: 'short' }),
        /12 to 128 characters/,
    );
    assert.equal(calls.length, 0);
});
