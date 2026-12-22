import sys
from pathlib import Path
from typing import Mapping

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "bronze"))
from load_bronze import database_settings

EXPECTED_DATABASE = "dwh_test"
EXPECTED_ROLE = "dwh_test_user"


def assert_target_configuration(settings: Mapping[str, object]) -> None:
    if settings.get("dbname") != EXPECTED_DATABASE or settings.get("user") != EXPECTED_ROLE:
        raise RuntimeError("Tests require PGDATABASE=dwh_test and PGUSER=dwh_test_user; no connection made.")


def assert_target_identity(database: str, role: str) -> None:
    if (database, role) != (EXPECTED_DATABASE, EXPECTED_ROLE):
        raise RuntimeError("Connected PostgreSQL identity is outside the approved test target.")


def connect_test_db(*, autocommit: bool = False) -> psycopg.Connection:
    settings = database_settings()
    assert_target_configuration(settings)
    connection = psycopg.connect(**settings, autocommit=autocommit)
    try:
        assert_target_identity(*connection.execute("SELECT current_database(), current_user").fetchone())
    except Exception:
        connection.close()
        raise
    return connection
