-- ============================================================================
-- Robert Database Framework v1.0 — canonical per-project SQLite schema
-- Schema version: 1.0.0
-- One database per project (robertdb.sqlite). NO cross-project content.
-- Canonical standard: the framework overview document
-- ============================================================================

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- meta: single-row framework/identity stamp
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS meta (
    key                 TEXT PRIMARY KEY,
    value               TEXT NOT NULL
);
-- Required keys (written by rdb_init.py):
--   schema_version      = '1.0.0'
--   framework_version   = 'Robert Database Framework v1.0'
--   project             = e.g. 'Alpha'
--   project_code        = 3-letter code, e.g. 'PRJ'
--   created_at          = ISO-8601 UTC

-- ---------------------------------------------------------------------------
-- documents: one row per KB document (per-doc folder in Knowledge_Base/)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS documents (
    doc_id              TEXT PRIMARY KEY,          -- KB folder name (verbatim)
    project_code        TEXT NOT NULL,
    pdf_md5             TEXT,                      -- 'NOT_CAPTURED' when unresolvable (never NULL-silent)
    pdf_id              TEXT,                      -- _ledgers PDF_REGISTRY pdf_id when resolved
    source_pdf_path     TEXT,
    kb_path             TEXT NOT NULL,             -- relative to project root
    title               TEXT,
    author              TEXT,
    year                INTEGER,
    pages               INTEGER,
    campaign            TEXT,                      -- e.g. First|Second|Third|Fourth / Wave_NN
    category_raw        TEXT,                      -- category as recorded in source catalog
    doc_quality_score   REAL,                      -- HDARP quality score (0-27 scale, as recorded)
    body_kind           TEXT,                      -- consolidated|range|chunked|none (from DOCUMENT_AUDIT)
    n_tables_reported   INTEGER,                   -- per source catalog
    n_tables_found      INTEGER,                   -- per harvest (discrepancy => quality flag)
    four_type_ok        INTEGER,                   -- 0/1/NULL
    language_profile    TEXT,                      -- en|ru|ru_fr|ru_en|mixed|unknown
    hdarp_status        TEXT,                      -- VERIFIED|COMPLETE|...
    extraction_method   TEXT,                      -- verbatim|analytical_digest|unknown (doc-level)
    process_type        TEXT NOT NULL DEFAULT 'HDARP',  -- HDARP|SPHDARP|Hopper|... (engine that produced the KB)
    ingested_at         TEXT NOT NULL              -- ISO-8601 UTC
);
CREATE INDEX IF NOT EXISTS idx_documents_campaign ON documents(campaign);
CREATE INDEX IF NOT EXISTS idx_documents_category ON documents(category_raw);
CREATE INDEX IF NOT EXISTS idx_documents_md5      ON documents(pdf_md5);

