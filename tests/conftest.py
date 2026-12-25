import os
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


@pytest.fixture(scope="session")
def deployed():
    """The warehouse item, deployed once to a local SQL Server.

    Skipped without one, except in CI. A suite that skips its only T-SQL tests and still
    goes green says nothing about the T-SQL.
    """
    from matterfab import local_warehouse

    if "MSSQL_SA_PASSWORD" not in os.environ:
        if os.environ.get("CI"):
            pytest.fail("CI has to run the T-SQL tests and MSSQL_SA_PASSWORD is not set")
        pytest.skip("no SQL Server. Set MSSQL_SA_PASSWORD, see the README")
    local_warehouse.deploy()
