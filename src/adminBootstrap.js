import { hashPassword } from './password.js';

const bootstrapLockName = 'daleelak_initial_admin_bootstrap';

function validateAdmin({ email, firstName, lastName, password }) {
    if (typeof firstName !== 'string' || !firstName.trim() || firstName.trim().length > 100) {
        throw new Error('First name must contain 1 to 100 characters.');
    }
    if (typeof lastName !== 'string' || lastName.trim().length > 100) {
        throw new Error('Last name must not exceed 100 characters.');
    }
    if (typeof email !== 'string' || email.trim().length > 255
        || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
        throw new Error('A valid email address is required.');
    }
    if (typeof password !== 'string' || password.length < 12 || password.length > 128) {
        throw new Error('The initial administrator password must be 12 to 128 characters.');
    }
}

export async function bootstrapAdmin(connection, input) {
    validateAdmin(input);
    const email = input.email.trim().toLowerCase();
    const firstName = input.firstName.trim();
    const lastName = input.lastName.trim();
    const displayName = [firstName, lastName].filter(Boolean).join(' ');

    const [locks] = await connection.query('SELECT GET_LOCK(?, 10) AS acquired', [bootstrapLockName]);
    if (Number(locks[0]?.acquired) !== 1) {
        throw new Error('Could not acquire the administrator setup lock. Try again later.');
    }

    let transactionStarted = false;
    try {
        await connection.beginTransaction();
        transactionStarted = true;

        const [admins] = await connection.query(
            "SELECT user_id FROM users WHERE role = 'admin' LIMIT 1 FOR UPDATE",
        );
        if (admins.length) {
            throw new Error('An administrator already exists. Bootstrap is allowed only once.');
        }

        const [existing] = await connection.query(
            'SELECT user_id FROM users WHERE email = ? LIMIT 1 FOR UPDATE',
            [email],
        );
        if (existing.length) {
            throw new Error('That email address is already in use.');
        }

        const passwordHash = hashPassword(input.password);
        const [result] = await connection.query(
            `INSERT INTO users
             (first_name, last_name, email, email_verified_at, password_hash, profile_image, role, status, created_at, updated_at)
             VALUES (?, ?, ?, NOW(), ?, '/uploads/profiles/default-avatar.png', 'admin', 'active', NOW(), NOW())`,
            [firstName, lastName, email, passwordHash],
        );
        await connection.query(
            'INSERT INTO user_profiles (user_id, display_name, preferred_language) VALUES (?, ?, ?)',
            [result.insertId, displayName, 'ar'],
        );

        await connection.commit();
        transactionStarted = false;
        return { userId: result.insertId, email };
    } catch (error) {
        if (transactionStarted) {
            try {
                await connection.rollback();
            } catch (rollbackError) {
                throw new AggregateError([error, rollbackError], 'Administrator bootstrap failed and rollback also failed.');
            }
        }
        if (error?.code === 'ER_DUP_ENTRY') {
            throw new Error('That email address is already in use.', { cause: error });
        }
        throw error;
    }
}
