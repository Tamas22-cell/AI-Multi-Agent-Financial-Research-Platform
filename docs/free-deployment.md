# Free preview deployment

This Blueprint configures a Render Free web service with a Neon PostgreSQL
database. It does not create either resource automatically until the Blueprint
is applied in Render, and it does not include credentials.

## Required Render environment variables

Set these as secret values in the Render service settings:

- `DATABASE_URL`: Neon pooled PostgreSQL connection string. Keep the SSL mode
  parameter provided by Neon.
- `RESEARCH_API_TOKEN`: a long, random bearer token.

The service creates its PostgreSQL tables at startup. When `DATABASE_URL` is
absent, local development continues to use SQLite at
`reports/output/research_runs.sqlite3`.

## Moving local report history

The existing local SQLite database is not copied automatically. After creating
the Neon database and setting `DATABASE_URL` in the local PowerShell session,
run:

```powershell
python -m scripts.migrate_sqlite_to_postgres
```

The migration copies completed report records, skips identical IDs already in
Postgres, and leaves the SQLite source untouched. Job status history and local
job logs are not migrated.

## Data and free-tier limits

Report JSON and job status are stored in PostgreSQL when `DATABASE_URL` is
set. Generated text/JSON files and job logs remain in the service's ephemeral
filesystem; the API's report endpoints read from PostgreSQL.

The Render Free service can sleep while idle and has limited compute. Neon Free
has usage limits. This is a preview configuration, not an always-on production
deployment. The Blueprint contains no paid disk or paid compute plan.

## Verify a deployment

1. Open `/health` and check for HTTP 200. This endpoint confirms that the API responds.
2. Start a run from the dashboard, wait for `completed`, and record its run ID. Open the saved report through the authenticated `GET /reports/{run_id}` endpoint.
3. After the next service restart, fetch the same run ID again. An HTTP 200 response with the matching report verifies persistence across the restart. Check Render logs for startup errors if either request fails.

## PostgreSQL ownership troubleshooting

The application role must be able to create the tables and indexes on first
startup. If startup reports `must be owner of table research_runs`, the
existing table belongs to a different PostgreSQL role than the one in
`DATABASE_URL`.

In the Neon SQL Editor, first confirm the selected branch and database, then
inspect the active role and table owner:

```sql
SELECT current_user, current_database();

SELECT schemaname, tablename, tableowner
FROM pg_tables
WHERE schemaname = 'public'
  AND tablename = 'research_runs';
```

Use the table-owning role for initial schema setup or have that owner transfer
ownership to the intended application role. Do not drop the table to work
around this error; it may contain migrated reports. Keep using the application
role with the required data access after schema setup.

## News and derivatives data limits

News sentiment includes only dated headlines from the seven days before the
report time. Missing or future dates and older stories are excluded from the
score; coverage counts and partial feed failures remain visible in report
evidence. Historical replay supplies each signal's historical date to this
filter. The historical RSS search is incomplete and is not a point-in-time
licensed archive.

If required BTC or ETH funding/open-interest metrics are missing or invalid,
the derivatives agent reports a neutral result with low confidence and an
explicit source-quality risk instead of treating absent values as zero.
