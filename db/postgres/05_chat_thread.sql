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


