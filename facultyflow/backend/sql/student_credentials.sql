-- ============================================================================
-- Student Credentials Management (Proof-of-Concept) Schema DDL
-- Revision: 4f8c2a1d9e03 (down_revision: 0d9a4d8e2bc1)
-- Compatibility: ANSI SQL / PostgreSQL / SQLite
--
-- Organizes student credential documents (aadhaar, photos, documents) into
-- per-student folders covering USNs 066 through 137 (e.g. 3BR25AI066..3BR25AI137).
-- Core tables (users, students) are NOT modified; these tables are additive.
-- ============================================================================

-- 1. Per-student credential folder metadata
CREATE TABLE IF NOT EXISTS student_credential_folders (
    folder_id     INTEGER PRIMARY KEY,                          -- Surrogate primary key (auto-increment in SQLite; use SERIAL/IDENTITY if creating manually on PG)
    usn           VARCHAR(30) NOT NULL UNIQUE,                  -- Canonical uppercase USN (e.g. 3BR25AI066)
    roll_number   VARCHAR(10) NOT NULL,                         -- 3-digit roll suffix ('066'..'137')
    display_name  VARCHAR(100),                                 -- Optional cached display name
    student_id    INTEGER REFERENCES students(student_id) ON DELETE SET NULL, -- Optional link to students.student_id
    created_at    TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at    TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS ix_student_credential_folders_usn
    ON student_credential_folders (usn);

CREATE INDEX IF NOT EXISTS ix_student_credential_folders_roll_number
    ON student_credential_folders (roll_number);

CREATE INDEX IF NOT EXISTS ix_student_credential_folders_student_id
    ON student_credential_folders (student_id);

-- 2. Individual student credential document records
CREATE TABLE IF NOT EXISTS student_credentials (
    credential_id     INTEGER PRIMARY KEY,                      -- Surrogate primary key
    folder_id         INTEGER REFERENCES student_credential_folders(folder_id) ON DELETE CASCADE,
    usn               VARCHAR(30) NOT NULL,                     -- Canonical uppercase USN
    student_id        INTEGER REFERENCES students(student_id) ON DELETE SET NULL,
    category          VARCHAR(20) NOT NULL,                     -- 'aadhaar' | 'photos' | 'documents'
    original_filename VARCHAR(255) NOT NULL,                    -- Client-supplied filename (sanitized for display/headers)
    stored_filename   VARCHAR(255) NOT NULL,                    -- Server UUID-prefixed safe filename on disk
    file_path         VARCHAR(500) NOT NULL UNIQUE,             -- Relative POSIX path: <usn>/<category>/<stored_filename>
    file_type         VARCHAR(120) NOT NULL,                    -- Verified MIME type (e.g. application/pdf, image/jpeg)
    file_ext          VARCHAR(20) NOT NULL,                     -- Lowercase extension (e.g. .pdf, .jpg)
    file_size         INTEGER NOT NULL,                         -- File size in bytes
    sha256            VARCHAR(64) NOT NULL,                     -- Hex SHA-256 content digest
    label             VARCHAR(160),                             -- Optional user-supplied document label
    uploaded_by_id    INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    uploaded_by_name  VARCHAR(100) NOT NULL,                    -- Snapshot of uploader name
    uploaded_by_role  VARCHAR(20) NOT NULL,                     -- Snapshot of uploader role (admin | hod | faculty)
    uploaded_at       TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at        TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_by_id     INTEGER REFERENCES users(user_id) ON DELETE SET NULL,
    updated_by_name   VARCHAR(100)
);

CREATE INDEX IF NOT EXISTS ix_student_credentials_folder_id
    ON student_credentials (folder_id);

CREATE INDEX IF NOT EXISTS ix_student_credentials_usn
    ON student_credentials (usn);

CREATE INDEX IF NOT EXISTS ix_student_credentials_student_id
    ON student_credentials (student_id);

CREATE INDEX IF NOT EXISTS ix_student_credentials_category
    ON student_credentials (category);

CREATE INDEX IF NOT EXISTS ix_student_credentials_usn_category
    ON student_credentials (usn, category);
