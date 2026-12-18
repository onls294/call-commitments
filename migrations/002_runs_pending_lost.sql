-- 17 Dec 2026: a run is written as soon as the model answers ('pending', with its cost), and becomes 'committed' or
-- 'rejected' when it is saved. If the worker dies in between, the next attempt marks it 'lost': the cost Anthropic
-- billed stays visible in /jobs instead of disappearing.
ALTER TABLE runs DROP CONSTRAINT runs_status_check;
ALTER TABLE runs ADD CONSTRAINT runs_status_check
    CHECK (status IN ('committed', 'failed', 'rejected', 'pending', 'lost'));
