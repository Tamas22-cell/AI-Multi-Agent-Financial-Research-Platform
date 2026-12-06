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
