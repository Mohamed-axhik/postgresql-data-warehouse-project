# PostgreSQL Data Warehouse

A small end-to-end sales data warehouse built with PostgreSQL and Python. It loads six CRM and ERP CSV files into Bronze, cleans and integrates them in Silver, and exposes a dimensional model through Gold views.

> **Dataset notice:** The CSVs are included in this repository for reproducibility. Their upstream provenance is identified below, but I have not verified a dataset-specific license or redistribution grant. The records have not been established as synthetic or anonymized; the files contain customer-like identifiers and personal attributes. Review the upstream terms and applicable privacy requirements before redistributing or using the data.

## Architecture

![Data flow from CRM and ERP CSV sources through PostgreSQL Bronze, Silver, and Gold layers](docs/data_flow.png)

The diagram is a high-level view; implementation details and limitations in this README describe the current code.

- **Bronze — raw source copies.** Six PostgreSQL tables retain source values. `scripts/bronze/load_bronze.py` validates CSV headers and row widths, then loads each file using PostgreSQL `COPY FROM STDIN`. The loader truncates and reloads the six Bronze tables as one transaction; a failed load is rolled back.
- **Silver — cleaned and integrated tables.** `silver.load_silver()` refreshes six tables atomically. It removes duplicate CRM customer IDs by retaining the latest creation date, standardizes customer/product and ERP attributes, derives product validity end dates, parses sales dates, and applies the project’s sales/price correction rules.
- **Gold — analytical views.** `gold.dim_customers`, `gold.dim_products`, and `gold.fact_sales` are regular PostgreSQL views built over Silver. The product dimension includes current products only and joins category attributes from ERP.

![CRM and ERP source integration into the warehouse](docs/data_integration.png)

## Technical documentation

- [Data flow](docs/data_flow.md)
- [Requirements and implemented scope](docs/requirements.md)
- [Transformation logic](docs/transformation_logic.md)
- [Data quality](docs/data_quality.md)
- [Data catalog](docs/data_catalog.md)
- [Naming conventions](docs/naming_conventions.md)
- [Setup and execution](docs/setup_and_execution.md)

### Gold model details

The two dimension keys are generated with `ROW_NUMBER()` inside the views. They are logical query-time keys, not persisted surrogate-key columns, and may change if the ordered source members change. The views do not have physical primary-key, foreign-key, or index constraints.

The grain of `gold.fact_sales` is **one row per Silver CRM sales-detail row**. It left-joins the customer and product dimensions, so a missing dimension match does not remove a sales-detail row.

## Source files

These are the original source filenames and their verified row counts in the checked-in snapshot:

| Source | File | Rows |
|---|---|---:|
| CRM | `cust_info.csv` | 18,494 |
| CRM | `prd_info.csv` | 397 |
| CRM | `sales_details.csv` | 60,398 |
| ERP | `CUST_AZ12.csv` | 18,484 |
| ERP | `LOC_A101.csv` | 18,484 |
| ERP | `PX_CAT_G1V2.csv` | 37 |

