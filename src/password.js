import { randomBytes, scryptSync, timingSafeEqual } from 'node:crypto';
import bcrypt from 'bcrypt';

const SCRYPT_KEY_LENGTH = 64;
const SCRYPT_OPTIONS = { N: 16384, r: 8, p: 1 };

export function hashPassword(password) {
    const salt = randomBytes(16).toString('base64');
    const derived = scryptSync(password, salt, SCRYPT_KEY_LENGTH, SCRYPT_OPTIONS);
    return `scrypt$v1$${salt}$${derived.toString('base64')}`;
}

export function verifyPassword(password, stored) {
    if (typeof stored !== 'string') return false;
    if (stored.startsWith('scrypt$v1$')) {
        const parts = stored.split('$');
        if (parts.length !== 4) return false;
        let actual;
        try {
            actual = Buffer.from(parts[3], 'base64');
        } catch {
            return false;
        }
        const expected = scryptSync(password, parts[2], SCRYPT_KEY_LENGTH, SCRYPT_OPTIONS);
        return actual.length === expected.length && timingSafeEqual(actual, expected);
    }
    if (stored.startsWith('$2')) return bcrypt.compareSync(password, stored);
    return false;
}
