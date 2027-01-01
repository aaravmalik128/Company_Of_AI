-- The case file of a research, and the two ways one starts: the founder asks the Researcher, or a card waits for it.
-- Shapes: shared/research.schema.json. Who writes them: agent/agents/researcher/.

-- ---------------------------------------------------------------- 1. the case file

-- What a research is about. One per run.
CREATE TABLE research (
  tenant_id   uuid NOT NULL,
  run_id      uuid NOT NULL,
  depth       text NOT NULL CHECK (depth IN ('neutral', 'deep')),
  goal        text NOT NULL,
  decision    text NOT NULL DEFAULT '', -- what the founder will decide with it
  kinds       text[] NOT NULL DEFAULT '{}', -- pricing, website, patents, comparison, general
  assumptions text[] NOT NULL DEFAULT '{}',
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, run_id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE CASCADE
);

CREATE TABLE research_questions (
  tenant_id  uuid NOT NULL,
  run_id     uuid NOT NULL,
  id         text NOT NULL CHECK (id ~ '^[A-Z]+[0-9]+$'), -- A1, A2, B1: the letter is the track
  track      text NOT NULL,
  question   text NOT NULL CHECK (length(question) BETWEEN 1 AND 1000),
  why        text NOT NULL DEFAULT '',
  important  boolean NOT NULL DEFAULT false,
  waits_for  text[] NOT NULL DEFAULT '{}', -- ids that have to be answered first
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, run_id, id),
  FOREIGN KEY (tenant_id, run_id) REFERENCES research (tenant_id, run_id) ON DELETE CASCADE
);

SELECT app.protect(t::regclass) FROM unnest(ARRAY['research', 'research_questions']) AS t;
GRANT SELECT ON research, research_questions TO app_user, app_privacy;
GRANT SELECT, INSERT ON research, research_questions TO worker_user;

-- ---------------------------------------------------------------- 2. starting one from the chat

-- The worker may not make runs (0011). This is the one exception, and it can do only this: one research, for the
-- Researcher, in the chat of a message that is being answered right now. A second call for the same message does nothing.
CREATE FUNCTION app.start_research(from_run uuid, its_title text, its_task text) RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
  INSERT INTO runs (tenant_id, agent_id, session_id, kind, title, task, idempotency_key)
  SELECT r.tenant_id, r.agent_id, r.session_id, 'background', its_title, its_task, 'research:' || r.id
    FROM runs r JOIN agents a ON a.tenant_id = r.tenant_id AND a.id = r.agent_id
   WHERE r.tenant_id = app.current_tenant() AND r.id = from_run AND r.kind = 'chat' AND r.ended_at IS NULL AND a.role = 'Researcher'
  ON CONFLICT (tenant_id, idempotency_key) DO NOTHING
$$;
REVOKE EXECUTE ON FUNCTION app.start_research(uuid, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.start_research(uuid, text, text) TO worker_user;

-- ---------------------------------------------------------------- 3. starting one from the whiteboard

-- The dispatcher looks for cards of every company, and sees only which ones wait for a Researcher.
GRANT SELECT (tenant_id, id, status, owner_id, for_role, created_at) ON cards TO app_dispatch;
CREATE POLICY dispatch_sees_research ON cards FOR SELECT TO app_dispatch
  USING (status = 'ready' AND owner_id IS NULL AND for_role = 'Researcher');
CREATE INDEX research_to_take ON cards (created_at) WHERE status = 'ready' AND owner_id IS NULL AND for_role = 'Researcher';

-- Gives one waiting card to the Researcher and starts the run. The lock makes two workers never take the same one.
-- It stays on the board while all agents are paused, the Researcher is laid off, or another card has to be done first.
CREATE FUNCTION app.take_research_card(card uuid) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  c cards;
  who agents;
BEGIN
  SELECT * INTO c FROM cards WHERE tenant_id = app.current_tenant() AND id = card
     AND status = 'ready' AND owner_id IS NULL AND for_role = 'Researcher' FOR UPDATE SKIP LOCKED;
  IF NOT FOUND
     OR EXISTS (SELECT FROM company_settings s WHERE s.tenant_id = c.tenant_id AND s.settings ->> 'paused' = 'true')
     OR EXISTS (SELECT FROM card_dependencies d JOIN cards b ON b.tenant_id = d.tenant_id AND b.id = d.depends_on
                 WHERE d.tenant_id = c.tenant_id AND d.card_id = c.id AND b.status <> 'done') THEN
    RETURN;
  END IF;
  -- An agent has a row only once the founder changed it or talked to it (client/src/modules/office/agents.ts)
  INSERT INTO agents (tenant_id, slug, name, role) VALUES (c.tenant_id, 'karan', 'Karan', 'Researcher')
  ON CONFLICT (tenant_id, slug) DO NOTHING;
  SELECT * INTO who FROM agents WHERE tenant_id = c.tenant_id AND slug = 'karan';
  IF who.revoked_at IS NOT NULL THEN
    RETURN;
  END IF;

  UPDATE cards SET status = 'in_progress', owner_id = who.id, updated_at = now() WHERE tenant_id = c.tenant_id AND id = c.id;
  INSERT INTO card_events (tenant_id, card_id, agent_id, kind, text, idempotency_key)
  VALUES (c.tenant_id, c.id, who.id, 'status', 'in progress', 'research:' || c.id);
  INSERT INTO runs (tenant_id, agent_id, card_id, kind, title, task, idempotency_key)
  VALUES (c.tenant_id, who.id, c.id, 'background', c.title,
          concat_ws(E'\n\n', c.title, nullif(c.brief, ''),
                    (SELECT E'Done when:\n' || string_agg('- ' || (d ->> 'text'), E'\n') FROM jsonb_array_elements(c.done_when) d)),
          'card:' || c.id);
END $$;
REVOKE EXECUTE ON FUNCTION app.take_research_card(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.take_research_card(uuid) TO worker_user;

-- When its run ends, the card says so. A run that went well never makes a card done: nobody has checked its points.
CREATE FUNCTION app.tell_research_card() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE cards SET updated_at = now(),
         status = CASE NEW.status WHEN 'done' THEN 'in_progress' ELSE 'blocked' END,
         status_reason = CASE WHEN NEW.status = 'stopped' THEN 'It was stopped.' ELSE split_part(NEW.result, E'\n', 1) END
   WHERE tenant_id = NEW.tenant_id AND id = NEW.card_id AND for_role = 'Researcher' AND status = 'in_progress';
  RETURN NULL;
END $$;
CREATE TRIGGER tell_research_card AFTER UPDATE ON runs FOR EACH ROW
  WHEN (OLD.ended_at IS NULL AND NEW.ended_at IS NOT NULL AND NEW.card_id IS NOT NULL) EXECUTE FUNCTION app.tell_research_card();
