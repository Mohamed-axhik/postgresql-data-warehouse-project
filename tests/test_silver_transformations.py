import hashlib
import json
import sys
import unittest
import uuid
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "bronze"))
sys.path.insert(0, str(ROOT / "tests"))
from db_test_support import connect_test_db

TABLE_COLUMNS = {
    "silver.crm_cust_info": (
        "cst_id", "cst_key", "cst_firstname", "cst_lastname",
        "cst_marital_status", "cst_gndr", "cst_create_date",
    ),
    "silver.crm_prd_info": (
        "prd_id", "cat_id", "prd_key", "prd_nm", "prd_cost",
        "prd_line", "prd_start_dt", "prd_end_dt",
    ),
    "silver.crm_sales_details": (
        "sls_ord_num", "sls_prd_key", "sls_cust_id", "sls_order_dt",
        "sls_ship_dt", "sls_due_dt", "sls_sales", "sls_quantity", "sls_price",
    ),
    "silver.erp_cust_az12": ("cid", "bdate", "gen"),
    "silver.erp_loc_a101": ("cid", "cntry"),
    "silver.erp_px_cat_g1v2": ("id", "cat", "subcat", "maintenance"),
}

EXPECTED_ROWS = {
    "silver.crm_cust_info": 18484,
    "silver.crm_prd_info": 397,
    "silver.crm_sales_details": 60398,
    "silver.erp_cust_az12": 18484,
    "silver.erp_loc_a101": 18484,
    "silver.erp_px_cat_g1v2": 37,
}

REFERENCE_QUERIES = {
    "silver.crm_cust_info": """
        SELECT cst_id, cst_key, TRIM(cst_firstname), TRIM(cst_lastname),
               CASE WHEN UPPER(TRIM(cst_marital_status)) = 'S' THEN 'Single'
                    WHEN UPPER(TRIM(cst_marital_status)) = 'M' THEN 'Married'
                    ELSE 'n/a' END,
               CASE WHEN UPPER(TRIM(cst_gndr)) = 'F' THEN 'Female'
                    WHEN UPPER(TRIM(cst_gndr)) = 'M' THEN 'Male'
                    ELSE 'n/a' END,
               cst_create_date
        FROM (
            SELECT b.*, ROW_NUMBER() OVER (
                PARTITION BY cst_id ORDER BY cst_create_date DESC NULLS LAST
            ) AS flag_last
            FROM bronze.crm_cust_info b
            WHERE cst_id IS NOT NULL
        ) ranked
        WHERE flag_last = 1
    """,
    "silver.crm_prd_info": """
        SELECT prd_id,
               REPLACE(SUBSTRING(prd_key FROM 1 FOR 5), '-', '_'),
               SUBSTRING(prd_key FROM 7 FOR CHAR_LENGTH(RTRIM(prd_key))),
               prd_nm, COALESCE(prd_cost, 0),
               CASE WHEN UPPER(TRIM(prd_line)) = 'M' THEN 'Mountain'
                    WHEN UPPER(TRIM(prd_line)) = 'R' THEN 'Road'
                    WHEN UPPER(TRIM(prd_line)) = 'S' THEN 'Other Sales'
                    WHEN UPPER(TRIM(prd_line)) = 'T' THEN 'Touring'
                    ELSE 'n/a' END,
               prd_start_dt::date,
               (LEAD(prd_start_dt) OVER (
                    PARTITION BY prd_key ORDER BY prd_start_dt ASC NULLS FIRST
                ) - INTERVAL '1 day')::date
        FROM bronze.crm_prd_info
    """,
    "silver.crm_sales_details": """
        SELECT sls_ord_num, sls_prd_key, sls_cust_id,
               CASE WHEN sls_order_dt = 0 OR LENGTH(sls_order_dt::text) <> 8 THEN NULL
                    ELSE TO_DATE(sls_order_dt::text, 'YYYYMMDD') END,
               CASE WHEN sls_ship_dt = 0 OR LENGTH(sls_ship_dt::text) <> 8 THEN NULL
                    ELSE TO_DATE(sls_ship_dt::text, 'YYYYMMDD') END,
               CASE WHEN sls_due_dt = 0 OR LENGTH(sls_due_dt::text) <> 8 THEN NULL
                    ELSE TO_DATE(sls_due_dt::text, 'YYYYMMDD') END,
               CASE WHEN sls_sales IS NULL OR sls_sales <= 0
                          OR sls_sales <> sls_quantity * ABS(sls_price)
                    THEN sls_quantity * ABS(sls_price)
                    ELSE sls_sales END,
               sls_quantity,
               CASE WHEN sls_price IS NULL OR sls_price <= 0
                    THEN sls_sales / NULLIF(sls_quantity, 0)
                    ELSE sls_price END
        FROM bronze.crm_sales_details
    """,
    "silver.erp_cust_az12": """
        SELECT CASE WHEN cid LIKE 'NAS%'
                    THEN SUBSTRING(cid FROM 4 FOR CHAR_LENGTH(RTRIM(cid)))
                    ELSE cid END,
               CASE WHEN bdate > CURRENT_DATE THEN NULL ELSE bdate END,
               CASE WHEN UPPER(TRIM(gen)) IN ('F', 'FEMALE') THEN 'Female'
                    WHEN UPPER(TRIM(gen)) IN ('M', 'MALE') THEN 'Male'
                    ELSE 'n/a' END
        FROM bronze.erp_cust_az12
    """,
    "silver.erp_loc_a101": """
        SELECT REPLACE(cid, '-', ''),
               CASE WHEN TRIM(cntry) = 'DE' THEN 'Germany'
                    WHEN TRIM(cntry) IN ('US', 'USA') THEN 'United States'
                    WHEN TRIM(cntry) = '' OR cntry IS NULL THEN 'n/a'
                    ELSE TRIM(cntry) END
        FROM bronze.erp_loc_a101
    """,
    "silver.erp_px_cat_g1v2": """
        SELECT id, cat, subcat, maintenance
        FROM bronze.erp_px_cat_g1v2
    """,
}


