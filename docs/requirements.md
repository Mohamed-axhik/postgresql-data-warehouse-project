# Project requirements and implemented scope

This document records the requirements demonstrated by the current repository. It does not add requirements for features that are not implemented.

## Objective

Load the provided CRM and ERP CSV sources into PostgreSQL, apply the existing Bronze-to-Silver transformations, and expose an analytical sales model through Gold views.

## Inputs

The project expects these six files in the existing paths:

| Source | File | Bronze table | Snapshot rows |
|---|---|---|---:|
| CRM | `datasets/source_crm/cust_info.csv` | `bronze.crm_cust_info` | 18,494 |
| CRM | `datasets/source_crm/prd_info.csv` | `bronze.crm_prd_info` | 397 |
| CRM | `datasets/source_crm/sales_details.csv` | `bronze.crm_sales_details` | 60,398 |
| ERP | `datasets/source_erp/CUST_AZ12.csv` | `bronze.erp_cust_az12` | 18,484 |
| ERP | `datasets/source_erp/LOC_A101.csv` | `bronze.erp_loc_a101` | 18,484 |
| ERP | `datasets/source_erp/PX_CAT_G1V2.csv` | `bronze.erp_px_cat_g1v2` | 37 |

Upstream source project: [DataWithBaraa/sql-data-warehouse-project](https://github.com/DataWithBaraa/sql-data-warehouse-project), including its [CRM datasets](https://github.com/DataWithBaraa/sql-data-warehouse-project/tree/main/01_datasets/source_crm) and [ERP datasets](https://github.com/DataWithBaraa/sql-data-warehouse-project/tree/main/01_datasets/source_erp).

The repository preserves the source filenames and folder locations. Dataset-specific redistribution terms and the records’ synthetic/anonymized status have not been verified. See the data-use notice in the [README](../README.md) before redistributing or using the CSVs.

## Implemented functional requirements

1. **Create schemas:** `scripts/init_database.sql` creates `bronze`, `silver`, and `gold` in an already-created database. Database creation is intentionally separate.
2. **Load Bronze:** Validate each CSV’s ordered header and row widths, then load it into the matching Bronze table using Python, `psycopg`, and `COPY FROM STDIN`. Invalid input or an unexpected row count aborts the transaction.
3. **Transform Silver:** Run the PostgreSQL procedure `silver.load_silver()` to refresh the six Silver tables using the transformations in [transformation logic](transformation_logic.md).
4. **Expose Gold:** Create `gold.dim_customers`, `gold.dim_products`, and `gold.fact_sales` as regular views. The fact view preserves one row per Silver sales-detail record; the logical relationships are validated by tests and SQL queries rather than physical PK/FK constraints.
5. **Verify:** Use the automated Python suite and separate SQL quality-diagnostic files. Tests are guarded to the `dwh_test` database and `dwh_test_user` role; database integration tests use disposable test-owned schemas.

## Snapshot acceptance baseline

The last verified local snapshot used PostgreSQL 18.7 and had:

- Bronze: 116,294 total rows across six tables.
- Silver: 116,284 total rows across six tables.
- Gold: 18,484 customers, 295 current products, and 60,398 sales facts.
- Gold fact aggregates: sales amount 29,356,250; quantity 60,423; 27,659 distinct order numbers.
- Python automated tests: 25 passed.

See [data quality](data_quality.md) for NULL counts, diagnostic outcomes, and known exceptions. These are snapshot results, not guarantees for changed source data.

## Dependencies and operating assumptions

The runtime dependencies are declared in `requirements.txt`:

- `psycopg[binary]>=3.2,<4`
- `python-dotenv>=1.0,<2`

The verified environment used Python 3.11 and PostgreSQL 18.7. A local `.env` provides `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, and `PGPASSWORD`. Database creation is not automated by the project. The target role must be able to create schemas and objects in the target database.

## Explicit non-goals of this implementation

The repository does not implement scheduled orchestration, incremental ingestion, historical/SCD tracking, dashboards or BI reports, cloud deployment, or a production access/monitoring setup. Gold dimensions are views with query-time `ROW_NUMBER()` keys, not persisted dimensions with stable surrogate keys.
