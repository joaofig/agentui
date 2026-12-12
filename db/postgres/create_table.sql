-- Table: org_account

DROP TABLE IF EXISTS organization_account CASCADE;

CREATE TABLE IF NOT EXISTS organization_account
(
    org_id bigint NOT NULL GENERATED ALWAYS AS IDENTITY ( INCREMENT 1 START 1 MINVALUE 1 MAXVALUE 9223372036854775807 CACHE 1 ),
    org_name character varying(128) COLLATE pg_catalog."default" NOT NULL,

    created_on timestamp with time zone NOT NULL DEFAULT now(),
    created_by character varying(64) COLLATE pg_catalog."default" NOT NULL,
    updated_on timestamp with time zone NOT NULL DEFAULT now(),
    updated_by character varying(64) COLLATE pg_catalog."default" NOT NULL,

    CONSTRAINT org_pkey PRIMARY KEY (org_id)
)

TABLESPACE pg_default;

INSERT INTO organization_account
    (org_name, created_by, updated_by)
VALUES
    ('root', 'root', 'root');

INSERT INTO organization_account
    (org_name, created_by, updated_by)
VALUES
    ('Demo', 'root', 'root');


-- Table: user_account

DROP TABLE IF EXISTS user_account CASCADE;

CREATE TABLE IF NOT EXISTS user_account
(
    user_id bigint NOT NULL GENERATED ALWAYS AS IDENTITY ( INCREMENT 1 START 1 MINVALUE 1 MAXVALUE 9223372036854775807 CACHE 1 ),
    org_id bigint NOT NULL,
    user_name character varying(64) COLLATE pg_catalog."default" NOT NULL,
    pass_hash character varying(64) COLLATE pg_catalog."default" NOT NULL,
    user_role character varying(64) COLLATE pg_catalog."default" NOT NULL,
    change_pass boolean NOT NULL DEFAULT false,

    created_on timestamp with time zone NOT NULL DEFAULT now(),
    created_by character varying(64) COLLATE pg_catalog."default" NOT NULL,
    updated_on timestamp with time zone NOT NULL DEFAULT now(),
    updated_by character varying(64) COLLATE pg_catalog."default" NOT NULL,

    CONSTRAINT user_pkey PRIMARY KEY (user_id),
    CONSTRAINT user_user_name_key UNIQUE (user_name),
    CONSTRAINT org_id_org_account_fkey FOREIGN KEY (org_id)
        REFERENCES organization_account (org_id) MATCH SIMPLE
        ON UPDATE NO ACTION
        ON DELETE NO ACTION
)

TABLESPACE pg_default;


DROP INDEX IF EXISTS index_user_login_pass;

CREATE UNIQUE INDEX IF NOT EXISTS index_user_login_pass
    ON user_account USING btree
    (user_name COLLATE pg_catalog."default" ASC NULLS LAST, pass_hash COLLATE pg_catalog."default" ASC NULLS LAST)
    TABLESPACE pg_default;


-- Use the `hash_password` to generate a password hash for the insert statement below:
-- import hashlib
-- def hash_password(password: str) -> str:
--     return hashlib.sha256(password.encode()).hexdigest()
--
INSERT INTO user_account
    (
     org_id, user_name, pass_hash, user_role, change_pass, created_on, created_by, updated_on, updated_by
    )
VALUES
    (
     1,
     'admin',
     'c1f78a0a51c1bb6b1a3e52b2343f6c1ceed92cf436ab53dc4eebc008182739e8',    -- 'ai-agent'
     'Admin',
     false,
     now(),
     'root',
     now(),
     'root'
    );


--------------------------------------------------
--
-- Table: rag_document
--
DROP TABLE IF EXISTS rag_document CASCADE;

CREATE TABLE IF NOT EXISTS rag_document
(
    rag_doc_id      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    org_id          bigint NOT NULL REFERENCES organization_account(org_id),
    title           character varying(256) NOT NULL,
    description     text,
    file_name       text NOT NULL DEFAULT '',
    content_type    character varying(64) NOT NULL DEFAULT '',
    content         bytea,
    page_count      integer,
    chunk_count     integer,
    language        character varying(32) NOT NULL DEFAULT 'EN',
    status          character varying(32) NOT NULL DEFAULT '⏳',

    created_on timestamp with time zone NOT NULL DEFAULT now(),
    created_by character varying(64) COLLATE pg_catalog."default" NOT NULL,
    updated_on timestamp with time zone NOT NULL DEFAULT now(),
    updated_by character varying(64) COLLATE pg_catalog."default" NOT NULL
);




CREATE EXTENSION IF NOT EXISTS vector;


-- Table: rag_doc_chunk
--
DROP TABLE IF EXISTS rag_doc_chunk;

