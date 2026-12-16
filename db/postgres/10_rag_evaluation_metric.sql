--------------------------------------------------
--
-- Table: rag_evaluation_metric
--
DROP TABLE IF EXISTS rag_evaluation_metric CASCADE;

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
