-- Table: rag_evaluation_case
--
DROP TABLE IF EXISTS rag_evaluation_case CASCADE;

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


