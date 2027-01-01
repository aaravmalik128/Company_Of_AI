-- Joining two requests into one research, using earlier research again, and the parts of an idea (patents).

-- ---------------------------------------------------------------- 1. one research instead of two

-- People pause while they speak, so one wish can arrive as two messages. The second research takes the place of the
-- first: `instead_of` is stopped, and its_task holds everything that was asked. Both happen together or not at all.
DROP FUNCTION app.start_research(uuid, text, text);
CREATE FUNCTION app.start_research(from_run uuid, its_title text, its_task text, instead_of uuid[] DEFAULT '{}') RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  asked runs;
BEGIN
  SELECT r.* INTO asked FROM runs r JOIN agents a ON a.tenant_id = r.tenant_id AND a.id = r.agent_id
   WHERE r.tenant_id = app.current_tenant() AND r.id = from_run AND r.kind = 'chat' AND r.ended_at IS NULL AND a.role = 'Researcher';
  IF NOT FOUND THEN
    RETURN;
  END IF;
  INSERT INTO runs (tenant_id, agent_id, session_id, kind, title, task, idempotency_key)
  VALUES (asked.tenant_id, asked.agent_id, asked.session_id, 'background', its_title, its_task, 'research:' || asked.id)
  ON CONFLICT (tenant_id, idempotency_key) DO NOTHING;
  -- Only researches of the same chat. The new one is never among them
  UPDATE runs SET stop_requested_at = clock_timestamp(), result = 'Joined with what you asked after it, so one research does both.'
   WHERE tenant_id = asked.tenant_id AND session_id = asked.session_id AND agent_id = asked.agent_id AND kind = 'background'
     AND id = ANY (instead_of) AND idempotency_key <> 'research:' || asked.id AND ended_at IS NULL AND stop_requested_at IS NULL;
END $$;
REVOKE EXECUTE ON FUNCTION app.start_research(uuid, text, text, uuid[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.start_research(uuid, text, text, uuid[]) TO worker_user;

-- ---------------------------------------------------------------- 2. the case file remembers

-- When the page was really opened. A page that is used again keeps the first time, or it would stay fresh for ever.
ALTER TABLE research_pages ADD COLUMN opened_at timestamptz NOT NULL DEFAULT clock_timestamp();
UPDATE research_pages SET opened_at = read_at;
-- What an earlier research read on it and is no longer there, such as an old price. One sentence each
ALTER TABLE research_pages ADD COLUMN gone text[] NOT NULL DEFAULT '{}';
CREATE INDEX ON research_pages (tenant_id, url, opened_at DESC);

-- ---------------------------------------------------------------- 3. patents

-- The short name of the part of the idea this question is about. Empty: it is about something else.
ALTER TABLE research_questions ADD COLUMN part text NOT NULL DEFAULT '';
