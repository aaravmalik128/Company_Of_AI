-- What the Researcher read, and the facts it took out of it. Shapes: shared/research.schema.json.
-- A page and its facts are written together, so a page that is in here is done and never read or paid again.

CREATE TABLE research_pages (
  tenant_id uuid NOT NULL,
  run_id    uuid NOT NULL,
  id        uuid NOT NULL, -- from the step that read it, so the same step twice is one page
  url       text NOT NULL,
  title     text NOT NULL DEFAULT '',
  published text NOT NULL DEFAULT '', -- as the site says it. Often nothing
  text      text NOT NULL,
  copy_of   text NOT NULL DEFAULT '', -- the address of a page with mostly the same words, read before this one
  read_at   timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (tenant_id, run_id, id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES research (tenant_id, run_id) ON DELETE CASCADE
);

CREATE TABLE research_facts (
  tenant_id   uuid NOT NULL,
  run_id      uuid NOT NULL,
  page_id     uuid NOT NULL,
  place       int  NOT NULL, -- 1, 2, 3 on its page
  question_id text NOT NULL,
  fact        text NOT NULL,
  quote       text NOT NULL, -- word for word from the page
  why_not     text NOT NULL DEFAULT '', -- empty: code found the quote and its numbers. Otherwise it is thrown out, and never used
  PRIMARY KEY (tenant_id, run_id, page_id, place),
  FOREIGN KEY (tenant_id, run_id, page_id) REFERENCES research_pages (tenant_id, run_id, id) ON DELETE CASCADE,
  FOREIGN KEY (tenant_id, run_id, question_id) REFERENCES research_questions (tenant_id, run_id, id) ON DELETE CASCADE
);

SELECT app.protect(t::regclass) FROM unnest(ARRAY['research_pages', 'research_facts']) AS t;
GRANT SELECT ON research_pages, research_facts TO app_user, app_privacy;
GRANT SELECT, INSERT ON research_pages, research_facts TO worker_user;
