import { emitKeypressEvents } from 'node:readline';
import { createInterface } from 'node:readline/promises';
import { fileURLToPath } from 'node:url';
import dotenv from 'dotenv';
import mysql from 'mysql2/promise';
import { bootstrapAdmin } from '../src/adminBootstrap.js';

const envPath = fileURLToPath(new URL('../.env', import.meta.url));
dotenv.config({ path: envPath });

function readSecret(label) {
    const input = process.stdin;
    const output = process.stdout;
    if (!input.isTTY || !output.isTTY || typeof input.setRawMode !== 'function') {
        throw new Error('Run this command in an interactive terminal so the password can be entered privately.');
    }

    emitKeypressEvents(input);
    const previousRawMode = input.isRaw;
    input.setRawMode(true);
    input.resume();
    output.write(label);

    return new Promise((resolve, reject) => {
        let value = '';
        const finish = (error) => {
            input.off('keypress', onKeypress);
            input.setRawMode(previousRawMode);
            output.write('\n');
            if (error) reject(error);
            else resolve(value);
        };
        const onKeypress = (character, key = {}) => {
            if (key.ctrl && key.name === 'c') {
                finish(new Error('Administrator setup cancelled.'));
            } else if (key.name === 'return' || key.name === 'enter') {
                finish();
            } else if (key.name === 'backspace') {
                if (value.length) {
                    value = [...value].slice(0, -1).join('');
                    output.write('\b \b');
                }
            } else if (character && !key.ctrl && !key.meta) {
                value += character;
                output.write('*'.repeat([...character].length));
            }
        };
        input.on('keypress', onKeypress);
    });
}

async function main() {
    if (process.argv.length > 2) {
        throw new Error('This command does not accept arguments.');
    }
    if (!process.stdin.isTTY || !process.stdout.isTTY || typeof process.stdin.setRawMode !== 'function') {
        throw new Error('Run this command in an interactive terminal so the password can be entered privately.');
    }
    if (!process.env.DB_HOST || !process.env.DB_USER || !process.env.DB_NAME) {
        throw new Error('Set DB_HOST, DB_USER, and DB_NAME in the backend .env first.');
    }
    if (process.env.DB_NAME !== 'dalilak_db') {
        throw new Error('Refusing to create an administrator outside dalilak_db.');
    }

    const prompt = createInterface({ input: process.stdin, output: process.stdout });
    let email;
    let fullName;
    let confirmation;
    try {
        email = await prompt.question('Administrator email: ');
        fullName = await prompt.question('Administrator full name: ');
        confirmation = await prompt.question('Type CREATE to create the first administrator: ');
    } finally {
        prompt.close();
    }
    if (confirmation.trim() !== 'CREATE') {
        throw new Error('Administrator setup cancelled.');
    }

    const [firstName, ...lastName] = fullName.trim().replace(/\s+/g, ' ').split(' ');
    const password = await readSecret('Password (12–128 characters): ');
    const repeatedPassword = await readSecret('Confirm password: ');
    if (password !== repeatedPassword) {
        throw new Error('The passwords do not match.');
    }

    const connection = await mysql.createConnection({
        host: process.env.DB_HOST,
        port: Number(process.env.DB_PORT || 3306),
        user: process.env.DB_USER,
        password: process.env.DB_PASSWORD,
        database: process.env.DB_NAME,
    });
    try {
        const account = await bootstrapAdmin(connection, {
            email,
            firstName,
            lastName: lastName.join(' '),
            password,
        });
        console.log(`Created the initial administrator account for ${account.email}.`);
    } finally {
        await connection.end();
    }
}

main().catch((error) => {
    console.error('Administrator setup failed:', error.message);
    process.exitCode = 1;
});
