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
);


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


