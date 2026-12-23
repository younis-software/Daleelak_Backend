-- Upgrade the original 2026-12 schema only. Fresh installations use 01..03.
-- No rows are imported. For an existing installation run the guarded migrate.mjs.
ALTER TABLE users
    DROP CHECK chk_users_role,
    ADD COLUMN age TINYINT UNSIGNED NULL AFTER phone,
    ADD COLUMN gender ENUM('male', 'female') NULL AFTER age,
    MODIFY COLUMN role ENUM('user', 'owner', 'admin') NOT NULL DEFAULT 'user';

ALTER TABLE places
    ADD COLUMN owner_id BIGINT UNSIGNED NULL AFTER place_id,
    ADD COLUMN status ENUM('pending', 'approved', 'rejected') NOT NULL DEFAULT 'pending' AFTER publication_status,
    ADD CONSTRAINT fk_places_owner FOREIGN KEY (owner_id) REFERENCES users (user_id) ON DELETE SET NULL;

ALTER TABLE places
    ADD COLUMN external_id VARCHAR(128) COLLATE utf8mb4_0900_bin NULL AFTER owner_id,
    ADD COLUMN external_rating DECIMAL(3,2) NULL AFTER review_count,
    ADD COLUMN external_review_count INT UNSIGNED NOT NULL DEFAULT 0 AFTER external_rating,
    ADD COLUMN entry_fee_text TEXT NULL AFTER price_level,
    ADD COLUMN estimated_spend_text TEXT NULL AFTER entry_fee_text,
    ADD COLUMN price_notes TEXT NULL AFTER estimated_spend_text,
    ADD UNIQUE KEY uq_places_external_id (external_id),
    ADD CONSTRAINT chk_places_external_rating CHECK (
        (external_rating IS NULL AND external_review_count = 0) OR
        (external_rating IS NOT NULL AND external_rating BETWEEN 1.00 AND 5.00 AND external_review_count > 0)
    ),
    ADD INDEX idx_places_listing (status, publication_status, deleted_at, is_featured, created_at, place_id);