class SilverTransformationTests(unittest.TestCase):
    def setUp(self):
        self.connection = connect_test_db(autocommit=True)

    def tearDown(self):
        self.connection.close()

    def assert_matches_original_logic(self, table, columns, reference_sql):
        column_list = ", ".join(columns)
        query = f"""
            WITH expected AS ({reference_sql}),
                 actual AS (SELECT {column_list} FROM {table})
            SELECT COUNT(*) FROM (
                (SELECT * FROM expected
                 EXCEPT ALL
                 SELECT {column_list} FROM actual)
                UNION ALL
                (SELECT {column_list} FROM actual
                 EXCEPT ALL
                 SELECT * FROM expected)
            ) differences
        """
        differences = self.connection.execute(query).fetchone()[0]
        self.assertEqual(differences, 0, f"{table} differs from the original transformation logic")

    def test_all_silver_rows_match_original_sql_logic(self):
        for table, columns in TABLE_COLUMNS.items():
            with self.subTest(table=table):
                self.assert_matches_original_logic(table, columns, REFERENCE_QUERIES[table])

    def test_row_counts_match_expected_source_rules(self):
        for table, expected in EXPECTED_ROWS.items():
            with self.subTest(table=table):
                actual = self.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                self.assertEqual(actual, expected)

    def test_invalid_order_dates_are_null(self):
        actual = self.connection.execute(
            "SELECT COUNT(*) FROM silver.crm_sales_details WHERE sls_order_dt IS NULL"
        ).fetchone()[0]
        self.assertEqual(actual, 19)

    def test_audit_timestamps_are_populated(self):
        for table in TABLE_COLUMNS:
            with self.subTest(table=table):
                missing = self.connection.execute(
                    f"SELECT COUNT(*) FROM {table} WHERE dwh_create_date IS NULL"
                ).fetchone()[0]
                self.assertEqual(missing, 0)

