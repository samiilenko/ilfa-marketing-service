-- ILFA Patient 360 prototype schema (DuckDB)
-- All patient-level records remain local; do not commit the database file.

CREATE TABLE IF NOT EXISTS patients (
    patient_id VARCHAR PRIMARY KEY,
    identity_key VARCHAR NOT NULL UNIQUE,
    identity_basis VARCHAR NOT NULL DEFAULT 'surname+first_name_provisional',
    surname_raw VARCHAR NOT NULL,
    first_name_raw VARCHAR NOT NULL,
    patronymic_raw VARCHAR,
    phone_raw VARCHAR,
    gender_raw VARCHAR,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id VARCHAR PRIMARY KEY,
    source_visit_number VARCHAR NOT NULL UNIQUE,
    patient_id VARCHAR NOT NULL,
    visit_date DATE NOT NULL,
    gender_raw VARCHAR,
    author_raw VARCHAR,
    comment_raw VARCHAR,
    source_filename VARCHAR NOT NULL,
    source_sha256 VARCHAR NOT NULL,
    imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
);

-- Raw service names are kept unchanged. service_key only normalizes whitespace/case;
-- semantic grouping must be curated separately and is never guessed by this ETL.
CREATE TABLE IF NOT EXISTS service_dictionary (
    service_key VARCHAR PRIMARY KEY,
    first_seen_raw VARCHAR NOT NULL,
    canonical_name VARCHAR,
    service_group VARCHAR,
    service_type VARCHAR,
    treatment_stage VARCHAR,
    control_interval_days INTEGER,
    mapping_status VARCHAR DEFAULT 'unclassified',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS service_lines (
    service_line_id VARCHAR PRIMARY KEY,
    visit_id VARCHAR NOT NULL,
    source_row_number INTEGER NOT NULL,
    service_raw VARCHAR,
    service_key VARCHAR,
    doctor_raw VARCHAR,
    quantity_raw VARCHAR,
    quantity DECIMAL(18, 4),
    price_raw VARCHAR,
    price DECIMAL(18, 4),
    total_raw VARCHAR,
    total DECIMAL(18, 4),
    FOREIGN KEY (visit_id) REFERENCES visits(visit_id),
    FOREIGN KEY (service_key) REFERENCES service_dictionary(service_key),
    UNIQUE (visit_id, source_row_number)
);

CREATE TABLE IF NOT EXISTS data_quality_issues (
    issue_id VARCHAR PRIMARY KEY,
    source_filename VARCHAR NOT NULL,
    source_visit_number VARCHAR,
    source_row_number INTEGER,
    issue_code VARCHAR NOT NULL,
    severity VARCHAR NOT NULL,
    details VARCHAR NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS import_files (
    file_sha256 VARCHAR PRIMARY KEY,
    source_filename VARCHAR NOT NULL,
    source_visit_number VARCHAR,
    status VARCHAR NOT NULL,
    imported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    error_message VARCHAR,
    service_rows_count INTEGER DEFAULT 0,
    issues_count INTEGER DEFAULT 0
);


-- These tables are reserved for later authorized data sources / application workflows.
-- The .xls archive contains no phone numbers or marketing-consent evidence, so ETL does not insert rows here.
CREATE TABLE IF NOT EXISTS patient_consents (
    consent_id VARCHAR PRIMARY KEY,
    patient_id VARCHAR NOT NULL,
    consent_type VARCHAR NOT NULL,
    consent_status VARCHAR NOT NULL,
    source_reference VARCHAR,
    recorded_at TIMESTAMP,
    valid_from DATE,
    valid_to DATE,
    FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
);

CREATE TABLE IF NOT EXISTS contact_log (
    contact_id VARCHAR PRIMARY KEY,
    patient_id VARCHAR NOT NULL,
    channel VARCHAR,
    campaign VARCHAR,
    contact_at TIMESTAMP,
    contact_status VARCHAR,
    response_status VARCHAR,
    recorded_by VARCHAR,
    FOREIGN KEY (patient_id) REFERENCES patients(patient_id)
);
