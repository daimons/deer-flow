-- migrations/001_multi_user.sql
-- Multi-user support: user profiles, per-user memory with pgvector, token usage tracking

CREATE EXTENSION IF NOT EXISTS "vector";
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- Business extension for better-auth users
CREATE TABLE IF NOT EXISTS user_profile (
    user_id       TEXT PRIMARY KEY,
    role          TEXT NOT NULL DEFAULT 'user',
    display_name  TEXT,
    quota_daily   INT DEFAULT 100000,
    quota_monthly INT DEFAULT 3000000,
    is_active     BOOLEAN DEFAULT TRUE,
    created_at    TIMESTAMPTZ DEFAULT NOW(),
    updated_at    TIMESTAMPTZ DEFAULT NOW()
);

-- Per-user structured memory context
CREATE TABLE IF NOT EXISTS user_memory_context (
    user_id          TEXT PRIMARY KEY REFERENCES user_profile(user_id) ON DELETE CASCADE,
    version          TEXT DEFAULT '1.0',
    work_context     JSONB DEFAULT '{}',
    personal_context JSONB DEFAULT '{}',
    top_of_mind      JSONB DEFAULT '{}',
    recent_months    JSONB DEFAULT '{}',
    earlier_context  JSONB DEFAULT '{}',
    long_term_bg     JSONB DEFAULT '{}',
    updated_at       TIMESTAMPTZ DEFAULT NOW()
);

-- Per-user facts with vector embedding (Google text-embedding-004: 768 dims)
CREATE TABLE IF NOT EXISTS user_memory_fact (
    id            TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES user_profile(user_id) ON DELETE CASCADE,
    content       TEXT NOT NULL,
    category      TEXT NOT NULL,
    confidence    FLOAT NOT NULL DEFAULT 0.7,
    embedding     vector(768),
    source        TEXT,
    created_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_fact_user ON user_memory_fact(user_id);
CREATE INDEX IF NOT EXISTS idx_fact_embedding ON user_memory_fact
    USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);

-- Per-user token usage tracking
CREATE TABLE IF NOT EXISTS token_usage (
    id            BIGSERIAL PRIMARY KEY,
    user_id       TEXT NOT NULL REFERENCES user_profile(user_id) ON DELETE CASCADE,
    thread_id     TEXT,
    model_name    TEXT NOT NULL,
    input_tokens  INT DEFAULT 0,
    output_tokens INT DEFAULT 0,
    total_tokens  INT DEFAULT 0,
    created_at    TIMESTAMPTZ DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_usage_user_date ON token_usage(user_id, created_at);
