import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session")
def spark(tmp_path_factory):
    from matterfab import local_spark

    s = local_spark.session(str(tmp_path_factory.mktemp("warehouse")))
    yield s
    s.stop()