The files are stored under `datasets/source_crm/` and `datasets/source_erp/` with their original casing. They originate from the [Data With Baraa SQL Data Warehouse project](https://github.com/DataWithBaraa/sql-data-warehouse-project), in its [CRM source folder](https://github.com/DataWithBaraa/sql-data-warehouse-project/tree/main/01_datasets/source_crm) and [ERP source folder](https://github.com/DataWithBaraa/sql-data-warehouse-project/tree/main/01_datasets/source_erp).

## Verified snapshot

The following counts and aggregates were rechecked against the local PostgreSQL 18.7 database:

| Layer/object | Rows |
|---|---:|
| Bronze total (six tables) | 116,294 |
| Silver total (six tables) | 116,284 |
| `gold.dim_customers` | 18,484 |
| `gold.dim_products` | 295 |
| `gold.fact_sales` | 60,398 |

For `gold.fact_sales`, `SUM(sales_amount)` is **29,356,250**, `SUM(quantity)` is **60,423**, and the number of distinct order numbers is **27,659**.

The Python suite was re-run: **25 tests passed**. The read-only Gold quality checks returned no rows. Silver diagnostics found the documented birthdate exception below; their other non-empty results are distinct-value listings, not failed tests.

## Prerequisites

- PostgreSQL (the current project was verified with PostgreSQL 18.7) and `psql`.
- Python 3.11 or a compatible Python version supported by the dependencies in `requirements.txt`.
- A dedicated database and login role. The example configuration and automated database tests use database `dwh_test` and role `dwh_test_user`; the role must be able to create schemas and objects in that database. Database/role creation is intentionally not part of the SQL scripts.

## Setup

Commands below use PowerShell from the repository root. Create the dedicated database and role using your local PostgreSQL administration process first. Do not point the loader or tests at a database containing data you need to preserve.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit `.env` locally and set `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, and `PGPASSWORD` for the dedicated database. The command above leaves an existing `.env` untouched; the committed `.env.example` contains placeholders only. Do not commit `.env` or put real credentials in source control.

## Initialize and run

Run these from the repository root, with the connection settings matching your dedicated database. The commands create or replace warehouse objects and refresh data; they are not read-only.

On Windows, add the PostgreSQL `bin` directory to the current PowerShell session’s `PATH`. For the verified PostgreSQL 18 installation:

```powershell
$env:Path = 'C:\Program Files\PostgreSQL\18\bin;' + $env:Path
```

For a persistent setting, add your installed PostgreSQL version’s `bin` directory to the Windows user `Path` in **Environment Variables**, then open a new terminal. Alternatively, call the executable directly:

```powershell
& 'C:\Program Files\PostgreSQL\18\bin\psql.exe' -h localhost -U dwh_test_user -d dwh_test -f scripts/init_database.sql
```

```powershell
psql -h localhost -U dwh_test_user -d dwh_test -f scripts/init_database.sql
psql -h localhost -U dwh_test_user -d dwh_test -f scripts/bronze/ddl_bronze.sql
psql -h localhost -U dwh_test_user -d dwh_test -f scripts/silver/ddl_silver.sql
psql -h localhost -U dwh_test_user -d dwh_test -f scripts/silver/proc_load_silver.sql
python scripts/bronze/load_bronze.py
psql -h localhost -U dwh_test_user -d dwh_test -c "CALL silver.load_silver();"
psql -h localhost -U dwh_test_user -d dwh_test -f scripts/gold/ddl_gold.sql
```

The Bronze loader truncates and reloads its six tables. `silver.load_silver()` truncates and refreshes the six Silver tables. Run them only against the intended project database. Gold DDL creates or replaces the three views.

## Tests and SQL diagnostics

The Python tests require `.env` to target exactly `dwh_test` as `dwh_test_user`; a guard rejects other targets. Database integration tests use disposable test-owned schemas rather than truncating the live warehouse tables.

```powershell
.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p "test_*.py" -v
psql -h localhost -U dwh_test_user -d dwh_test -f tests/quality_checks_silver.sql
psql -h localhost -U dwh_test_user -d dwh_test -f tests/quality_checks_gold.sql
```

The SQL files are diagnostic queries, separate from the Python test suite. Silver’s birthdate diagnostic returns 15 pre-1924 dates in the current snapshot; review them as the known exception, not as evidence that the loader silently changed them.

## Known limitations

- **Birthdates and dates:** The Silver transformation nulls future birthdates but retains 15 source birthdates before 1924. The verified snapshot has 16 `NULL` customer birthdates and 19 `NULL` order dates; these expected values are preserved rather than silently changed.
- **Unmatched product categories:** Seven current products have no matching ERP category row; their joined category attributes remain `NULL` in Gold.
- **View keys:** `ROW_NUMBER()` keys can shift when source members change. They are suitable for this snapshot’s analytical model, not stable identifiers for downstream persistence.
- **Refresh model:** Bronze and Silver are full refreshes, not incremental loads or historical snapshots.
- **Dataset rights and privacy:** Dataset-specific redistribution terms and the records’ synthetic/anonymized status are unverified. The CSVs include customer-like identifiers and fields such as names and birthdates. The repository’s MIT license does not establish separate rights for these data files.
- **Not a production deployment:** This repository demonstrates a local PostgreSQL workflow; it does not include production orchestration, monitoring, access controls, or a deployment platform.

## Repository contents

```text
.
├── datasets/                 # Original CRM and ERP CSV files
├── docs/                     # Diagrams and data/naming references
├── scripts/
│   ├── bronze/               # Bronze DDL and Python CSV loader
│   ├── silver/               # Silver DDL and refresh procedure
│   └── gold/                 # Gold view definitions
├── tests/                    # Python tests and SQL diagnostics
├── .env.example
├── LICENSE
├── README.md
└── requirements.txt
```

## Attribution and license

The source project and original CRM/ERP materials are attributed to **Data With Baraa**: [DataWithBaraa/sql-data-warehouse-project](https://github.com/DataWithBaraa/sql-data-warehouse-project). This repository adapts the warehouse implementation to PostgreSQL and Python. The existing [MIT LICENSE](LICENSE) is preserved with its original copyright notice. Dataset-specific licensing and redistribution rights remain unverified; see the data notice above.