-- ---------------------------------------------------------------------------
-- xtables: one row per extracted table artifact (the core record)
-- table_uid format: '<PJ>-T-NNNNNN' (immutable once assigned; natural key =
-- (doc_id, source_relpath); re-harvest matches natural key + hash, never renumbers)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS xtables (
    table_uid           TEXT PRIMARY KEY,
    doc_id              TEXT NOT NULL REFERENCES documents(doc_id),
    source_relpath      TEXT NOT NULL,             -- CSV path relative to project root
    content_sha256      TEXT,                      -- hash of the source CSV bytes
    campaign            TEXT,
    convention_code     TEXT,                      -- adapter that parsed it (see adapters.py)
    n_rows              INTEGER,                   -- data rows (excl. metadata/header rows)
    n_cols              INTEGER,
    parse_status        TEXT NOT NULL CHECK (parse_status IN
                          ('ok','ragged','empty','marker_no_tables','unparseable')),
    is_marker_file      INTEGER NOT NULL DEFAULT 0,
    -- RISTAT-style dual metadata fields (raw = verbatim as printed):
    title_raw           TEXT,                      -- original language, orthography preserved
    title_translit      TEXT,
    title_en            TEXT,
    page                TEXT,                      -- page ref as captured (string: 'XI', '142', 'pp. 42-43')
    page_basis          TEXT CHECK (page_basis IN
                          ('exact','approx','chunk_derived','not_captured')),
    units               TEXT,
    footnotes           TEXT,                      -- verbatim footnote/source-note text
    table_notes         TEXT,                      -- our notes about the table
    period_coverage     TEXT,                      -- e.g. '1959-1965'
    geography           TEXT,                      -- e.g. 'Examplia total', 'Massachusetts'
    -- Two-axis quality model:
    obs_status          TEXT,                      -- SDMX CL_OBS_STATUS dominant code for the table (A|B|D|E|P|U|I|O|M|L), NULL = not assessed
    transcription_status TEXT CHECK (transcription_status IN
                          ('V','H','L','R','X') OR transcription_status IS NULL),
                                                   -- V verified vs source | H high-conf agent read
                                                   -- L low-conf | R reconstructed | X illegible
    quality_grade       TEXT CHECK (quality_grade IN ('A','B','C','D') OR quality_grade IS NULL),
    confidence_score    REAL,                      -- 0-100, deterministic (rdb_quality.py)
    extraction_method   TEXT,                      -- verbatim|analytical_digest|unknown
    verification_status TEXT NOT NULL DEFAULT 'unverified' CHECK (verification_status IN
                          ('unverified','spot_checked_ok','spot_checked_issue','human_verified')),
    enrichment_tier     TEXT CHECK (enrichment_tier IN ('A','B','C') OR enrichment_tier IS NULL),
    enrichment_status   TEXT NOT NULL DEFAULT 'pending' CHECK (enrichment_status IN
                          ('pending','mechanical_only','enriched','skipped')),
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL,
    UNIQUE (doc_id, source_relpath)
);
CREATE INDEX IF NOT EXISTS idx_xtables_doc        ON xtables(doc_id);
CREATE INDEX IF NOT EXISTS idx_xtables_grade      ON xtables(quality_grade);
CREATE INDEX IF NOT EXISTS idx_xtables_tier       ON xtables(enrichment_tier, enrichment_status);
CREATE INDEX IF NOT EXISTS idx_xtables_parse      ON xtables(parse_status);

-- ---------------------------------------------------------------------------
-- field_provenance: THE HONESTY LAYER.
-- One row per metadata field per table recording HOW we know each value.
-- Every published field renders its basis; 'not_captured' is a first-class value.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS field_provenance (
    table_uid           TEXT NOT NULL REFERENCES xtables(table_uid),
    field_name          TEXT NOT NULL,             -- e.g. 'title_raw','page','units','footnotes'
    basis               TEXT NOT NULL CHECK (basis IN
                          ('mechanical','from_source','agent_inferred','not_captured','unknown')),
    run_id              TEXT,                      -- run that recorded this basis
    detail              TEXT,                      -- e.g. 'metadata row 1 of CSV', 'FULL_TEXT chunk 04 context'
    recorded_at         TEXT NOT NULL,
    PRIMARY KEY (table_uid, field_name)
);
-- Basis upgrade rule (enforced by rdb_merge_patches.py):
--   from_source may NEVER be overwritten by agent_inferred or mechanical.
--   not_captured/unknown may be upgraded by anything.

-- ---------------------------------------------------------------------------
-- columns: one row per column of each parsed table
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS columns (
    table_uid           TEXT NOT NULL REFERENCES xtables(table_uid),
    col_index           INTEGER NOT NULL,
    header_raw          TEXT,
    header_translit     TEXT,
    header_en           TEXT,
    role                TEXT NOT NULL DEFAULT 'unknown' CHECK (role IN
                          ('dimension','measure','metadata_embedded','unknown')),
    units               TEXT,
    dtype_inferred      TEXT,                      -- integer|number|string|year|date|mixed|empty
    basis               TEXT NOT NULL DEFAULT 'mechanical',
    PRIMARY KEY (table_uid, col_index)
);

