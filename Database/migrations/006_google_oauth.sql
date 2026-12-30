-- MySQL 8. Run with dalilak_db selected. Keep all changes in one atomic ALTER.
-- An OIDC subject is opaque and case-sensitive, unlike the email index.
SELECT CONCAT_WS(', ',
    IF(COUNT(IF(column_name='google_id',1,NULL))=0,
       'ADD COLUMN google_id VARCHAR(255) COLLATE utf8mb4_0900_bin NULL', NULL),
    IF(COUNT(IF(column_name='auth_provider',1,NULL))=0,
       'ADD COLUMN auth_provider ENUM(''local'',''google'',''both'') NOT NULL DEFAULT ''local''', NULL),
    IF(MAX(column_name='password_hash' AND is_nullable='NO'),
       'MODIFY COLUMN password_hash VARCHAR(255) NULL', NULL),
    IF(MAX(column_name='profile_image' AND character_maximum_length < 2048),
       'MODIFY COLUMN profile_image VARCHAR(2048) NULL', NULL),
    IF(NOT EXISTS (
        SELECT 1 FROM information_schema.statistics
        WHERE table_schema=DATABASE() AND table_name='users' AND non_unique=0
        GROUP BY index_name
        HAVING COUNT(*)=1 AND MAX(column_name)='google_id' AND MAX(sub_part) IS NULL
    ), 'ADD UNIQUE KEY uq_users_google_id (google_id)', NULL)
) INTO @google_changes
FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='users';

SET @google_sql = IF(@google_changes='', 'DO 0', CONCAT('ALTER TABLE users ', @google_changes));
PREPARE google_migration FROM @google_sql;
EXECUTE google_migration;
DEALLOCATE PREPARE google_migration;
