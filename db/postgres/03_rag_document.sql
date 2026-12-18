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


CREATE INDEX IF NOT EXISTS rag_doc_title_idx ON rag_document(title ASC);
