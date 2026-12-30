import multer from 'multer';

const uploadProofs = multer({
    storage: multer.memoryStorage(),
    limits: { fileSize: 320000, files: 5, fields: 10, parts: 16, fieldSize: 2048 },
    fileFilter: (req, file, callback) => {
        if (file.mimetype !== 'image/jpeg') {
            callback(new multer.MulterError('LIMIT_UNEXPECTED_FILE', file.fieldname));
            return;
        }
        callback(null, true);
    },
});

export function parseProofUploads(req, res, next) {
    uploadProofs.array('proofs', 5)(req, res, error => {
        if (!error) return next();
        const tooLarge = error instanceof multer.MulterError && error.code === 'LIMIT_FILE_SIZE';
        return res.status(tooLarge ? 413 : 400).json({
            success: false,
            message: tooLarge
                ? 'حجم صورة الإثبات يجب ألا يتجاوز 320 كيلوبايت.'
                : 'تعذر قراءة صور الإثبات. أرفق حتى خمس صور بصيغة JPG.',
        });
    });
}
