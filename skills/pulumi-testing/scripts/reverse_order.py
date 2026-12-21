"""pytest plugin: reverse collected test order to check test isolation.

    PYTHONPATH=<skill>/scripts python -m pytest tests -p reverse_order -q

The hook is marked ``trylast`` so the project's ``conftest.py`` sees the full
collection before the order is reversed. The plugin is loaded via ``-p`` before
``conftest.py``, so it imports neither the project config nor modules.
"""

import pytest


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    items.reverse()
