-- Document knowledge base: bases, documents, chunks with pgvector

-- Knowledge bases (public or per-user)
CREATE TABLE IF NOT EXISTS knowledge_base (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    name        TEXT NOT NULL,
    description TEXT,
    owner_id    TEXT REFERENCES user_profile(user_id) ON DELETE SET NULL,
    is_public   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_base_owner ON knowledge_base(owner_id);
CREATE INDEX IF NOT EXISTS idx_base_public ON knowledge_base(is_public) WHERE is_public = TRUE;

-- Documents within a knowledge base
CREATE TABLE IF NOT EXISTS knowledge_document (
    id            UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    filename      TEXT NOT NULL,
    base_id       UUID NOT NULL REFERENCES knowledge_base(id) ON DELETE CASCADE,
    file_type     TEXT,
    file_size     BIGINT,
    status        TEXT NOT NULL DEFAULT 'pending',
    chunk_count   INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    uploaded_by   TEXT REFERENCES user_profile(user_id) ON DELETE SET NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_doc_base ON knowledge_document(base_id);
CREATE INDEX IF NOT EXISTS idx_doc_status ON knowledge_document(status);

-- Chunks with vector embeddings and full-text search
CREATE TABLE IF NOT EXISTS knowledge_chunk (
    id          UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    document_id UUID NOT NULL REFERENCES knowledge_document(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    content     TEXT NOT NULL,
    metadata    JSONB DEFAULT '{}',
    token_count INTEGER,
    embedding   vector(768),
    tsv         tsvector,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_chunk_document ON knowledge_chunk(document_id);
CREATE INDEX IF NOT EXISTS idx_chunk_embedding ON knowledge_chunk
    USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100);
CREATE INDEX IF NOT EXISTS idx_chunk_tsv ON knowledge_chunk USING gin(tsv);

-- Auto-maintain tsvector column
CREATE OR REPLACE FUNCTION knowledge_chunk_tsv_trigger() RETURNS trigger AS $$
BEGIN
    NEW.tsv := to_tsvector('simple', NEW.content);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_chunk_tsv
    BEFORE INSERT OR UPDATE OF content ON knowledge_chunk
    FOR EACH ROW EXECUTE FUNCTION knowledge_chunk_tsv_trigger();
