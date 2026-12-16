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
);

INSERT INTO organization_account
    (org_name, created_by, updated_by)
VALUES
    ('root', 'root', 'root');

INSERT INTO organization_account
    (org_name, created_by, updated_by)
VALUES
    ('Demo', 'root', 'root');


