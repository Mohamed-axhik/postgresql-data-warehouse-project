# Setup and execution

These instructions reflect the scripts in this repository. Warehouse setup and load commands change database objects or data; run them only against a dedicated project database. They were documented and path-checked, not executed as part of this documentation task.

## Prerequisites

- PostgreSQL server and `psql`. The current local verification used PostgreSQL 18.7.
- Python 3.11 (verified) and the packages in [`requirements.txt`](../requirements.txt).
- A dedicated database named `dwh_test` and login role `dwh_test_user` for the supplied test configuration. The role needs permission to create schemas and objects in that database. The test guard refuses other database/role names.

Database creation is intentionally separate from `scripts/init_database.sql`. Create the database and role through your local PostgreSQL administration process. For example, an administrator can execute these as separate statements in `psql` (substitute a locally chosen password):

```sql
CREATE ROLE dwh_test_user LOGIN PASSWORD 'replace_with_local_password';
CREATE DATABASE dwh_test OWNER dwh_test_user;
```

Do not put the real password in this document, command history, or source control.

## Make `psql` available in Windows PowerShell

If PostgreSQL 18 is installed in its standard Windows location, add its `bin` directory to the current terminal session:

```powershell
$env:Path = 'C:\Program Files\PostgreSQL\18\bin;' + $env:Path
psql --version
```

This change lasts only for the current PowerShell session. For a persistent user setting, open **Environment Variables**, edit the user `Path`, add the `bin` directory for your installed PostgreSQL version, save, and open a new terminal.

Or invoke the executable directly without changing `PATH`:

```powershell
$psql = 'C:\Program Files\PostgreSQL\18\bin\psql.exe'
& $psql --version
```

Use the path matching the installed PostgreSQL version if it is not 18.

## Python environment and connection settings

Run from the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

The guarded copy preserves an existing local `.env`. Edit it locally with these required keys:

```text
PGHOST=localhost
PGPORT=5432
PGDATABASE=dwh_test
PGUSER=dwh_test_user
PGPASSWORD=<your-local-password>
```

The Python loader reads `.env` from the repository root. `.env` is local and ignored by Git; do not print or commit it. The tracked `.env.example` contains placeholders only.

## Initialize and load the warehouse

Use either `psql` after adding it to `PATH`, or the `$psql` executable variable shown above. The commands below use the full-path variable; run the PATH setup first if using the alternative form.

```powershell
$psql = 'C:\Program Files\PostgreSQL\18\bin\psql.exe'
& $psql -h localhost -U dwh_test_user -d dwh_test -f scripts/init_database.sql
& $psql -h localhost -U dwh_test_user -d dwh_test -f scripts/bronze/ddl_bronze.sql
& $psql -h localhost -U dwh_test_user -d dwh_test -f scripts/silver/ddl_silver.sql
& $psql -h localhost -U dwh_test_user -d dwh_test -f scripts/silver/proc_load_silver.sql
python scripts/bronze/load_bronze.py
& $psql -h localhost -U dwh_test_user -d dwh_test -c "CALL silver.load_silver();"
& $psql -h localhost -U dwh_test_user -d dwh_test -f scripts/gold/ddl_gold.sql
```

`init_database.sql` creates the three schemas; it does not create the database. The DDL scripts create the Bronze and Silver tables and define the Silver procedure and Gold views. Bronze loading is Python-based and uses `psycopg` with `COPY FROM STDIN`.

**Refresh warning:** `load_bronze.py` truncates and reloads all six Bronze tables. `CALL silver.load_silver()` truncates and refreshes all six Silver tables. Gold DDL uses `CREATE OR REPLACE VIEW` for the three Gold views. Do not run these commands against a database whose contents must be preserved.

## Tests and SQL diagnostics

The tests require `.env` to resolve to exactly `dwh_test` / `dwh_test_user`. The target guard checks configuration before connecting and verifies server identity after connecting. Integration tests create disposable test-owned schemas for Bronze loading, Silver refresh, and Gold DDL rerun/rollback checks. Tests may read current Silver/Gold objects for comparison but do not truncate or replace the live warehouse objects.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_*.py" -v
& $psql -h localhost -U dwh_test_user -d dwh_test -f tests/quality_checks_silver.sql
& $psql -h localhost -U dwh_test_user -d dwh_test -f tests/quality_checks_gold.sql
```

The two SQL files are read-only diagnostics and are separate from the Python suite. Silver includes a known birthdate check that returns 15 pre-1924 values in the verified snapshot; distinct-value queries also return rows by design. Gold’s three checks returned no rows in the verified snapshot. See [data quality](data_quality.md).

## Dependencies

The only declared runtime dependencies are:

- `psycopg[binary]>=3.2,<4`
- `python-dotenv>=1.0,<2`
