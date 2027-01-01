-- After every round the Researcher says for each question if the proof is enough. Shape: Verdicts in shared/research.schema.json.

CREATE TABLE research_verdicts (
  tenant_id   uuid NOT NULL,
  run_id      uuid NOT NULL,
  round       int  NOT NULL, -- 1, 2, 3
  question_id text NOT NULL,
  verdict     text NOT NULL CHECK (verdict IN ('enough', 'weak', 'missing', 'contradiction', 'unknown')),
  why         text NOT NULL DEFAULT '',
  look        text NOT NULL DEFAULT '', -- what the next round should look for
  clash       int[] NOT NULL DEFAULT '{}', -- the facts that disagree: 1, 2, 3 in the order they were read
  PRIMARY KEY (tenant_id, run_id, round, question_id),
  FOREIGN KEY (tenant_id, run_id, question_id) REFERENCES research_questions (tenant_id, run_id, id) ON DELETE CASCADE
);
SELECT app.protect('research_verdicts');
GRANT SELECT ON research_verdicts TO app_user, app_privacy;
GRANT SELECT, INSERT ON research_verdicts TO worker_user;

-- The first line of a report goes on its card (0022). A report has links now, and a card shows plain text.
CREATE OR REPLACE FUNCTION app.tell_research_card() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, pg_temp AS $$
BEGIN
  UPDATE cards SET updated_at = now(),
         status = CASE NEW.status WHEN 'done' THEN 'in_progress' ELSE 'blocked' END,
         status_reason = CASE WHEN NEW.status = 'stopped' THEN 'It was stopped.'
                              ELSE regexp_replace(split_part(NEW.result, E'\n', 1), '\s*\[\d+\]\([^)]*\)', '', 'g') END
   WHERE tenant_id = NEW.tenant_id AND id = NEW.card_id AND for_role = 'Researcher' AND status = 'in_progress';
  RETURN NULL;
END $$;
