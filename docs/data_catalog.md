# Data catalog

This catalog reflects `scripts/bronze/ddl_bronze.sql`, `scripts/silver/ddl_silver.sql`, and `scripts/gold/ddl_gold.sql`. Bronze and Silver are tables. Gold objects are regular PostgreSQL views; their types below are the types observed in PostgreSQL 18.7. No physical primary-key or foreign-key constraints are declared by these scripts.

## Source files

| Source file | Bronze target | Snapshot rows |
|---|---|---:|
| `datasets/source_crm/cust_info.csv` | `bronze.crm_cust_info` | 18,494 |
| `datasets/source_crm/prd_info.csv` | `bronze.crm_prd_info` | 397 |
| `datasets/source_crm/sales_details.csv` | `bronze.crm_sales_details` | 60,398 |
| `datasets/source_erp/LOC_A101.csv` | `bronze.erp_loc_a101` | 18,484 |
| `datasets/source_erp/CUST_AZ12.csv` | `bronze.erp_cust_az12` | 18,484 |
| `datasets/source_erp/PX_CAT_G1V2.csv` | `bronze.erp_px_cat_g1v2` | 37 |

## Bronze tables

Bronze retains source values without transformation. The loader validates each ordered CSV header (case-insensitive comparison) and row width before loading.

### `bronze.crm_cust_info`

| Column | PostgreSQL type | Description |
|---|---|---|
| `cst_id` | `integer` | CRM customer ID |
| `cst_key` | `character varying(50)` | CRM customer business key |
| `cst_firstname` | `character varying(50)` | Source first name |
| `cst_lastname` | `character varying(50)` | Source last name |
| `cst_marital_status` | `character varying(50)` | Source marital-status code |
| `cst_gndr` | `character varying(50)` | Source gender code |
| `cst_create_date` | `date` | Source customer creation date |

### `bronze.crm_prd_info`

| Column | PostgreSQL type | Description |
|---|---|---|
| `prd_id` | `integer` | CRM product ID |
| `prd_key` | `character varying(50)` | Source product key |
| `prd_nm` | `character varying(50)` | Source product name |
| `prd_cost` | `integer` | Source product cost |
| `prd_line` | `character varying(50)` | Source product-line code |
| `prd_start_dt` | `timestamp without time zone` | Source product start timestamp |
| `prd_end_dt` | `timestamp without time zone` | Source product end timestamp |

### `bronze.crm_sales_details`

| Column | PostgreSQL type | Description |
|---|---|---|
| `sls_ord_num` | `character varying(50)` | Source sales order number |
| `sls_prd_key` | `character varying(50)` | Source product key on the sales detail |
| `sls_cust_id` | `integer` | Source customer ID on the sales detail |
| `sls_order_dt` | `integer` | Source order date encoded as `YYYYMMDD` |
| `sls_ship_dt` | `integer` | Source shipping date encoded as `YYYYMMDD` |
| `sls_due_dt` | `integer` | Source due date encoded as `YYYYMMDD` |
| `sls_sales` | `integer` | Source sales amount |
| `sls_quantity` | `integer` | Source quantity |
| `sls_price` | `integer` | Source unit price |

### `bronze.erp_loc_a101`

| Column | PostgreSQL type | Description |
|---|---|---|
| `cid` | `character varying(50)` | ERP customer/location identifier |
| `cntry` | `character varying(50)` | Source country code or value |

### `bronze.erp_cust_az12`

| Column | PostgreSQL type | Description |
|---|---|---|
| `cid` | `character varying(50)` | ERP customer identifier |
| `bdate` | `date` | Source birthdate |
| `gen` | `character varying(50)` | Source gender value |

### `bronze.erp_px_cat_g1v2`

| Column | PostgreSQL type | Description |
|---|---|---|
| `id` | `character varying(50)` | ERP category identifier |
| `cat` | `character varying(50)` | Category name |
| `subcat` | `character varying(50)` | Subcategory name |
| `maintenance` | `character varying(50)` | Source maintenance attribute |

## Silver tables

Every Silver table has the listed business columns plus `dwh_create_date timestamp without time zone DEFAULT clock_timestamp()`. The procedure populates this default on insert.

