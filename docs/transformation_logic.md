# Transformation logic

This document follows the current SQL in `scripts/silver/proc_load_silver.sql` and `scripts/gold/ddl_gold.sql`. It describes the implemented expressions; it does not prescribe additional cleanup rules.

## Bronze load contract

`scripts/bronze/load_bronze.py` maps the six source files to the Bronze tables listed in the [data catalog](data_catalog.md). It checks that each header matches the expected column order (case-insensitive) and that each data row has the expected number of fields. It then uses `psycopg` with PostgreSQL `COPY <table> (...) FROM STDIN WITH (FORMAT CSV, HEADER TRUE)`. A count mismatch or load error aborts the connection transaction. Bronze columns otherwise receive source values without transformation.

## Silver refresh

`silver.load_silver()` truncates and reloads all six Silver tables. Its exception handler re-raises errors so the refresh is atomic. `dwh_create_date` uses the Silver table default `clock_timestamp()` for inserted rows.

### `silver.crm_cust_info`

Source: `bronze.crm_cust_info`.

- Discard rows with `cst_id IS NULL`.
- Rank each `cst_id` by `cst_create_date DESC NULLS LAST`; keep `flag_last = 1`.
- Trim first and last names.
- Map trimmed, uppercased marital code `S` to `Single`, `M` to `Married`, and everything else to `n/a`.
- Map trimmed, uppercased gender code `F` to `Female`, `M` to `Male`, and everything else to `n/a`.
- Keep the customer ID/key and creation date.

### `silver.crm_prd_info`

Source: `bronze.crm_prd_info`.

- Derive `cat_id` as the first five characters of `prd_key` with `-` replaced by `_`.
- Derive Silver `prd_key` from the source key starting at character 7.
- Keep the product name; replace a `NULL` cost with `0`.
- Map trimmed, uppercased product-line codes `M`, `R`, `S`, `T` to `Mountain`, `Road`, `Other Sales`, `Touring`; all other values become `n/a`.
- Cast `prd_start_dt` to `date`.
- Derive `prd_end_dt` as one day before the next start timestamp, using `LEAD()` partitioned by the original `prd_key` and ordered by start timestamp ascending with `NULLS FIRST`. The final record in each partition has a `NULL` end date.

### `silver.crm_sales_details`

Source: `bronze.crm_sales_details`.

- Convert each integer order, shipping, and due date from `YYYYMMDD` to `date`. A zero value or value whose text length is not eight characters becomes `NULL`; otherwise the procedure calls `TO_DATE(..., 'FXYYYYMMDD')`.
- Set sales to `sls_quantity * ABS(sls_price)` if source sales is `NULL`, non-positive, or differs from `sls_quantity * ABS(sls_price)`; otherwise keep source sales.
- Keep quantity.
- Set price to `sls_sales / NULLIF(sls_quantity, 0)` when source price is `NULL` or non-positive; otherwise keep source price. The expression uses the source `sls_sales` value.

The current snapshot has 19 `NULL` order dates in Silver/Gold.

### `silver.erp_cust_az12`

Source: `bronze.erp_cust_az12`.

- If `cid` starts with `NAS`, remove the first three characters; otherwise keep it.
- Null a birthdate only when it is later than `CURRENT_DATE`. Pre-1924 dates are retained by the implementation.
- Normalize trimmed, uppercased `F`/`FEMALE` to `Female`, `M`/`MALE` to `Male`, and other values to `n/a`.

The checked snapshot retains 15 pre-1924 birthdates and has 16 `NULL` customer birthdates in Gold.

### `silver.erp_loc_a101`

Source: `bronze.erp_loc_a101`.

- Remove hyphens from `cid`.
- Map trimmed `DE` to `Germany`; `US` or `USA` to `United States`; blank or `NULL` country to `n/a`; otherwise retain the trimmed value.

### `silver.erp_px_cat_g1v2`

Source: `bronze.erp_px_cat_g1v2`. Copy `id`, `cat`, `subcat`, and `maintenance` without transformation.

## Gold views and joins

All Gold objects are regular views. The two dimension keys are `ROW_NUMBER()` values, hence query-time logical keys that can shift when source members change.

### `gold.dim_customers`

- Generate `customer_key` ordered by `silver.crm_cust_info.cst_id`.
- Join CRM customers to ERP customer records on `crm_cust_info.cst_key = erp_cust_az12.cid`.
- Join CRM customers to ERP locations on `crm_cust_info.cst_key = erp_loc_a101.cid`.
- Use CRM gender unless it is `n/a`; then use ERP gender with `n/a` fallback.
- Return the customer fields documented in the [catalog](data_catalog.md#gold-views).

### `gold.dim_products`

- Keep current products only: `silver.crm_prd_info.prd_end_dt IS NULL`.
- Left-join ERP categories on `silver.crm_prd_info.cat_id = silver.erp_px_cat_g1v2.id`.
- Generate `product_key` ordered by product start date, product key, then product ID.
- Seven current products with `category_id = 'CO_PE'` have no matching category attributes; their `category`, `subcategory`, and `maintenance` values remain `NULL`.

### `gold.fact_sales`

- Start from `silver.crm_sales_details`; each source row remains one fact-view row.
- Left-join `gold.dim_products` on `sls_prd_key = product_number`.
- Left-join `gold.dim_customers` on `sls_cust_id = customer_id`.
- Project order number, logical dimension keys, three dates, sales amount, quantity, and price.

These joins expose logical relationships but do not enforce physical primary- or foreign-key constraints. The tests and [Gold SQL diagnostics](../tests/quality_checks_gold.sql) check key uniqueness and fact-to-dimension matching.
