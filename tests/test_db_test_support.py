import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from db_test_support import assert_target_configuration, assert_target_identity, connect_test_db


class DatabaseTargetGuardTests(unittest.TestCase):
    def test_accepts_only_expected_database_and_role_configuration(self):
        assert_target_configuration({"dbname": "dwh_test", "user": "dwh_test_user"})

    def test_rejects_unexpected_database_before_connecting(self):
        with self.assertRaisesRegex(RuntimeError, "dwh_test"):
            assert_target_configuration({"dbname": "postgres", "user": "dwh_test_user"})

    def test_rejects_unexpected_role_before_connecting(self):
        with self.assertRaisesRegex(RuntimeError, "dwh_test_user"):
            assert_target_configuration({"dbname": "dwh_test", "user": "postgres"})

    def test_rejects_unexpected_server_identity(self):
        with self.assertRaisesRegex(RuntimeError, "target"):
            assert_target_identity("dwh_test", "another_role")

    def test_connects_only_to_the_verified_test_target(self):
        with connect_test_db() as connection:
            self.assertEqual(
                connection.execute("SELECT current_database(), current_user").fetchone(),
                ("dwh_test", "dwh_test_user"),
            )

    def test_wrong_configuration_is_rejected_before_driver_connect(self):
        with patch("db_test_support.database_settings", return_value={"dbname": "other", "user": "dwh_test_user"}), patch(
            "db_test_support.psycopg.connect"
        ) as driver_connect:
            with self.assertRaises(RuntimeError):
                connect_test_db()
        driver_connect.assert_not_called()

    def test_wrong_server_identity_closes_the_connection(self):
        connection = Mock()
        connection.execute.return_value.fetchone.return_value = ("dwh_test", "other_role")
        with patch(
            "db_test_support.database_settings",
            return_value={"dbname": "dwh_test", "user": "dwh_test_user"},
        ), patch("db_test_support.psycopg.connect", return_value=connection):
            with self.assertRaises(RuntimeError):
                connect_test_db()
        connection.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
