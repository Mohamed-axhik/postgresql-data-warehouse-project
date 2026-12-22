import hashlib
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "bronze"))
sys.path.insert(0, str(ROOT / "tests"))
from db_test_support import connect_test_db

COLUMNS = {
    "gold.dim_customers": (
        "customer_key", "customer_id", "customer_number", "first_name", "last_name",
        "country", "marital_status", "gender", "birthdate", "create_date",
    ),
    "gold.dim_products": (
        "product_key", "product_id", "product_number", "product_name", "category_id",
        "category", "subcategory", "maintenance", "cost", "product_line", "start_date",
    ),
    "gold.fact_sales": (
        "order_number", "product_key", "customer_key", "order_date", "shipping_date",
        "due_date", "sales_amount", "quantity", "price",
    ),
}

REFERENCE_QUERIES = {
    "gold.dim_customers": """
        SELECT ROW_NUMBER() OVER (ORDER BY cst_id),
               ci.cst_id, ci.cst_key, ci.cst_firstname, ci.cst_lastname,
               la.cntry, ci.cst_marital_status,
               CASE WHEN ci.cst_gndr <> 'n/a' THEN ci.cst_gndr
                    ELSE COALESCE(ca.gen, 'n/a') END,
               ca.bdate, ci.cst_create_date
        FROM silver.crm_cust_info ci
        LEFT JOIN silver.erp_cust_az12 ca ON ci.cst_key = ca.cid
        LEFT JOIN silver.erp_loc_a101 la ON ci.cst_key = la.cid
    """,
    "gold.dim_products": """
        SELECT ROW_NUMBER() OVER (ORDER BY pn.prd_start_dt, pn.prd_key),
               pn.prd_id, pn.prd_key, pn.prd_nm, pn.cat_id,
               pc.cat, pc.subcat, pc.maintenance, pn.prd_cost, pn.prd_line, pn.prd_start_dt
        FROM silver.crm_prd_info pn
        LEFT JOIN silver.erp_px_cat_g1v2 pc ON pn.cat_id = pc.id
        WHERE pn.prd_end_dt IS NULL
    """,
    "gold.fact_sales": """
        SELECT sd.sls_ord_num, pr.product_key, cu.customer_key,
               sd.sls_order_dt, sd.sls_ship_dt, sd.sls_due_dt,
               sd.sls_sales, sd.sls_quantity, sd.sls_price
        FROM silver.crm_sales_details sd
        LEFT JOIN gold.dim_products pr ON sd.sls_prd_key = pr.product_number
        LEFT JOIN gold.dim_customers cu ON sd.sls_cust_id = cu.customer_id
    """,
}


class GoldModelTests(unittest.TestCase):
    def setUp(self):
        self.connection = connect_test_db(autocommit=True)

    def tearDown(self):
        self.connection.close()

    def assert_matches_reference(self, view):
        columns = ", ".join(COLUMNS[view])
        query = f"""
            WITH expected AS ({REFERENCE_QUERIES[view]}),
                 actual AS (SELECT {columns} FROM {view})
            SELECT COUNT(*) FROM (
                (SELECT * FROM expected EXCEPT ALL SELECT {columns} FROM actual)
                UNION ALL
                (SELECT {columns} FROM actual EXCEPT ALL SELECT * FROM expected)
            ) differences
        """
        differences = self.connection.execute(query).fetchone()[0]
        self.assertEqual(differences, 0, f"{view} differs from the original Gold projection")

    def test_gold_objects_are_regular_views_and_match_original_projection(self):
        actual = dict(self.connection.execute("""
            SELECT table_name, table_type
            FROM information_schema.tables
            WHERE table_schema = 'gold'
        """).fetchall())
        self.assertEqual(actual, {
            "dim_customers": "VIEW",
            "dim_products": "VIEW",
            "fact_sales": "VIEW",
        })
        for view in COLUMNS:
            with self.subTest(view=view):
                self.assert_matches_reference(view)

    def test_dimension_logical_keys_are_unique_and_row_counts_match(self):
        expected = {"gold.dim_customers": 18484, "gold.dim_products": 295}
        key_columns = {"gold.dim_customers": "customer_key", "gold.dim_products": "product_key"}
        for view, expected_rows in expected.items():
            with self.subTest(view=view):
                key = key_columns[view]
                count, distinct_keys, null_keys = self.connection.execute(
                    f"SELECT COUNT(*), COUNT(DISTINCT {key}), COUNT(*) FILTER (WHERE {key} IS NULL) FROM {view}"
                ).fetchone()
                self.assertEqual(count, expected_rows)
                self.assertEqual(distinct_keys, count)
                self.assertEqual(null_keys, 0)

    def test_fact_preserves_one_row_per_silver_sales_detail_and_matches_aggregates(self):
        actual = self.connection.execute("""
            SELECT COUNT(*), SUM(sales_amount), SUM(quantity)
            FROM gold.fact_sales
        """).fetchone()
        source = self.connection.execute("""
            SELECT COUNT(*), SUM(sls_sales), SUM(sls_quantity)
            FROM silver.crm_sales_details
        """).fetchone()
        self.assertEqual(actual, source)
        self.assertEqual(actual, (60398, 29356250, 60423))

        unmatched = self.connection.execute("""
            SELECT COUNT(*)
            FROM gold.fact_sales f
            LEFT JOIN gold.dim_customers c ON f.customer_key = c.customer_key
            LEFT JOIN gold.dim_products p ON f.product_key = p.product_key
            WHERE c.customer_key IS NULL OR p.product_key IS NULL
        """).fetchone()[0]
        self.assertEqual(unmatched, 0)

        null_facts = self.connection.execute("""
            SELECT COUNT(*) FROM gold.fact_sales
            WHERE order_number IS NULL OR product_key IS NULL OR customer_key IS NULL
               OR sales_amount IS NULL OR quantity IS NULL OR price IS NULL
        """).fetchone()[0]
        self.assertEqual(null_facts, 0)

    def test_only_approved_gold_nulls_are_present(self):
        customer_nulls = self.connection.execute("""
            SELECT COUNT(*) FILTER (WHERE birthdate IS NULL),
                   COUNT(*) FILTER (WHERE country IS NULL OR gender IS NULL)
            FROM gold.dim_customers
        """).fetchone()
        self.assertEqual(customer_nulls, (16, 0))

        category_nulls = self.connection.execute("""
            SELECT COUNT(*) FILTER (
                       WHERE category IS NULL OR subcategory IS NULL OR maintenance IS NULL
                   ),
                   COUNT(*) FILTER (WHERE category_id = 'CO_PE'
                                     AND category IS NULL AND subcategory IS NULL AND maintenance IS NULL)
            FROM gold.dim_products
        """).fetchone()
        self.assertEqual(category_nulls, (7, 7))

    def test_fact_has_no_duplicate_full_grain_records(self):
        columns = ", ".join(COLUMNS["gold.fact_sales"])
        duplicates = self.connection.execute(f"""
            SELECT COUNT(*) FROM (
                SELECT {columns} FROM gold.fact_sales
                GROUP BY {columns}
                HAVING COUNT(*) > 1
            ) repeated
        """).fetchone()[0]
        self.assertEqual(duplicates, 0)