-- ---------------------------------------------------------------------------
-- taxonomy: hierarchical per-project terms + multi-label assignment
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS taxonomy_terms (
    term_id             TEXT PRIMARY KEY,          -- '<PJ>-X-NNNN'
    project_code        TEXT NOT NULL,
    parent_term_id      TEXT REFERENCES taxonomy_terms(term_id),
    label               TEXT NOT NULL,
    definition          TEXT,
    source              TEXT NOT NULL CHECK (source IN ('seed_catalog','agent_proposed','curated')),
    ratified            INTEGER NOT NULL DEFAULT 0 -- 1 once user ratifies the term list
);
CREATE TABLE IF NOT EXISTS table_taxonomy (
    table_uid           TEXT NOT NULL REFERENCES xtables(table_uid),
    term_id             TEXT NOT NULL REFERENCES taxonomy_terms(term_id),
    basis               TEXT NOT NULL CHECK (basis IN ('rule','catalog_inherited','agent')),
    confidence          REAL,
    PRIMARY KEY (table_uid, term_id)
);

-- ---------------------------------------------------------------------------
-- concordances: researcher-facing families of related tables across documents
-- cluster_id format: '<PJ>-K-NNNN'
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS concordances (
    cluster_id          TEXT PRIMARY KEY,
    label               TEXT NOT NULL,
    description         TEXT,
    kind                TEXT NOT NULL CHECK (kind IN
                          ('year_series_family','panel_family','scenario_family','topical_group')),
    method              TEXT NOT NULL CHECK (method IN ('rule','agent','hybrid','curated')),
    curated_by          TEXT,
    created_at          TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS concordance_members (
    cluster_id          TEXT NOT NULL REFERENCES concordances(cluster_id),
    table_uid           TEXT NOT NULL REFERENCES xtables(table_uid),
    ordering_key        TEXT,                      -- year, DFAST cycle, volume number...
    member_note         TEXT,
    PRIMARY KEY (cluster_id, table_uid)
);
CREATE INDEX IF NOT EXISTS idx_cmembers_table ON concordance_members(table_uid);
CREATE INDEX IF NOT EXISTS idx_ttax_table     ON table_taxonomy(table_uid);

-- ---------------------------------------------------------------------------
-- quality_flags: append-style flag records on tables or documents
-- Vocabulary fixed in robertdb_config.json (flag_vocabulary); audit rejects
-- flags outside the vocabulary.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS quality_flags (
    flag_id             INTEGER PRIMARY KEY AUTOINCREMENT,
    table_uid           TEXT REFERENCES xtables(table_uid),
    doc_id              TEXT REFERENCES documents(doc_id),
    flag_code           TEXT NOT NULL,
    severity            TEXT NOT NULL CHECK (severity IN ('info','warn','error')),
    detail              TEXT,
    run_id              TEXT,
    recorded_at         TEXT NOT NULL,
    CHECK (table_uid IS NOT NULL OR doc_id IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS idx_flags_code  ON quality_flags(flag_code);
CREATE INDEX IF NOT EXISTS idx_flags_table ON quality_flags(table_uid);
CREATE INDEX IF NOT EXISTS idx_flags_doc   ON quality_flags(doc_id);

-- ---------------------------------------------------------------------------
-- entities: imported links from ENTITY_CATALOG.csv (where the project has one)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS entities (
    entity_id           TEXT PRIMARY KEY,
    entity_type         TEXT,                      -- PERSON|ORGANIZATION|REGULATION|...
    entity_name         TEXT NOT NULL,
    frequency           INTEGER,
    document_count      INTEGER
);
CREATE TABLE IF NOT EXISTS doc_entities (
    doc_id              TEXT NOT NULL REFERENCES documents(doc_id),
    entity_id           TEXT NOT NULL REFERENCES entities(entity_id),
    PRIMARY KEY (doc_id, entity_id)
);

-- ---------------------------------------------------------------------------
-- runs: Anu-style run ledger (every stage invocation records itself)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS runs (
    run_id              TEXT PRIMARY KEY,          -- e.g. 'HARVEST_20260611_143000'
    stage               TEXT NOT NULL,             -- init|harvest|enrich_merge|organize|quality|audit|publish
    mode                TEXT,
    script_name         TEXT NOT NULL,
    script_version      TEXT NOT NULL,
    config_hash         TEXT,                      -- sha256 of robertdb_config.json at run time
    started_at          TEXT NOT NULL,
    ended_at            TEXT,
    n_processed         INTEGER,
    n_errors            INTEGER,
    notes               TEXT
);