| Table | Business columns (PostgreSQL types) |
|---|---|
| `silver.crm_cust_info` | `cst_id integer`, `cst_key character varying(50)`, `cst_firstname character varying(50)`, `cst_lastname character varying(50)`, `cst_marital_status character varying(50)`, `cst_gndr character varying(50)`, `cst_create_date date` |
| `silver.crm_prd_info` | `prd_id integer`, `cat_id character varying(50)`, `prd_key character varying(50)`, `prd_nm character varying(50)`, `prd_cost integer`, `prd_line character varying(50)`, `prd_start_dt date`, `prd_end_dt date` |
| `silver.crm_sales_details` | `sls_ord_num character varying(50)`, `sls_prd_key character varying(50)`, `sls_cust_id integer`, `sls_order_dt date`, `sls_ship_dt date`, `sls_due_dt date`, `sls_sales integer`, `sls_quantity integer`, `sls_price integer` |
| `silver.erp_loc_a101` | `cid character varying(50)`, `cntry character varying(50)` |
| `silver.erp_cust_az12` | `cid character varying(50)`, `bdate date`, `gen character varying(50)` |
| `silver.erp_px_cat_g1v2` | `id character varying(50)`, `cat character varying(50)`, `subcat character varying(50)`, `maintenance character varying(50)` |

## Gold views

### `gold.dim_customers`

| Column | PostgreSQL type | Source/meaning |
|---|---|---|
| `customer_key` | `bigint` | `ROW_NUMBER()` ordered by `silver.crm_cust_info.cst_id` |
| `customer_id` | `integer` | `silver.crm_cust_info.cst_id` |
| `customer_number` | `character varying(50)` | `silver.crm_cust_info.cst_key` |
| `first_name` | `character varying(50)` | Customer first name |
| `last_name` | `character varying(50)` | Customer last name |
| `country` | `character varying(50)` | ERP location country |
| `marital_status` | `character varying(50)` | Standardized CRM marital status |
| `gender` | `character varying` | CRM gender with ERP fallback when CRM is `n/a` |
| `birthdate` | `date` | ERP birthdate |
| `create_date` | `date` | CRM creation date |

Joins: customer `cst_key` to ERP customer `cid`, and customer `cst_key` to ERP location `cid`.

### `gold.dim_products`

| Column | PostgreSQL type | Source/meaning |
|---|---|---|
| `product_key` | `bigint` | `ROW_NUMBER()` ordered by `prd_start_dt`, `prd_key`, `prd_id` |
| `product_id` | `integer` | Silver product ID |
| `product_number` | `character varying(50)` | Silver product key |
| `product_name` | `character varying(50)` | Silver product name |
| `category_id` | `character varying(50)` | Silver derived category ID |
| `category` | `character varying(50)` | ERP category |
| `subcategory` | `character varying(50)` | ERP subcategory |
| `maintenance` | `character varying(50)` | ERP maintenance attribute |
| `cost` | `integer` | Silver product cost |
| `product_line` | `character varying(50)` | Standardized product line |
| `start_date` | `date` | Silver product start date |

The view left-joins ERP category `id` to Silver `cat_id` and filters to current Silver products (`prd_end_dt IS NULL`). Seven current `CO_PE` products have no matching category attributes; those attributes remain `NULL`.

### `gold.fact_sales`

| Column | PostgreSQL type | Source/meaning |
|---|---|---|
| `order_number` | `character varying(50)` | Silver order number |
| `product_key` | `bigint` | Matched Gold product logical key |
| `customer_key` | `bigint` | Matched Gold customer logical key |
| `order_date` | `date` | Silver order date |
| `shipping_date` | `date` | Silver shipping date |
| `due_date` | `date` | Silver due date |
| `sales_amount` | `integer` | Silver sales amount |
| `quantity` | `integer` | Silver quantity |
| `price` | `integer` | Silver unit price |

The view left-joins Silver sales details on `sls_prd_key = product_number` and `sls_cust_id = customer_id`. Its grain is one row per Silver sales-detail record. Logical relationships and key uniqueness are checked by queries and tests; no physical PK/FK constraints are declared.

## Key and null notes

- Dimension `ROW_NUMBER()` values are generated by the view, are not stored, and may shift when ordered source members change.
- The current snapshot has 16 `NULL` customer birthdates and 19 `NULL` sales order dates.
- Silver retains 15 pre-1924 birthdates because the procedure only nulls future birthdates.