class IsolatedGoldDdlRerunTests(unittest.TestCase):
    def setUp(self):
        self.schema = f"gold_test_{uuid.uuid4().hex}"
        self.schema_created = False
        self.apply_gold_ddl()
        self.schema_created = True

    def tearDown(self):
        if self.schema_created:
            with connect_test_db() as connection:
                connection.execute(f"DROP SCHEMA {self.schema} CASCADE")
                remaining = connection.execute(
                    "SELECT COUNT(*) FROM pg_namespace WHERE nspname = %s", (self.schema,)
                ).fetchone()[0]
                self.assertEqual(remaining, 0)

    def apply_gold_ddl(self):
        sql = (ROOT / "scripts" / "gold" / "ddl_gold.sql").read_text(encoding="utf-8")
        sql = sql.replace("CREATE SCHEMA IF NOT EXISTS gold;", f"CREATE SCHEMA IF NOT EXISTS {self.schema};")
        sql = sql.replace("gold.", f"{self.schema}.")
        with connect_test_db() as connection:
            for statement in sql.split(";"):
                if statement.strip():
                    connection.execute(statement)

    def view_definitions(self):
        views = ("dim_customers", "dim_products", "fact_sales")
        with connect_test_db() as connection:
            return {
                view: connection.execute(
                    "SELECT pg_get_viewdef(%s::regclass, true)", (f"{self.schema}.{view}",)
                ).fetchone()[0]
                for view in views
            }

    def view_snapshot(self):
        snapshot = {}
        with connect_test_db() as connection:
            for live_view, columns in COLUMNS.items():
                view = live_view.split(".")[1]
                column_list = ", ".join(columns)
                digest = hashlib.sha256()
                count = 0
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"SELECT {column_list} FROM {self.schema}.{view} ORDER BY {column_list}"
                    )
                    for row in cursor:
                        digest.update(repr(row).encode("utf-8"))
                        digest.update(b"\n")
                        count += 1
                snapshot[view] = (count, digest.hexdigest())
        return snapshot

    def test_gold_ddl_rerun_preserves_definitions_and_reconciles_to_live_views(self):
        before_definitions = self.view_definitions()
        before_rows = self.view_snapshot()
        self.apply_gold_ddl()
        self.assertEqual(self.view_definitions(), before_definitions)
        self.assertEqual(self.view_snapshot(), before_rows)

        with connect_test_db() as connection:
            for live_view, columns in COLUMNS.items():
                test_view = f"{self.schema}.{live_view.split('.')[1]}"
                column_list = ", ".join(columns)
                differences = connection.execute(f"""
                    SELECT COUNT(*) FROM (
                        (SELECT {column_list} FROM {test_view}
                         EXCEPT ALL SELECT {column_list} FROM {live_view})
                        UNION ALL
                        (SELECT {column_list} FROM {live_view}
                         EXCEPT ALL SELECT {column_list} FROM {test_view})
                    ) differences
                """).fetchone()[0]
                self.assertEqual(differences, 0, f"{test_view} differs from {live_view}")


if __name__ == "__main__":
    unittest.main()
