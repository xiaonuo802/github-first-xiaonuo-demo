-- Food Knowledge Graph — MVP Schema (SQLite)
-- 设计原则：标准类 / 实例 / 证据 / 版本 / 信任信号分层；每条三元组必带 evidence_id。

PRAGMA foreign_keys = ON;

-- L0 标准层：从 FoodOn OWL 抽取的分类骨架
CREATE TABLE IF NOT EXISTS foodon_class (
    foodon_id   TEXT PRIMARY KEY,          -- 例如 FOODON_00002473
    label       TEXT NOT NULL,             -- 英文标准标签
    definition  TEXT,
    parents_json TEXT NOT NULL DEFAULT '[]',
    synonyms_json TEXT NOT NULL DEFAULT '[]',
    iri         TEXT,
    in_subset   INTEGER NOT NULL DEFAULT 0 -- 常用食品子集标记
);

-- L1 实例层：食物、配料、营养素、化学成分、菜谱、指南
CREATE TABLE IF NOT EXISTS entity (
    entity_id   TEXT PRIMARY KEY,
    kind        TEXT NOT NULL CHECK(kind IN ('Food','Ingredient','Nutrient','Chemical','Dish','Guideline','FoodOnClass')),
    name        TEXT NOT NULL,
    name_zh     TEXT,
    foodon_id   TEXT REFERENCES foodon_class(foodon_id),
    chebi_id    TEXT,
    fdc_id      TEXT,
    aliases_json TEXT NOT NULL DEFAULT '[]',
    source      TEXT NOT NULL DEFAULT 'manual',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 版本化的指南/法规条款
CREATE TABLE IF NOT EXISTS guideline (
    guideline_id TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    version      TEXT NOT NULL,
    issuer       TEXT,
    effective_from TEXT,
    effective_to   TEXT,
    source_url   TEXT,
    checksum     TEXT,
    note         TEXT
);

-- 证据出处：每条三元组都必须指向一条证据
CREATE TABLE IF NOT EXISTS evidence (
    evidence_id   TEXT PRIMARY KEY,
    source_type   TEXT NOT NULL CHECK(source_type IN ('ontology','dataset','literature','guideline','demo_synthetic','manual')),
    source_name   TEXT NOT NULL,
    citation      TEXT,
    url           TEXT,
    checksum      TEXT,
    trust_tier    INTEGER NOT NULL DEFAULT 3 CHECK(trust_tier BETWEEN 1 AND 5), -- 1 最高，5 最低
    guideline_id  TEXT REFERENCES guideline(guideline_id),
    version       TEXT,
    effective_from TEXT,
    effective_to   TEXT,
    note          TEXT
);

-- 事实三元组（全部带证据与版本）
CREATE TABLE IF NOT EXISTS triplet (
    triplet_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    subject_id  TEXT NOT NULL REFERENCES entity(entity_id),
    predicate   TEXT NOT NULL CHECK(predicate IN ('is_a','part_of','contains_nutrient','contains_chemical','derived_from','associated_with','governed_by')),
    object_id   TEXT,                       -- 指向 entity.entity_id
    object_value TEXT,                      -- 字面量（如 "12.5 g/100g"）
    unit        TEXT,
    amount      REAL,
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
    version     TEXT,
    trust_score REAL NOT NULL DEFAULT 0.0,  -- 由 trust_signal 写入
    ambiguous   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(subject_id, predicate, object_id, object_value, evidence_id)
);

-- 歧义抽取隔离区（不污染主图）
CREATE TABLE IF NOT EXISTS ambiguous_observation (
    obs_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    raw_subject TEXT NOT NULL,
    raw_object  TEXT NOT NULL,
    predicate   TEXT,
    evidence_id TEXT REFERENCES evidence(evidence_id),
    reason      TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- 信任信号（仿 FoodAtlas TrustBase，独立于图重建）
CREATE TABLE IF NOT EXISTS trust_signal (
    signal_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
    score       REAL NOT NULL CHECK(score BETWEEN 0 AND 1),
    judge       TEXT NOT NULL,
    reason      TEXT,
    judged_at   TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(evidence_id, judge)
);

-- 流水线审计
CREATE TABLE IF NOT EXISTS ingest_log (
    run_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    stage       TEXT NOT NULL,
    source      TEXT NOT NULL,
    row_count   INTEGER NOT NULL,
    note        TEXT,
    at          TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_foodon_label ON foodon_class(label);
CREATE INDEX IF NOT EXISTS idx_entity_name_zh ON entity(name_zh);
CREATE INDEX IF NOT EXISTS idx_entity_foodon ON entity(foodon_id);
CREATE INDEX IF NOT EXISTS idx_triplet_subject ON triplet(subject_id);
CREATE INDEX IF NOT EXISTS idx_triplet_object ON triplet(object_id);
CREATE INDEX IF NOT EXISTS idx_triplet_pred ON triplet(predicate);
CREATE INDEX IF NOT EXISTS idx_triplet_evidence ON triplet(evidence_id);
CREATE INDEX IF NOT EXISTS idx_evidence_version ON evidence(version);
