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


