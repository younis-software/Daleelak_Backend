import { OwnerApplicationError, ownerApplicationService } from '../ownerApplicationService.js';

function applicationId(value) {
    return typeof value === 'string' && /^[1-9]\d{0,19}$/.test(value) ? value : null;
}

function respondError(res, error, context) {
    if (error instanceof OwnerApplicationError) {
        return res.status(error.status).json({ success: false, message: error.message });
    }
    console.error(context, error.code || error.message);
    return res.status(500).json({ success: false, message: 'تعذر تنفيذ الطلب حاليًا.' });
}

export async function submitOwnerApplication(req, res) {
    try {
        const application = await ownerApplicationService.submit(req.user.user_id, {
            phone: req.body?.phone,
            businessName: req.body?.businessName,
            businessDescription: req.body?.businessDescription,
            images: req.files || [],
        });
        return res.status(201).json({
            success: true,
            message: 'تم استلام طلبك. حسابك قيد مراجعة الإدارة.',
            data: application,
        });
    } catch (error) {
        return respondError(res, error, 'Owner application submission failed:');
    }
}

export async function getMyOwnerApplication(req, res) {
    try {
        const application = await ownerApplicationService.getMine(req.user.user_id);
        return res.json({ success: true, data: application });
    } catch (error) {
        return respondError(res, error, 'Owner application status failed:');
    }
}

export async function listOwnerApplications(req, res) {
    try {
        const applications = await ownerApplicationService.listForAdmin(req.query.status || 'pending');
        return res.json({ success: true, count: applications.length, data: applications });
    } catch (error) {
        return respondError(res, error, 'Owner application list failed:');
    }
}

export async function getOwnerApplicationDetails(req, res) {
    const id = applicationId(req.params.id);
    if (!id) return res.status(400).json({ success: false, message: 'معرّف الطلب غير صالح.' });
    try {
        const application = await ownerApplicationService.getAdminDetails(id);
        return res.json({ success: true, data: application });
    } catch (error) {
        return respondError(res, error, 'Owner application details failed:');
    }
}

export async function getOwnerApplicationImage(req, res) {
    const id = applicationId(req.params.id);
    const imageId = applicationId(req.params.imageId);
    if (!id || !imageId) {
        return res.status(400).json({ success: false, message: 'معرّف الصورة أو الطلب غير صالح.' });
    }
    try {
        const image = await ownerApplicationService.getAdminImage(id, imageId);
        res.set({
            'Content-Type': image.mime_type,
            'Content-Length': String(image.byte_size),
            'Cache-Control': 'private, no-store',
            'X-Content-Type-Options': 'nosniff',
        });
        return res.send(image.image_data);
    } catch (error) {
        return respondError(res, error, 'Owner application image failed:');
    }
}

export async function decideOwnerApplication(req, res) {
    const id = applicationId(req.params.id);
    if (!id) return res.status(400).json({ success: false, message: 'معرّف الطلب غير صالح.' });
    try {
        const result = await ownerApplicationService.decide(
            id,
            req.user.user_id,
            req.body?.decision,
            req.body?.rejection_reason,
        );
        return res.json({
            success: true,
            message: result.emailStatus === 'sent'
                ? (result.decision === 'approved' ? 'تمت الموافقة وإرسال البريد لصاحب الطلب.' : 'تم الرفض وإرسال السبب لصاحب الطلب.')
                : 'تم حفظ القرار، لكن تعذر إرسال البريد. أعد المحاولة من لوحة الطلبات.',
            data: { status: result.decision, emailStatus: result.emailStatus },
        });
    } catch (error) {
        return respondError(res, error, 'Owner application decision failed:');
    }
}

export async function retryOwnerApplicationEmail(req, res) {
    const id = applicationId(req.params.id);
    if (!id) return res.status(400).json({ success: false, message: 'معرّف الطلب غير صالح.' });
    try {
        const result = await ownerApplicationService.retryDecisionEmail(id);
        return res.status(result.emailStatus === 'sent' ? 200 : 503).json({
            success: result.emailStatus === 'sent',
            message: result.emailStatus === 'sent'
                ? 'تم إرسال رسالة القرار.'
                : result.emailStatus === 'sending'
                    ? 'يجري إرسال الرسالة حاليًا.'
                    : 'تعذر إرسال الرسالة. تحقق من إعدادات البريد وحاول مجددًا.',
            data: { emailStatus: result.emailStatus },
        });
    } catch (error) {
        return respondError(res, error, 'Owner application email retry failed:');
    }
}