class IsolatedSilverRefreshTests(unittest.TestCase):
    def setUp(self):
        self.schema = f"silver_test_{uuid.uuid4().hex}"
        self.schema_created = False
        with connect_test_db() as connection:
            connection.execute(f"CREATE SCHEMA {self.schema}")
            for table, columns in TABLE_COLUMNS.items():
                table_name = table.split(".")[1]
                connection.execute(
                    f"CREATE TABLE {self.schema}.{table_name} (LIKE {table} INCLUDING DEFAULTS)"
                )
            procedure_sql = (ROOT / "scripts" / "silver" / "proc_load_silver.sql").read_text(
                encoding="utf-8"
            ).replace("silver.", f"{self.schema}.")
            connection.execute(procedure_sql)
        self.schema_created = True

    def tearDown(self):
        if self.schema_created:
            with connect_test_db() as connection:
                connection.execute(f"DROP SCHEMA {self.schema} CASCADE")
                remaining = connection.execute(
                    "SELECT COUNT(*) FROM pg_namespace WHERE nspname = %s", (self.schema,)
                ).fetchone()[0]
                self.assertEqual(remaining, 0)

    def call_refresh(self):
        with connect_test_db() as connection:
            connection.execute(f"CALL {self.schema}.load_silver()")

    def snapshot(self, include_audit=False):
        result = {}
        with connect_test_db() as connection:
            for table, columns in TABLE_COLUMNS.items():
                table_name = table.split(".")[1]
                selected = columns + (("dwh_create_date",) if include_audit else ())
                column_list = ", ".join(selected)
                digest = hashlib.sha256()
                count = 0
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"SELECT {column_list} FROM {self.schema}.{table_name} ORDER BY {column_list}"
                    )
                    for row in cursor:
                        digest.update(json.dumps(row, default=str, separators=(",", ":")).encode())
                        digest.update(b"\n")
                        count += 1
                result[table_name] = (count, digest.hexdigest())
        return result

    def test_isolated_refresh_matches_live_silver_and_reruns_idempotently(self):
        self.call_refresh()
        first = self.snapshot()
        with connect_test_db() as connection:
            for table, columns in TABLE_COLUMNS.items():
                table_name = table.split(".")[1]
                count = connection.execute(
                    f"SELECT COUNT(*) FROM {self.schema}.{table_name}"
                ).fetchone()[0]
                self.assertEqual(count, EXPECTED_ROWS[table])
                column_list = ", ".join(columns)
                differences = connection.execute(f"""
                    SELECT COUNT(*) FROM (
                        (SELECT {column_list} FROM {self.schema}.{table_name}
                         EXCEPT ALL SELECT {column_list} FROM {table})
                        UNION ALL
                        (SELECT {column_list} FROM {table}
                         EXCEPT ALL SELECT {column_list} FROM {self.schema}.{table_name})
                    ) differences
                """).fetchone()[0]
                self.assertEqual(differences, 0, f"{table_name} differs from live Silver output")

        self.call_refresh()
        self.assertEqual(self.snapshot(), first)

    def test_isolated_failed_refresh_rolls_back_all_silver_tables(self):
        self.call_refresh()
        before = self.snapshot(include_audit=True)
        final_table = f"{self.schema}.erp_px_cat_g1v2"
        constraint = f"rollback_probe_{uuid.uuid4().hex}"
        with connect_test_db() as connection:
            connection.execute(
                f"ALTER TABLE {final_table} ADD CONSTRAINT {constraint} CHECK (false) NOT VALID"
            )

        try:
            with self.assertRaises(psycopg.errors.CheckViolation) as failure:
                self.call_refresh()
            self.assertEqual(failure.exception.sqlstate, "23514")
            self.assertEqual(self.snapshot(include_audit=True), before)
        finally:
            with connect_test_db() as connection:
                connection.execute(
                    f"ALTER TABLE {final_table} DROP CONSTRAINT IF EXISTS {constraint}"
                )


if __name__ == "__main__":
    unittest.main()
