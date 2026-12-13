CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE TABLE users (
    id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL
);

CREATE TABLE notes (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    status text NOT NULL,
    audio_key text NOT NULL,
    audio_mime text NOT NULL,
    transcript_raw text,
    body text NOT NULL DEFAULT '',
    language text,
    transcript_model text,
    error text,
    lock_token uuid,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    search_ru tsvector GENERATED ALWAYS AS (to_tsvector('russian', coalesce(body, ''))) STORED,
    search_en tsvector GENERATED ALWAYS AS (to_tsvector('english', coalesce(body, ''))) STORED,
    CONSTRAINT notes_status_chk CHECK (status IN ('queued', 'processing', 'ready', 'failed'))
);

CREATE INDEX notes_user_created_idx ON notes (user_id, created_at DESC, id DESC);

CREATE INDEX notes_queue_idx ON notes (created_at) WHERE status IN ('queued', 'processing');

CREATE INDEX notes_search_ru_idx ON notes USING gin (search_ru);

CREATE INDEX notes_search_en_idx ON notes USING gin (search_en);

CREATE INDEX notes_body_trgm_idx ON notes USING gin (body gin_trgm_ops);

CREATE TABLE conversations (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    title text NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
);

CREATE INDEX conversations_user_updated_idx ON conversations (user_id, updated_at DESC);

CREATE TABLE messages (
    id uuid PRIMARY KEY,
    conversation_id uuid NOT NULL REFERENCES conversations (id) ON DELETE CASCADE,
    role text NOT NULL,
    content text NOT NULL,
    citations jsonb NOT NULL DEFAULT CAST('[]' AS jsonb),
    created_at timestamptz NOT NULL,
    CONSTRAINT messages_role_chk CHECK (role IN ('user', 'assistant'))
);

CREATE INDEX messages_conversation_created_idx ON messages (conversation_id, created_at);
