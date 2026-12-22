# Data flow and layer design

![Implemented data flow overview](data_flow.png)

The image is the closest existing overview of the repository’s flow. It is a static PNG, not an editable draw.io source. The descriptions below follow the SQL and Python currently in this repository.

## End-to-end flow

```text
CRM CSVs ─┐
          ├─ Python loader + PostgreSQL COPY FROM STDIN ─> Bronze tables
ERP CSVs ─┘                                                   │
                                                             ▼
                                              silver.load_silver() procedure
                                                             │
                                                             ▼
                                               Gold regular PostgreSQL views
```

Supplementary source-integration visual:

![CRM and ERP source integration](data_integration.png)

## Sources and Bronze

The six CSVs are stored in their original folders and filenames:

| Source | File | Bronze table |
|---|---|---|
| CRM | `datasets/source_crm/cust_info.csv` | `bronze.crm_cust_info` |
| CRM | `datasets/source_crm/prd_info.csv` | `bronze.crm_prd_info` |
| CRM | `datasets/source_crm/sales_details.csv` | `bronze.crm_sales_details` |
| ERP | `datasets/source_erp/LOC_A101.csv` | `bronze.erp_loc_a101` |
| ERP | `datasets/source_erp/CUST_AZ12.csv` | `bronze.erp_cust_az12` |
| ERP | `datasets/source_erp/PX_CAT_G1V2.csv` | `bronze.erp_px_cat_g1v2` |

`load_bronze.py` checks the ordered header and every row’s field count before connecting. It then truncates and reloads the six Bronze tables with `psycopg` and PostgreSQL `COPY FROM STDIN`. The load runs in one transaction; a copy or row-count failure rolls back the batch. Bronze values are otherwise retained without transformation.

## Silver

`scripts/silver/proc_load_silver.sql` defines `silver.load_silver()`. The procedure truncates and repopulates the six Silver tables in one protected refresh. An error is re-raised so the refresh is rolled back. It cleans CRM customer and product attributes, converts sales date codes to dates, applies existing sales/price correction rules, standardizes ERP identifiers and labels, and carries the ERP category table forward.

The procedure is a full refresh, not an incremental load or history-preserving process. Full transformation details are in [transformation logic](transformation_logic.md).

## Gold

`scripts/gold/ddl_gold.sql` creates or replaces three **regular views**:

- `gold.dim_customers` joins Silver CRM customers to ERP customer and location rows using `cst_key = cid`.
- `gold.dim_products` joins Silver current CRM products to ERP categories using `cat_id = id`, and filters to `prd_end_dt IS NULL`.
- `gold.fact_sales` left-joins Silver sales detail rows to Gold dimensions using product `sls_prd_key = product_number` and customer `sls_cust_id = customer_id`.

The customer and product logical keys use `ROW_NUMBER()` and can shift when source members change. Fact grain is one row per Silver sales-detail record. Referential integrity and logical key uniqueness are checked by queries and tests; the views have no physical PK/FK constraints.

## Current verified snapshot

The checked snapshot contains 116,294 Bronze rows, 116,284 Silver rows, 18,484 Gold customer rows, 295 Gold product rows, and 60,398 Gold fact rows. These values can change if source files or the data change; see [data quality](data_quality.md) for the validation baseline and known exceptions.