CREATE TABLE IF NOT EXISTS rag_doc_chunk
(
    rag_chunk_id    bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rag_doc_id      bigint NOT NULL REFERENCES rag_document(rag_doc_id) ON DELETE CASCADE,
    org_id          bigint NOT NULL REFERENCES organization_account(org_id),
    page_ini        integer NOT NULL,
    page_end        integer NOT NULL,
    ordinal         integer NOT NULL,
    content         text NOT NULL DEFAULT '',
    word_count      integer NOT NULL DEFAULT 0,
    embedding       vector(1536) NOT NULL,
    tsv             tsvector GENERATED ALWAYS AS (to_tsvector('simple', content)) STORED,

    created_on      timestamp with time zone NOT NULL DEFAULT now(),
    created_by      character varying(64) COLLATE pg_catalog."default" NOT NULL
);


CREATE INDEX IF NOT EXISTS rag_doc_chunk_org_id_idx ON rag_doc_chunk (org_id);
CREATE INDEX IF NOT EXISTS rag_doc_chunk_rag_doc_id_idx ON rag_doc_chunk (rag_doc_id);
CREATE INDEX IF NOT EXISTS rag_doc_chunk_tsv_idx ON rag_doc_chunk USING HNSW (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS rag_doc_chunk_tsv_idx ON rag_doc_chunk USING gin (tsv);


DROP TABLE IF EXISTS chat_thread CASCADE;

CREATE TABLE IF NOT EXISTS chat_thread
(
    chat_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id     bigint NOT NULL REFERENCES user_account (user_id),
    title       text NOT NULL DEFAULT '',
    content     jsonb,

    created_on timestamp with time zone NOT NULL DEFAULT now(),
    created_by character varying(64) COLLATE pg_catalog."default" NOT NULL default 'admin',
    updated_on timestamp with time zone NOT NULL DEFAULT now(),
    updated_by character varying(64) COLLATE pg_catalog."default" NOT NULL default 'admin'
);

CREATE INDEX IF NOT EXISTS chat_user_updated_idx ON chat_thread (user_id, updated_on DESC);


--------------------------------------------------
--
-- Table: skill
--
DROP TABLE IF EXISTS skill CASCADE;

CREATE TABLE skill (
    skill_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    org_id          bigint NOT NULL REFERENCES organization_account(org_id),
    name            text NOT NULL,
    description     text NOT NULL,    -- tier 1
    instructions    text NOT NULL,   -- tier 2 (SKILL.md body)
    enabled         bool DEFAULT true,
    version         int DEFAULT 1,

    created_on      timestamp with time zone NOT NULL DEFAULT now(),
    created_by      character varying(64) COLLATE pg_catalog."default" NOT NULL default 'admin',
    updated_on      timestamp with time zone NOT NULL DEFAULT now(),
    updated_by      character varying(64) COLLATE pg_catalog."default" NOT NULL default 'admin'
);

CREATE INDEX IF NOT EXISTS skill_org_name_idx ON skill (org_id, name);


DROP TABLE IF EXISTS skill_file CASCADE;

CREATE TABLE skill_file (
    skill_file_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    skill_id        bigint NOT NULL REFERENCES skill(skill_id) ON DELETE CASCADE,
    path            character varying(256) NOT NULL,
    content         bytea NOT NULL,
    mime            text NOT NULL,

    created_on      timestamp with time zone NOT NULL DEFAULT now(),
    created_by      character varying(64) COLLATE pg_catalog."default" NOT NULL default 'admin',
    updated_on      timestamp with time zone NOT NULL DEFAULT now(),
    updated_by      character varying(64) COLLATE pg_catalog."default" NOT NULL default 'admin'
);


CREATE INDEX IF NOT EXISTS skill_file_skill_idx ON skill_file (skill_id, path);


--------------------------------------------------
--
-- Table: rag_evaluation_case
--
CREATE TABLE IF NOT EXISTS rag_evaluation_case
(
    rag_eval_case_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    org_id bigint NOT NULL REFERENCES organization_account(org_id),
    title character varying(256) NOT NULL,
    description text,
    user_input text NOT NULL,
    reference text,
    reference_contexts jsonb,

    created_on timestamp with time zone NOT NULL DEFAULT now(),
    created_by character varying(64) COLLATE pg_catalog."default" NOT NULL,
    updated_on timestamp with time zone NOT NULL DEFAULT now(),
    updated_by character varying(64) COLLATE pg_catalog."default" NOT NULL,

    CONSTRAINT rag_evaluation_case_title_nonblank_check
        CHECK (title ~ '[^[:space:]]'),
    CONSTRAINT rag_evaluation_case_user_input_nonblank_check
        CHECK (user_input ~ '[^[:space:]]'),
    CONSTRAINT rag_evaluation_case_reference_contexts_array_check
        CHECK (
            reference_contexts IS NULL
            OR jsonb_typeof(reference_contexts) = 'array'
        )
);

CREATE INDEX IF NOT EXISTS rag_evaluation_case_org_updated_idx
    ON rag_evaluation_case (org_id, updated_on DESC);


--------------------------------------------------
--
-- Table: rag_evaluation_execution
--
CREATE TABLE IF NOT EXISTS rag_evaluation_execution
(
    rag_eval_execution_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rag_eval_case_id bigint NOT NULL
        REFERENCES rag_evaluation_case(rag_eval_case_id) ON DELETE RESTRICT,
    user_input text NOT NULL,
    reference text,
    reference_contexts jsonb,
    response text,
    retrieved_contexts jsonb,
    retrieval_metadata jsonb,
    configuration jsonb NOT NULL DEFAULT '{}'::jsonb,
    status character varying(32) NOT NULL DEFAULT 'pending',
    error_message text,
    started_on timestamp with time zone,
    finished_on timestamp with time zone,

    created_on timestamp with time zone NOT NULL DEFAULT now(),
    created_by character varying(64) COLLATE pg_catalog."default" NOT NULL,
    updated_on timestamp with time zone NOT NULL DEFAULT now(),
    updated_by character varying(64) COLLATE pg_catalog."default" NOT NULL,

    CONSTRAINT rag_evaluation_execution_user_input_nonblank_check
        CHECK (user_input ~ '[^[:space:]]'),
    CONSTRAINT rag_evaluation_execution_reference_contexts_array_check
        CHECK (
            reference_contexts IS NULL
            OR jsonb_typeof(reference_contexts) = 'array'
        ),
    CONSTRAINT rag_evaluation_execution_retrieved_contexts_array_check
        CHECK (
            retrieved_contexts IS NULL
            OR jsonb_typeof(retrieved_contexts) = 'array'
        ),
    CONSTRAINT rag_evaluation_execution_retrieval_metadata_array_check
        CHECK (
            retrieval_metadata IS NULL
            OR jsonb_typeof(retrieval_metadata) = 'array'
        ),
    CONSTRAINT rag_evaluation_execution_retrieval_metadata_length_check
        CHECK (
            retrieval_metadata IS NULL
            OR CASE
                WHEN jsonb_typeof(retrieval_metadata) <> 'array' THEN false
                WHEN retrieved_contexts IS NULL
                    OR jsonb_typeof(retrieved_contexts) <> 'array' THEN false
                ELSE jsonb_array_length(retrieval_metadata)
                    = jsonb_array_length(retrieved_contexts)
            END
        ),
    CONSTRAINT rag_evaluation_execution_configuration_object_check
        CHECK (jsonb_typeof(configuration) = 'object'),
    CONSTRAINT rag_evaluation_execution_status_check
        CHECK (status IN ('pending', 'running', 'completed', 'failed')),
    CONSTRAINT rag_evaluation_execution_failed_error_check
        CHECK (
            status <> 'failed'
            OR (error_message IS NOT NULL AND error_message ~ '[^[:space:]]')
        )
);

CREATE INDEX IF NOT EXISTS rag_evaluation_execution_case_created_idx
    ON rag_evaluation_execution (rag_eval_case_id, created_on DESC);


--------------------------------------------------
--
-- Table: rag_evaluation_metric
--
CREATE TABLE IF NOT EXISTS rag_evaluation_metric
(
    rag_eval_metric_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    rag_eval_execution_id bigint NOT NULL
        REFERENCES rag_evaluation_execution(rag_eval_execution_id) ON DELETE CASCADE,
    metric_name character varying(128) NOT NULL,
    status character varying(32) NOT NULL,
    numeric_value double precision,
    text_value text,
    details jsonb NOT NULL DEFAULT '{}'::jsonb,
    error_message text,

    created_on timestamp with time zone NOT NULL DEFAULT now(),
    created_by character varying(64) COLLATE pg_catalog."default" NOT NULL,

    CONSTRAINT rag_evaluation_metric_execution_name_key
        UNIQUE (rag_eval_execution_id, metric_name),
    CONSTRAINT rag_evaluation_metric_name_nonblank_check
        CHECK (metric_name ~ '[^[:space:]]'),
    CONSTRAINT rag_evaluation_metric_status_check
        CHECK (status IN ('succeeded', 'failed', 'skipped')),
    CONSTRAINT rag_evaluation_metric_value_check
        CHECK (
            (status = 'succeeded'
                AND (numeric_value IS NOT NULL) <> (text_value IS NOT NULL))
            OR (status IN ('failed', 'skipped')
                AND numeric_value IS NULL
                AND text_value IS NULL)
        ),
    CONSTRAINT rag_evaluation_metric_numeric_value_finite_check
        CHECK (
            numeric_value IS NULL
            OR numeric_value NOT IN (
                'NaN'::double precision,
                'Infinity'::double precision,
                '-Infinity'::double precision
            )
        ),
    CONSTRAINT rag_evaluation_metric_details_object_check
        CHECK (jsonb_typeof(details) = 'object'),
    CONSTRAINT rag_evaluation_metric_failed_error_check
        CHECK (
            status <> 'failed'
            OR (error_message IS NOT NULL AND error_message ~ '[^[:space:]]')
        )
);

CREATE INDEX IF NOT EXISTS rag_evaluation_metric_name_idx
    ON rag_evaluation_metric (metric_name);
