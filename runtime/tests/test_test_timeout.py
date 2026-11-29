"""TEST_TIMEOUT_SECONDS configuration (visible-test timeout)."""

import os
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from contracts.config import DEFAULT_TEST_TIMEOUT_SECONDS, test_timeout_seconds


class TestTimeoutConfigTests(unittest.TestCase):
    def value(self, raw):
        environment = {} if raw is None else {"TEST_TIMEOUT_SECONDS": raw}
        with mock.patch.dict(os.environ, environment, clear=True), \
             mock.patch("contracts.config.load_env"):
            return test_timeout_seconds()

    def test_default_is_sixty(self):
        self.assertEqual(DEFAULT_TEST_TIMEOUT_SECONDS, 60)
        self.assertEqual(self.value(None), 60)

    def test_environment_overrides_default(self):
        self.assertEqual(self.value("30"), 30)
        self.assertEqual(self.value("45.5"), 45.5)

    def test_invalid_values_are_rejected(self):
        for raw in ("0", "-1", "not-a-number"):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    self.value(raw)


if __name__ == "__main__":
    unittest.main()
