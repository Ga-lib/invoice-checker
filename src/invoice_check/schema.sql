-- Runs at every start. Every statement must be safe to repeat.
CREATE TABLE IF NOT EXISTS users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email text NOT NULL UNIQUE CHECK (email = lower(email)),
    name text NOT NULL,
    role text NOT NULL CHECK (role IN ('viewer', 'reviewer', 'admin')),
    password_hash text,  -- empty for the demo user, who cannot sign in with a password
    active boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash text PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users,
    expires_at timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS login_failures (
    email text NOT NULL,
    at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS login_failures_email ON login_failures (email, at);

CREATE TABLE IF NOT EXISTS checks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    status text NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'reading', 'passed', 'needs_review', 'approved', 'rejected')),
    issues jsonb NOT NULL DEFAULT '[]',
    attempts int NOT NULL DEFAULT 0,
    run_after timestamptz NOT NULL DEFAULT now(),
    locked_until timestamptz,
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
CREATE INDEX IF NOT EXISTS checks_waiting ON checks (run_after)
    WHERE status IN ('queued', 'reading');

CREATE TABLE IF NOT EXISTS documents (
    check_id bigint NOT NULL REFERENCES checks,
    kind text NOT NULL CHECK (kind IN ('order', 'delivery', 'invoice')),
    content bytea NOT NULL,
    request_id text,
    answer jsonb,
    fields jsonb,
    input_tokens int NOT NULL DEFAULT 0,
    output_tokens int NOT NULL DEFAULT 0,
    read_ms int,  -- empty when a saved answer was used
    PRIMARY KEY (check_id, kind)
);
ALTER TABLE documents ADD COLUMN IF NOT EXISTS scanned boolean NOT NULL DEFAULT false;
CREATE INDEX IF NOT EXISTS documents_request ON documents (request_id);

CREATE TABLE IF NOT EXISTS events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    check_id bigint NOT NULL REFERENCES checks,
    user_id bigint REFERENCES users,  -- empty when the system did it
    action text NOT NULL,
    note text NOT NULL DEFAULT '',
    at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS events_check ON events (check_id, id);

ALTER TABLE checks ADD COLUMN IF NOT EXISTS sample boolean NOT NULL DEFAULT false;
UPDATE checks SET sample = true WHERE NOT sample AND id IN (
    SELECT check_id FROM events WHERE action = 'uploaded' AND note = 'Sample invoice'
        AND user_id IS NULL);

-- Who deleted a bill and when. Holds nothing from the bill itself.
CREATE TABLE IF NOT EXISTS deletions (
    check_id bigint PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES users,
    at timestamptz NOT NULL DEFAULT now()
);

-- History can only grow. It goes away only together with its whole bill.
CREATE OR REPLACE FUNCTION refuse_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' AND current_setting('invoice_check.deleting', true) = 'yes' THEN
        RETURN NULL;
    END IF;
    RAISE EXCEPTION 'history cannot be changed';
END $$;
CREATE OR REPLACE TRIGGER events_are_final BEFORE UPDATE OR DELETE OR TRUNCATE ON events
    EXECUTE FUNCTION refuse_change();
