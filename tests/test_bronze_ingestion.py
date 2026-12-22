import hashlib
import io
import sys
import unittest
import uuid
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "bronze"))
sys.path.insert(0, str(ROOT / "tests"))
import load_bronze
from db_test_support import assert_target_configuration, connect_test_db

EXPECTED_ROWS = {
    "crm_cust_info": 18494,
    "crm_prd_info": 397,
    "crm_sales_details": 60398,
    "erp_loc_a101": 18484,
    "erp_cust_az12": 18484,
    "erp_px_cat_g1v2": 37,
}


class BronzeCsvContractTests(unittest.TestCase):
    def test_all_source_csvs_match_bronze_column_contracts(self):
        for table in load_bronze.TABLES:
            with self.subTest(file=table["file"]):
                path = ROOT / "datasets" / table["file"]
                self.assertEqual(
                    load_bronze.validate_csv(path, table["columns"]),
                    EXPECTED_ROWS[table["name"].split(".")[1]],
                )

    def test_rejects_csv_with_wrong_header_order(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            path.write_text("second,first\n2,1\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "header"):
                load_bronze.validate_csv(path, ("first", "second"))

    def test_rejects_csv_row_with_wrong_column_count(self):
        from tempfile import TemporaryDirectory

        with TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            path.write_text("first,second\n1\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "column count"):
                load_bronze.validate_csv(path, ("first", "second"))


class BronzeDatabaseIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.settings = load_bronze.database_settings()
        assert_target_configuration(self.settings)
        with connect_test_db():
            pass

        self.schema = f"bronze_test_{uuid.uuid4().hex}"
        self.schema_created = False
        self.tables = tuple(
            {**table, "name": f"{self.schema}.{table['name'].split('.')[1]}"}
            for table in load_bronze.TABLES
        )
        with connect_test_db() as connection:
            connection.execute(f"CREATE SCHEMA {self.schema}")
            for source, target in zip(load_bronze.TABLES, self.tables):
                connection.execute(
                    f"CREATE TABLE {target['name']} (LIKE {source['name']} INCLUDING DEFAULTS)"
                )
        self.schema_created = True

    def tearDown(self):
        if self.schema_created:
            with connect_test_db() as connection:
                connection.execute(f"DROP SCHEMA {self.schema} CASCADE")
                exists = connection.execute(
                    "SELECT COUNT(*) FROM pg_namespace WHERE nspname = %s", (self.schema,)
                ).fetchone()[0]
                self.assertEqual(exists, 0)

    def run_loader(self):
        output = io.StringIO()
        with patch.object(load_bronze, "TABLES", self.tables), patch.object(
            load_bronze, "database_settings", return_value=self.settings
        ), redirect_stdout(output):
            loaded = load_bronze.load_bronze()
        return loaded, output.getvalue()

    def snapshot(self):
        result = {}
        with connect_test_db() as connection:
            for table in self.tables:
                columns = ", ".join(table["columns"])
                digest = hashlib.sha256()
                count = 0
                with connection.cursor() as cursor:
                    cursor.execute(f"SELECT {columns} FROM {table['name']} ORDER BY {columns}")
                    for row in cursor:
                        digest.update(repr(row).encode("utf-8"))
                        digest.update(b"\n")
                        count += 1
                result[table["name"]] = (count, digest.hexdigest())
        return result

    def test_loader_loads_all_source_rows_into_disposable_schema(self):
        loaded, output = self.run_loader()
        self.assertIn("Rejected records: 0", output)
        self.assertEqual(
            loaded,
            {table["name"]: EXPECTED_ROWS[table["name"].split(".")[1]] for table in self.tables},
        )
        self.assertEqual(
            {name: count for name, (count, _) in self.snapshot().items()},
            loaded,
        )

    def test_loader_rerun_is_idempotent_in_disposable_schema(self):
        self.run_loader()
        first = self.snapshot()
        self.run_loader()
        self.assertEqual(self.snapshot(), first)

    def test_loader_failure_rolls_back_all_disposable_tables(self):
        self.run_loader()
        before = self.snapshot()
        final_table = self.tables[-1]["name"]
        constraint = f"rollback_probe_{uuid.uuid4().hex}"
        with connect_test_db() as connection:
            connection.execute(
                f"ALTER TABLE {final_table} ADD CONSTRAINT {constraint} CHECK (false) NOT VALID"
            )

        try:
            with self.assertRaises(psycopg.errors.CheckViolation) as failure:
                self.run_loader()
            self.assertEqual(failure.exception.sqlstate, "23514")
            self.assertEqual(self.snapshot(), before)
        finally:
            with connect_test_db() as connection:
                connection.execute(
                    f"ALTER TABLE {final_table} DROP CONSTRAINT IF EXISTS {constraint}"
                )


if __name__ == "__main__":
    unittest.main()
