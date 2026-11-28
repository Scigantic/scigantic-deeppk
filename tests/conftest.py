import os

import pytest


def pytest_collection_modifyitems(config, items):
    """Skip tests marked `live` unless asked for.

    Live tests hit the Deep-PK API or the S3 mirror. Run them with
    `pytest -m live` or `SCIGANTIC_DEEPPK_LIVE=1 pytest`.
    """
    if os.environ.get("SCIGANTIC_DEEPPK_LIVE") or "live" in (config.getoption("-m") or ""):
        return
    skip = pytest.mark.skip(reason="live network test; use -m live or SCIGANTIC_DEEPPK_LIVE=1")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)
