-- A card that is done leaves the whiteboard and stays here: nothing is moved or deleted.
-- 1. When a card got its status. Of a done card that is when it was finished, and nobody can set it by hand.
-- 2. Whether the founder has looked at it since it was done: the blue badge counts the ones not seen yet.
-- 3. How many tasks were done and added in a period. Counted here, because models count badly, and because the
--    worker and the voice server must say the same.

ALTER TABLE cards ADD COLUMN status_at timestamptz NOT NULL DEFAULT now(), ADD COLUMN seen_at timestamptz;
UPDATE cards SET status_at = coalesce(delivered_at, updated_at);

CREATE FUNCTION app.card_status_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  NEW.status_at := now();
  NEW.seen_at := NULL;
  RETURN NEW;
END $$;
CREATE TRIGGER card_status_at BEFORE UPDATE ON cards FOR EACH ROW
  WHEN (NEW.status IS DISTINCT FROM OLD.status) EXECUTE FUNCTION app.card_status_at();

CREATE INDEX ON cards (tenant_id, status_at DESC) WHERE status = 'done';
GRANT UPDATE (seen_at) ON cards TO app_user;
GRANT SELECT (status_at) ON cards TO worker_user;

-- `at`: the moment of the question. Days and weeks (from Monday) are those of the founder's time zone.
CREATE FUNCTION app.tasks_by_period(at timestamptz, zone text)
RETURNS TABLE (period text, done bigint, added bigint) LANGUAGE sql STABLE AS $$
  WITH t AS (SELECT date_trunc('day', at AT TIME ZONE zone) AS day),
  periods (place, period, since, until) AS (
    SELECT p.* FROM t, LATERAL (VALUES
      (1, 'today', day, day + interval '1 day'),
      (2, 'yesterday', day - interval '1 day', day),
      (3, 'this week', date_trunc('week', day), day + interval '1 day'),
      (4, 'last week, Monday to Sunday', date_trunc('week', day) - interval '1 week', date_trunc('week', day)),
      (5, 'the last 7 days', day - interval '7 days', day + interval '1 day'),
      (6, 'the last 2 weeks', day - interval '14 days', day + interval '1 day'),
      (7, 'this month', date_trunc('month', day), day + interval '1 day'),
      (8, 'last month', date_trunc('month', day) - interval '1 month', date_trunc('month', day)),
      (9, 'the last 30 days', day - interval '30 days', day + interval '1 day'),
      (10, 'since the beginning', '-infinity'::timestamp, 'infinity'::timestamp)) AS p)
  SELECT p.period,
         (SELECT count(*) FROM public.cards c WHERE c.status = 'done'
             AND c.status_at >= p.since AT TIME ZONE zone AND c.status_at < p.until AT TIME ZONE zone),
         (SELECT count(*) FROM public.cards c WHERE c.status <> 'cancelled'
             AND c.created_at >= p.since AT TIME ZONE zone AND c.created_at < p.until AT TIME ZONE zone)
    FROM periods p ORDER BY p.place
$$;
