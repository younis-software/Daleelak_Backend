ALTER TABLE owner_applications
    ADD COLUMN business_name VARCHAR(255) NULL AFTER phone,
    MODIFY COLUMN business_description VARCHAR(350) NULL,
    ADD CONSTRAINT chk_owner_identity CHECK (
        (business_name IS NOT NULL AND CHAR_LENGTH(TRIM(business_name)) BETWEEN 2 AND 255)
        OR (business_name IS NULL AND business_description IS NOT NULL)
    );
