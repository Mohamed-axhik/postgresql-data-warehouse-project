"""Validate and load the six source CSVs into PostgreSQL's bronze layer."""

import csv
import os
import time
from pathlib import Path

import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]

TABLES = (
    {
        "name": "bronze.crm_cust_info",
        "file": "source_crm/cust_info.csv",
        "columns": (
            "cst_id", "cst_key", "cst_firstname", "cst_lastname",
            "cst_marital_status", "cst_gndr", "cst_create_date",
        ),
    },
    {
        "name": "bronze.crm_prd_info",
        "file": "source_crm/prd_info.csv",
        "columns": ("prd_id", "prd_key", "prd_nm", "prd_cost", "prd_line", "prd_start_dt", "prd_end_dt"),
    },
    {
        "name": "bronze.crm_sales_details",
        "file": "source_crm/sales_details.csv",
        "columns": (
            "sls_ord_num", "sls_prd_key", "sls_cust_id", "sls_order_dt",
            "sls_ship_dt", "sls_due_dt", "sls_sales", "sls_quantity", "sls_price",
        ),
    },
    {
        "name": "bronze.erp_loc_a101",
        "file": "source_erp/LOC_A101.csv",
        "columns": ("cid", "cntry"),
    },
    {
        "name": "bronze.erp_cust_az12",
        "file": "source_erp/CUST_AZ12.csv",
        "columns": ("cid", "bdate", "gen"),
    },
    {
        "name": "bronze.erp_px_cat_g1v2",
        "file": "source_erp/PX_CAT_G1V2.csv",
        "columns": ("id", "cat", "subcat", "maintenance"),
    },
)


def validate_csv(path: Path, columns: tuple[str, ...]) -> int:
    """Check the ordered header and every row width; return the data-row count."""
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise ValueError(f"{path}: missing CSV header") from exc

        if tuple(value.casefold() for value in header) != columns:
            raise ValueError(f"{path}: header does not match expected column order {columns}")

        row_count = 0
        for row in reader:
            if len(row) != len(columns):
                raise ValueError(
                    f"{path}: line {reader.line_num} has the wrong column count ({len(row)}); expected {len(columns)}"
                )
            row_count += 1
    return row_count


def database_settings() -> dict[str, str | int]:
    load_dotenv(ROOT / ".env")
    required = ("PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD")
    missing = [key for key in required if not os.getenv(key)]
    if missing:
        raise RuntimeError(f"Set these connection values in the local .env file: {', '.join(missing)}")
    return {
        "host": os.environ["PGHOST"],
        "port": int(os.environ["PGPORT"]),
        "dbname": os.environ["PGDATABASE"],
        "user": os.environ["PGUSER"],
        "password": os.environ["PGPASSWORD"],
    }


def load_bronze() -> dict[str, int]:
    sources = []
    for table in TABLES:
        path = ROOT / "datasets" / table["file"]
        sources.append((table, path, validate_csv(path, table["columns"])))

    loaded = {}
    started = time.monotonic()
    with psycopg.connect(**database_settings()) as connection:
        with connection.cursor() as cursor:
            for table, path, expected_rows in sources:
                cursor.execute(f"TRUNCATE TABLE {table['name']}")
                column_list = ", ".join(table["columns"])
                copy_sql = (
                    f"COPY {table['name']} ({column_list}) "
                    "FROM STDIN WITH (FORMAT CSV, HEADER TRUE)"
                )
                with path.open("rb") as source, cursor.copy(copy_sql) as copy:
                    while chunk := source.read(1024 * 1024):
                        copy.write(chunk)

                cursor.execute(f"SELECT COUNT(*) FROM {table['name']}")
                actual_rows = cursor.fetchone()[0]
                if actual_rows != expected_rows:
                    raise RuntimeError(
                        f"{table['name']}: loaded {actual_rows} rows; expected {expected_rows}"
                    )
                loaded[table["name"]] = actual_rows

    for table_name, row_count in loaded.items():
        print(f"{table_name}: {row_count} rows")
    print("Rejected records: 0 (strict COPY; any invalid row aborts and rolls back the batch)")
    print(f"Bronze load committed in {time.monotonic() - started:.2f} seconds")
    return loaded


if __name__ == "__main__":
    load_bronze()
