-- 001_init.sql — schema for "from calls to commitments".
-- Includes David's corrections (7 Dec 2026) before any code was written:
--   * runs: one row per attempt (status, tokens, cost, latency, error); the good one is the committed one
--   * calls: content hash -> same (source, external_id) with different text answers 409
--   * jobs: at most one active job per call + prompt hash + model; attempts grow when the job is CLAIMED
--   * drafts: start_line/end_line instead of a minute; owner can be "other" or "none"; due can be day/range/none
--   * commitments: UNIQUE(draft_id) so two concurrent approvals never create two tasks
-- Idempotency key per layer: upload = (source, external_id) + content_hash; job = call + prompt_hash + model;
-- run = job_id + lease_id; approval = UNIQUE(draft_id).

CREATE TABLE calls (
    id            bigserial PRIMARY KEY,
    source        text        NOT NULL,
    external_id   text        NOT NULL,
    content_hash  text        NOT NULL,                -- sha256 of the normalized transcript text
    title         text        NOT NULL DEFAULT '',
    call_date     date        NOT NULL,                -- the date "el viernes" is resolved against
    timezone      text        NOT NULL,                -- IANA name, e.g. America/Bogota
    speakers      text[]      NOT NULL,                -- closed list passed to the model
    raw_text      text        NOT NULL,
    read_only     boolean     NOT NULL DEFAULT false,  -- preloaded demo calls: visible, not editable
    created_at    timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT calls_source_external_uq UNIQUE (source, external_id)
);

CREATE TABLE utterances (
    call_id        bigint  NOT NULL REFERENCES calls (id) ON DELETE CASCADE,
    line_no        integer NOT NULL CHECK (line_no >= 1),
    start_seconds  integer NOT NULL CHECK (start_seconds >= 0),
    speaker        text    NOT NULL,
    text           text    NOT NULL,
    PRIMARY KEY (call_id, line_no)
);

CREATE TABLE jobs (
    id              bigserial PRIMARY KEY,
    call_id         bigint      NOT NULL REFERENCES calls (id) ON DELETE CASCADE,
    prompt_version  text        NOT NULL,              -- human name, e.g. "v1"
    prompt_hash     text        NOT NULL,              -- hash of prompt + schema + model + params
    model           text        NOT NULL,
    state           text        NOT NULL DEFAULT 'ready'
                    CHECK (state IN ('ready', 'running', 'done', 'dead')),
    run_at          timestamptz NOT NULL DEFAULT now(),
    attempts        integer     NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    max_attempts    integer     NOT NULL DEFAULT 4 CHECK (max_attempts >= 1),
    locked_until    timestamptz,
    lease_id        uuid,
    last_error      text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
-- A double click on "Reprocess" cannot create a second active job for the same work.
CREATE UNIQUE INDEX jobs_one_active_uq ON jobs (call_id, prompt_hash, model)
    WHERE state IN ('ready', 'running');
-- What the claim query scans: ready jobs and running jobs whose lease expired.
CREATE INDEX jobs_claimable_idx ON jobs (run_at) WHERE state IN ('ready', 'running');

CREATE TABLE runs (
    id              bigserial PRIMARY KEY,
    job_id          bigint      NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
    lease_id        uuid        NOT NULL,
    attempt         integer     NOT NULL,
    status          text        NOT NULL
                    CHECK (status IN ('committed', 'failed', 'rejected')),
                    -- committed: drafts saved with a valid lease
                    -- failed:    the attempt errored (timeout, 429, max_tokens, refusal, bad output)
                    -- rejected:  the model answered but the lease had expired (zombie); cost still counted
    model           text        NOT NULL,
    prompt_version  text        NOT NULL,
    prompt_hash     text        NOT NULL,
    input_tokens    integer,
    output_tokens   integer,
    cost_usd        numeric(10, 6),
    latency_ms      integer,
    stop_reason     text,
    error           text,
    raw_output      jsonb,
    created_at      timestamptz NOT NULL DEFAULT now()
);
-- Only one good run per job, whoever wrote it.
CREATE UNIQUE INDEX runs_one_committed_uq ON runs (job_id) WHERE status = 'committed';

CREATE TABLE drafts (
    id               bigserial PRIMARY KEY,
    run_id           bigint   NOT NULL REFERENCES runs (id) ON DELETE CASCADE,
    call_id          bigint   NOT NULL REFERENCES calls (id) ON DELETE CASCADE,
    kind             text     NOT NULL CHECK (kind IN ('commitment', 'discarded')),
    description      text     NOT NULL,
    owner_kind       text     CHECK (owner_kind IN ('speaker', 'other', 'none')),
    owner_name       text,                          -- speaker name, or the name as said for "other"
    due_phrase       text,                          -- what was said, e.g. "el viernes"
    due_kind         text     CHECK (due_kind IN ('day', 'range', 'none')),
    due_start        date,                          -- computed in code (dates.py), never by the model
    due_end          date,
    quote            text     NOT NULL,
    start_line       integer  NOT NULL CHECK (start_line >= 1),
    end_line         integer  NOT NULL CHECK (end_line >= start_line),
    quote_check      text     NOT NULL CHECK (quote_check IN ('exact', 'normalized', 'fuzzy', 'not_found')),
    quote_score      numeric(5, 2),
    flags            text[]   NOT NULL DEFAULT '{}', -- e.g. {fuzzy_quote, ambiguous_owner, vague_date}
    discard_reason   text,
    created_at       timestamptz NOT NULL DEFAULT now(),
    CHECK (kind = 'discarded' OR (owner_kind IS NOT NULL AND due_kind IS NOT NULL))
);
CREATE INDEX drafts_call_idx ON drafts (call_id);

-- The model's original proposal is never edited: corrections live in reviews.
CREATE FUNCTION forbid_draft_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'drafts are immutable: store corrections in reviews';
END;
$$;
CREATE TRIGGER drafts_immutable BEFORE UPDATE ON drafts
    FOR EACH ROW EXECUTE FUNCTION forbid_draft_update();

CREATE TABLE reviews (
    id           bigserial PRIMARY KEY,
    draft_id     bigint      NOT NULL REFERENCES drafts (id) ON DELETE CASCADE,
    decision     text        NOT NULL CHECK (decision IN ('approved', 'rejected')),
    reviewer     text        NOT NULL,
    changes      jsonb       NOT NULL DEFAULT '{}',  -- {"field": {"before": ..., "after": ...}}
    created_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT reviews_draft_uq UNIQUE (draft_id)
);

CREATE TABLE commitments (
    id           bigserial PRIMARY KEY,
    draft_id     bigint      NOT NULL REFERENCES drafts (id) ON DELETE CASCADE,
    review_id    bigint      NOT NULL REFERENCES reviews (id) ON DELETE CASCADE,
    call_id      bigint      NOT NULL REFERENCES calls (id) ON DELETE CASCADE,
    description  text        NOT NULL,
    owner_name   text,
    due_kind     text        NOT NULL CHECK (due_kind IN ('day', 'range', 'none')),
    due_start    date,
    due_end      date,
    status       text        NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done')),
    created_at   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT commitments_draft_uq UNIQUE (draft_id)
);
