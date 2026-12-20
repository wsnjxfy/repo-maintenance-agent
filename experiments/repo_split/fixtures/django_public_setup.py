"""Use the checkout's own public test setup before pytest imports admin_docs."""

import os
from pathlib import Path
import sys


def pytest_configure(config):
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root / "tests"))
    os.environ["DJANGO_SETTINGS_MODULE"] = "test_sqlite"
    import django
    import runtests

    if not Path(django.__file__).resolve().is_relative_to(root / "django"):
        raise RuntimeError("Django must be imported from the visible checkout")
    runtests.setup(0, ["admin_docs"], 1, None, None)
