-- Shared counter after the 30 POST requests
SELECT name, value FROM counters WHERE name = 'visits';

-- One row per 10-second job interval
SELECT slot, instance_id, started_at
FROM job_runs
ORDER BY slot;

-- Advisory locks currently held in PostgreSQL
SELECT pid, objid, mode, granted
FROM pg_locks
WHERE locktype = 'advisory';
