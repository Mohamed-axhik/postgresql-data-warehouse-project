# Data quality and verification

This page records checks present in `tests/` and the results observed for the current local snapshot. Results are specific to those source files and are not guarantees for later data.

## Automated Python tests

The test suite contains 25 tests across Bronze ingestion, database-target guarding, Silver transformations, and Gold views. In the last run, all **25 passed**.

- Bronze CSV contract tests compare ordered headers and row counts and reject wrong header order or row width.
- Bronze database tests load, rerun, and test rollback using disposable schemas.
- Database connection tests enforce `dwh_test` and `dwh_test_user` and verify the connected identity.
- Silver tests compare all six outputs against reference SQL, check row counts and audit timestamps, and verify 19 `NULL` order dates. Refresh and rollback checks use disposable schemas.
- Gold tests verify the objects are regular views, compare their projections to reference queries, check logical key uniqueness, fact grain and aggregate reconciliation, check no unmatched fact dimensions, and assert only the approved nulls. Gold DDL rerun checks use a disposable schema.

Tests require `.env` to target the guarded test database and role. See [setup and execution](setup_and_execution.md#tests-and-sql-diagnostics) before running them.

## Snapshot reconciliation

| Object | Rows |
|---|---:|
| `bronze.crm_cust_info` | 18,494 |
| `bronze.crm_prd_info` | 397 |
| `bronze.crm_sales_details` | 60,398 |
| `bronze.erp_loc_a101` | 18,484 |
| `bronze.erp_cust_az12` | 18,484 |
| `bronze.erp_px_cat_g1v2` | 37 |
| **Bronze total** | **116,294** |
| **Silver total (six tables)** | **116,284** |
| `gold.dim_customers` | 18,484 |
| `gold.dim_products` | 295 |
| `gold.fact_sales` | 60,398 |

For `gold.fact_sales`, the verified sums are `sales_amount = 29,356,250` and `quantity = 60,423`; there are 27,659 distinct `order_number` values. Fact count, sales sum, and quantity sum reconcile to Silver sales details.

## Expected NULLs and known data exceptions

| Check | Current result | Interpretation |
|---|---:|---|
| `gold.dim_customers.birthdate IS NULL` | 16 | Expected NULLs in the current snapshot; asserted by `test_only_approved_gold_nulls_are_present`. |
| `gold.fact_sales.order_date IS NULL` | 19 | Expected invalid/missing order-date values after the implemented date conversion; asserted by the Silver tests. |
| Silver ERP birthdates before 1924 | 15 | Known source-data exception. The Silver procedure nulls future dates only, so these earlier dates remain. |
| Current `CO_PE` products with NULL category attributes | 7 | No ERP category row matches `category_id = 'CO_PE'`; Gold preserves the unmatched attributes as `NULL`. |

These are disclosed and preserved; they are not silently corrected by documentation or test changes.

## SQL quality diagnostics

The diagnostic scripts are independent of the Python tests and contain read-only `SELECT` statements:

- `quality_checks_silver.sql`: 16 queries. The checks for duplicates, whitespace, invalid sales/date values, and category text return zero rows in this snapshot. Other queries list distinct standardized values. The birthdate-range query returns the 15 pre-1924 values described above.
- `quality_checks_gold.sql`: 3 checks (dimension key uniqueness and fact-to-dimension matching); all return zero rows.

A non-empty result from a distinct-value listing is informational, not automatically a failure. The known birthdate exception is also an expected result requiring disclosure rather than a silent logic change.

## Interpretation limits

- Gold `ROW_NUMBER()` keys are logical query-time values, not stable persisted identifiers.
- Relationship checks validate current view output; there are no physical PK/FK constraints enforcing those relationships.
- Row counts, aggregates, and exception counts can change with the input files or a different execution date (future-date handling uses `CURRENT_DATE`).
