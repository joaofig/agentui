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
