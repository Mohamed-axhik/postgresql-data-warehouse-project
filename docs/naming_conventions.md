# Naming conventions

These conventions describe names present in the PostgreSQL implementation, not aspirational patterns. SQL identifiers are lowercase `snake_case`; source CSV filenames keep their upstream casing.

## Schemas and layers

The warehouse uses three schemas created by `scripts/init_database.sql`:

- `bronze` — source-shaped tables loaded from CSV.
- `silver` — cleaned and standardized tables.
- `gold` — three analytical views.

## Bronze and Silver relations

Bronze and Silver table names use `<source>_<entity>` and preserve source-derived abbreviations:

- CRM: `crm_cust_info`, `crm_prd_info`, `crm_sales_details`
- ERP: `erp_loc_a101`, `erp_cust_az12`, `erp_px_cat_g1v2`

Fully qualified examples include `bronze.crm_cust_info` and `silver.crm_cust_info`. Names are lowercase even where source CSV names are uppercase, for example `LOC_A101.csv` loads to `bronze.erp_loc_a101`.

## Gold views

Gold object names use a role prefix followed by a business entity:

| Pattern | Meaning | Implemented object |
|---|---|---|
| `dim_<entity>` | Dimension view | `gold.dim_customers`, `gold.dim_products` |
| `fact_<entity>` | Fact view | `gold.fact_sales` |

These are regular views, not physical dimension/fact tables.

## Columns

- Source-derived and transformed columns retain their established abbreviations, such as `cst_id`, `prd_key`, `sls_ord_num`, and `cntry`.
- Gold-facing labels use descriptive `snake_case`, such as `customer_number`, `product_name`, and `sales_amount`.
- Gold dimension logical key columns end in `_key`: `customer_key` and `product_key`. They are generated with `ROW_NUMBER()` in the views; they are not physical primary keys and may shift when source members change.
- Silver audit columns use the `dwh_` prefix. The implemented column is `dwh_create_date` (`timestamp without time zone`, default `clock_timestamp()`).

## Files and loaders

- Source files remain under `datasets/source_crm/` and `datasets/source_erp/`; their filenames and case are preserved.
- PostgreSQL DDL files are named `ddl_<layer>.sql` (for example `ddl_bronze.sql`). The Silver procedure is in `proc_load_silver.sql` and is named `silver.load_silver()`.
- Bronze loading is implemented by `scripts/bronze/load_bronze.py`; there is no Bronze load stored procedure in the active implementation.

## Test and diagnostic names

- Python tests use `test_*.py` and `unittest`.
- SQL diagnostics use `quality_checks_<layer>.sql`; these are separate read-only query files, not Python tests.
