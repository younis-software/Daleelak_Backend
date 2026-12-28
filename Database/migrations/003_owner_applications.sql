CREATE TABLE owner_applications (
    owner_application_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    phone VARCHAR(30) NOT NULL,
    business_description VARCHAR(350) NOT NULL,
    status ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending',
    rejection_reason VARCHAR(1000) NULL,
    submitted_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at TIMESTAMP NULL DEFAULT NULL,
    reviewed_by BIGINT UNSIGNED NULL,
    notification_status ENUM('not_applicable', 'pending', 'sending', 'sent', 'failed')
        NOT NULL DEFAULT 'not_applicable',
    notification_attempts INT UNSIGNED NOT NULL DEFAULT 0,
    notification_attempted_at TIMESTAMP NULL DEFAULT NULL,
    notification_error_code VARCHAR(100) NULL,
    PRIMARY KEY (owner_application_id),
    KEY idx_owner_applications_status_submitted (status, submitted_at),
    KEY idx_owner_applications_user_submitted (user_id, submitted_at),
    CONSTRAINT fk_owner_applications_user FOREIGN KEY (user_id) REFERENCES users (user_id)
        ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT fk_owner_applications_reviewer FOREIGN KEY (reviewed_by) REFERENCES users (user_id)
        ON DELETE SET NULL ON UPDATE CASCADE,
    CONSTRAINT chk_owner_application_rejection_reason CHECK (
        (status = 'rejected' AND rejection_reason IS NOT NULL AND CHAR_LENGTH(TRIM(rejection_reason)) > 0) OR
        (status <> 'rejected' AND rejection_reason IS NULL)
    ),
    CONSTRAINT chk_owner_application_business_description CHECK (
        CHAR_LENGTH(TRIM(business_description)) BETWEEN 15 AND 350
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE owner_application_images (
    image_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    owner_application_id BIGINT UNSIGNED NOT NULL,
    display_order TINYINT UNSIGNED NOT NULL,
    mime_type VARCHAR(50) NOT NULL DEFAULT 'image/jpeg',
    image_data MEDIUMBLOB NOT NULL,
    byte_size INT UNSIGNED NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (image_id),
    UNIQUE KEY uq_owner_application_image_order (owner_application_id, display_order),
    CONSTRAINT fk_owner_application_images_application FOREIGN KEY (owner_application_id)
        REFERENCES owner_applications (owner_application_id) ON DELETE CASCADE ON UPDATE CASCADE,
    CONSTRAINT chk_owner_application_image_type CHECK (mime_type = 'image/jpeg'),
    CONSTRAINT chk_owner_application_image_size CHECK (byte_size BETWEEN 1 AND 320000)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
