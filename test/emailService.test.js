import assert from 'node:assert/strict';
import test from 'node:test';
import { createEmailService, EmailConfigurationError } from '../src/emailService.js';

test('SMTP configuration creates a secure transport and sends the verification code', async () => {
    let transportConfiguration;
    let message;
    const service = createEmailService({
        env: {
            SMTP_HOST: 'smtp.gmail.com',
            SMTP_PORT: '587',
            SMTP_SECURE: 'false',
            SMTP_USER: 'daleelak@example.com',
            SMTP_PASSWORD: 'local-test-password',
            EMAIL_FROM: 'Daleelak <daleelak@example.com>',
        },
        createTransport: configuration => {
            transportConfiguration = configuration;
            return { sendMail: async value => { message = value; } };
        },
    });

    service.assertConfigured();
    await service.sendVerificationCode('visitor@example.com', '004271');

    assert.equal(transportConfiguration.host, 'smtp.gmail.com');
    assert.equal(transportConfiguration.port, 587);
    assert.equal(transportConfiguration.secure, false);
    assert.equal(transportConfiguration.auth.pass, 'local-test-password');
    assert.equal(message.to, 'visitor@example.com');
    assert.match(message.text, /004271/);
    assert.equal(message.from, 'Daleelak <daleelak@example.com>');
});

test('SMTP sends a password reset code with its expiration notice', async () => {
    let message;
    const service = createEmailService({
        env: {
            SMTP_HOST: 'smtp.gmail.com',
            SMTP_PORT: '587',
            SMTP_USER: 'daleelak@example.com',
            SMTP_PASSWORD: 'local-test-password',
        },
        createTransport: () => ({ sendMail: async value => { message = value; } }),
    });

    await service.sendPasswordResetCode('person@example.com', '004271');

    assert.equal(message.to, 'person@example.com');
    assert.match(message.subject, /استعادة كلمة المرور/);
    assert.match(message.text, /004271/);
    assert.match(message.text, /10 دقائق/);
});

test('missing SMTP credentials fail explicitly without creating a transport', () => {
    let created = false;
    const service = createEmailService({
        env: {},
        createTransport: () => {
            created = true;
            return { sendMail: async () => {} };
        },
    });

    assert.throws(() => service.assertConfigured(), EmailConfigurationError);
    assert.equal(created, false);
});

test('owner decision email includes rejection reason as escaped HTML', async () => {
    let message;
    const service = createEmailService({
        env: {
            SMTP_HOST: 'smtp.gmail.com',
            SMTP_PORT: '587',
            SMTP_USER: 'daleelak@example.com',
            SMTP_PASSWORD: 'local-test-password',
        },
        createTransport: () => ({ sendMail: async value => { message = value; } }),
    });

    await service.sendOwnerApplicationDecision('owner@example.com', {
        decision: 'rejected',
        rejectionReason: '<script>alert("no")</script>',
    });

    assert.equal(message.to, 'owner@example.com');
    assert.match(message.subject, /رفض/);
    assert.match(message.text, /<script>alert/);
    assert.doesNotMatch(message.html, /<script>/);
    assert.match(message.html, /&lt;script&gt;/);
});
