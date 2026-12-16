--------------------------------------------------
--
-- Table: rag_evaluation_execution
--
DROP TABLE IF EXISTS rag_evaluation_execution CASCADE;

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


