"""Each test gets a database of its own on the server `CEREBRO_TEST_POSTGRES` names, dropped after it. With no server
named, the tests are skipped."""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

SERVER = "CEREBRO_TEST_POSTGRES"  # a connection string to a database the tests may create others from


@pytest.fixture
def dsn() -> Iterator[str]:
    """The connection string of a new, empty database."""
    server = os.environ.get(SERVER, "")
    if not server:
        pytest.skip(f"{SERVER} names no Postgres server to test on")
    name = f"cerebro_test_{uuid.uuid4().hex[:12]}"
    with psycopg.connect(server, autocommit=True) as db:
        db.execute(f'create database "{name}"')
    yield make_conninfo(server, dbname=name)
    with psycopg.connect(server, autocommit=True) as db:
        db.execute(f'drop database "{name}" with (force)')
