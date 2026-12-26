import nodemailer from 'nodemailer';

export class EmailConfigurationError extends Error {
    constructor() {
        super('خدمة البريد غير مهيأة. أضف إعدادات SMTP إلى ملف .env.');
        this.name = 'EmailConfigurationError';
    }
}

function escapeHtml(value) {
    return String(value).replace(/[&<>"']/g, character => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    })[character]);
}

export function createEmailService({ env = process.env, createTransport = nodemailer.createTransport } = {}) {
    let transporter;
    let transportConfiguration;

    function getConfiguration() {
        const host = env.SMTP_HOST?.trim();
        const port = Number(env.SMTP_PORT || 587);
        const user = env.SMTP_USER?.trim();
        const password = env.SMTP_PASSWORD;
        const from = env.EMAIL_FROM?.trim() || user;
        const secureValue = env.SMTP_SECURE;

        if (!host || !Number.isInteger(port) || port < 1 || port > 65535
            || !user || typeof password !== 'string' || !password || !from
            || (secureValue && !['true', 'false'].includes(secureValue.toLowerCase()))) {
            throw new EmailConfigurationError();
        }

        return {
            host,
            port,
            secure: secureValue ? secureValue.toLowerCase() === 'true' : port === 465,
            auth: { user, pass: password },
            from,
        };
    }

    function getTransporter(configuration) {
        const nextConfiguration = JSON.stringify(configuration);
        if (!transporter || nextConfiguration !== transportConfiguration) {
            transporter = createTransport({
                host: configuration.host,
                port: configuration.port,
                secure: configuration.secure,
                auth: configuration.auth,
                connectionTimeout: 10000,
                greetingTimeout: 10000,
                socketTimeout: 15000,
            });
            transportConfiguration = nextConfiguration;
        }
        return transporter;
    }

    return {
        assertConfigured() {
            getConfiguration();
        },
        async sendVerificationCode(email, code) {
            const configuration = getConfiguration();
            await getTransporter(configuration).sendMail({
                from: configuration.from,
                to: email,
                subject: 'رمز تأكيد البريد الإلكتروني - دليلك',
                text: `رمز تأكيد بريدك في دليلك هو ${code}. تنتهي صلاحيته خلال 10 دقائق.`,
                html: `<p>رمز تأكيد بريدك في دليلك:</p><p style="font-size:28px;font-weight:bold;letter-spacing:6px">${code}</p><p>تنتهي صلاحية الرمز خلال 10 دقائق. إذا لم تطلب إنشاء الحساب فتجاهل هذه الرسالة.</p>`,
            });
        },
        async sendPasswordResetCode(email, code) {
            const configuration = getConfiguration();
            await getTransporter(configuration).sendMail({
                from: configuration.from,
                to: email,
                subject: 'رمز استعادة كلمة المرور - دليلك',
                text: `رمز استعادة كلمة المرور في دليلك هو ${code}. تنتهي صلاحيته خلال 10 دقائق.`,
                html: `<p>رمز استعادة كلمة المرور في دليلك:</p><p style="font-size:28px;font-weight:bold;letter-spacing:6px">${code}</p><p>تنتهي صلاحية الرمز خلال 10 دقائق. إذا لم تطلب استعادة كلمة المرور فتجاهل هذه الرسالة.</p>`,
            });
        },
        async sendOwnerApplicationDecision(email, { decision, rejectionReason }) {
            if (!['approved', 'rejected'].includes(decision)) {
                throw new TypeError('Owner application decision must be approved or rejected.');
            }
            const configuration = getConfiguration();
            const approved = decision === 'approved';
            const subject = approved
                ? 'تمت الموافقة على طلب صاحب المنشأة - دليلك'
                : 'تم رفض طلب صاحب المنشأة - دليلك';
            const text = approved
                ? 'تمت الموافقة على طلبك لتصبح صاحب منشأة في منصة دليلك. سجّل الدخول للبدء.'
                : `نعتذر، تم رفض طلبك لتصبح صاحب منشأة في منصة دليلك.\nسبب الرفض: ${rejectionReason}`;
            const html = approved
                ? '<p>تمت الموافقة على طلبك لتصبح صاحب منشأة في منصة دليلك.</p><p>سجّل الدخول للبدء.</p>'
                : `<p>نعتذر، تم رفض طلبك لتصبح صاحب منشأة في منصة دليلك.</p><p><strong>سبب الرفض:</strong></p><p>${escapeHtml(rejectionReason)}</p>`;
            await getTransporter(configuration).sendMail({
                from: configuration.from,
                to: email,
                subject,
                text,
                html,
            });
        },
    };
}

export const emailService = createEmailService();
