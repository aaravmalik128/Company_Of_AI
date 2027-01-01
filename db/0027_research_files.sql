-- A research as a file in the Vault: PDF, Word, Markdown or text. Only when the founder asks for one.
-- The Vault keeps the report as text, whatever the kind of file. The web app makes the PDF or the Word file from it when it is
-- opened (client/src/modules/vault/make.ts), so no model writes it a second time and the text can't change on the way.

ALTER TABLE vault_files DROP CONSTRAINT vault_files_name_check;
ALTER TABLE vault_files ADD CONSTRAINT vault_files_name_check CHECK (name ~ '^[a-z0-9][a-z0-9-]{0,60}\.(md|txt|pdf|docx)$');

-- The research it came from. Deleting the chat keeps the file.
ALTER TABLE vault_files ADD COLUMN run_id uuid;
ALTER TABLE vault_files ADD FOREIGN KEY (tenant_id, run_id) REFERENCES runs (tenant_id, id) ON DELETE SET NULL (run_id);
CREATE INDEX ON vault_files (tenant_id, run_id);

-- What the founder wants the result as. Saved by the trigger below, the moment the research is done.
ALTER TABLE runs ADD COLUMN save_as text CHECK (save_as IN ('md', 'txt', 'pdf', 'docx'));

-- The file of one finished research. Doing it twice gives the same file. Returns its name.
CREATE FUNCTION app.file_research(its_run runs, kind text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  its_owner uuid;
  base text;
  found_name text;
  n int := 1;
BEGIN
  SELECT user_id INTO its_owner FROM sessions WHERE tenant_id = its_run.tenant_id AND id = its_run.session_id;
  IF its_owner IS NULL OR its_run.result = '' THEN
    RETURN NULL;
  END IF;
  PERFORM pg_advisory_xact_lock(hashtextextended(its_owner::text, 27)); -- two at once must not choose the same name
  SELECT name INTO found_name FROM vault_files
   WHERE tenant_id = its_run.tenant_id AND user_id = its_owner AND run_id = its_run.id AND name LIKE '%.' || kind;
  IF FOUND THEN
    RETURN found_name;
  END IF;
  base := trim(BOTH '-' FROM left(trim(BOTH '-' FROM regexp_replace(lower(its_run.title), '[^a-z0-9]+', '-', 'g')), 50));
  base := coalesce(nullif(base, ''), 'research'); -- a title in another script
  found_name := base || '.' || kind;
  WHILE EXISTS (SELECT 1 FROM vault_files WHERE tenant_id = its_run.tenant_id AND user_id = its_owner AND name = found_name) LOOP
    n := n + 1;
    found_name := base || '-' || n || '.' || kind;
  END LOOP;
  INSERT INTO vault_files (tenant_id, user_id, name, content, run_id)
  VALUES (its_run.tenant_id, its_owner, found_name, left('# ' || its_run.title || E'\n\n' || its_run.result, 200000), its_run.id);
  RETURN found_name;
END $$;
REVOKE EXECUTE ON FUNCTION app.file_research(runs, text) FROM PUBLIC;

CREATE FUNCTION app.file_when_done() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  PERFORM app.file_research(NEW, NEW.save_as);
  RETURN NULL;
END $$;
REVOKE EXECUTE ON FUNCTION app.file_when_done() FROM PUBLIC;
CREATE TRIGGER file_when_done AFTER UPDATE OF status ON runs FOR EACH ROW
  WHEN (NEW.status = 'done' AND OLD.status <> 'done' AND NEW.kind = 'background' AND NEW.save_as IS NOT NULL)
  EXECUTE FUNCTION app.file_when_done();

-- As in 0026, and now with the kind of file. Joined with an earlier one: what was wanted there still counts.
DROP FUNCTION app.start_research(uuid, text, text, uuid[]);
CREATE FUNCTION app.start_research(from_run uuid, its_title text, its_task text, instead_of uuid[] DEFAULT '{}', its_file text DEFAULT NULL) RETURNS void
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  asked runs;
BEGIN
  SELECT r.* INTO asked FROM runs r JOIN agents a ON a.tenant_id = r.tenant_id AND a.id = r.agent_id
   WHERE r.tenant_id = app.current_tenant() AND r.id = from_run AND r.kind = 'chat' AND r.ended_at IS NULL AND a.role = 'Researcher';
  IF NOT FOUND THEN
    RETURN;
  END IF;
  INSERT INTO runs (tenant_id, agent_id, session_id, kind, title, task, idempotency_key, save_as)
  VALUES (asked.tenant_id, asked.agent_id, asked.session_id, 'background', its_title, its_task, 'research:' || asked.id,
          coalesce(its_file, (SELECT r.save_as FROM runs r WHERE r.tenant_id = asked.tenant_id AND r.session_id = asked.session_id
                                 AND r.id = ANY (instead_of) AND r.save_as IS NOT NULL ORDER BY r.created_at DESC LIMIT 1)))
  ON CONFLICT (tenant_id, idempotency_key) DO NOTHING;
  -- Only researches of the same chat. The new one is never among them
  UPDATE runs SET stop_requested_at = clock_timestamp(), result = 'Joined with what you asked after it, so one research does both.'
   WHERE tenant_id = asked.tenant_id AND session_id = asked.session_id AND agent_id = asked.agent_id AND kind = 'background'
     AND id = ANY (instead_of) AND idempotency_key <> 'research:' || asked.id AND ended_at IS NULL AND stop_requested_at IS NULL;
END $$;
REVOKE EXECUTE ON FUNCTION app.start_research(uuid, text, text, uuid[], text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.start_research(uuid, text, text, uuid[], text) TO worker_user;

-- "Save it as a PDF", said after the research was asked for. The newest one of this chat is meant. Done: its file is made now, and its
-- name comes back. Still going: it is made at the end, and the answer is 'later'. NULL: there is none.
CREATE FUNCTION app.save_research(from_run uuid, kind text) RETURNS text
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
DECLARE
  meant runs;
BEGIN
  SELECT b.* INTO meant FROM runs r
    JOIN agents a ON a.tenant_id = r.tenant_id AND a.id = r.agent_id AND a.role = 'Researcher'
    JOIN runs b ON b.tenant_id = r.tenant_id AND b.session_id = r.session_id AND b.agent_id = r.agent_id AND b.kind = 'background'
   WHERE r.tenant_id = app.current_tenant() AND r.id = from_run AND r.kind = 'chat'
     AND b.created_at <= r.created_at AND b.stop_requested_at IS NULL AND b.status NOT IN ('failed', 'stopped')
   ORDER BY b.created_at DESC LIMIT 1 FOR UPDATE OF b;
  IF NOT FOUND THEN
    RETURN NULL;
  ELSIF meant.status = 'done' THEN
    RETURN app.file_research(meant, kind);
  END IF;
  UPDATE runs SET save_as = kind WHERE tenant_id = meant.tenant_id AND id = meant.id;
  RETURN 'later';
END $$;
REVOKE EXECUTE ON FUNCTION app.save_research(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.save_research(uuid, text) TO worker_user;
