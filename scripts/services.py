"""Create and remove only per-run test databases on the local Docker services."""

import os
from contextlib import contextmanager
from uuid import uuid4

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

from shramii.store import Dispatch


@contextmanager
def live_test_store():
    url = make_url(os.environ["TEST_DATABASE_URL"])
    uri = os.environ["TEST_MONGODB_URI"]
    if url.get_backend_name() != "postgresql" or not uri.startswith("mongodb://"):
        raise ValueError("Integration checks require PostgreSQL and MongoDB")
    name = "shramii_test_" + uuid4().hex
    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            version = connection.exec_driver_sql("SELECT version()").scalar_one()
            if not version.startswith("PostgreSQL ") or "pglite" in version.lower():
                raise RuntimeError("The integration checks need a native PostgreSQL server")
            connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
            try:
                db = Dispatch(url.set(database=name), "rules", uri, mongo_database=name)
                client = db.mongo.database.client
                try:
                    client.admin.command("ping")
                    yield db
                finally:
                    db.engine.dispose()
                    try:
                        client.drop_database(name)
                    finally:
                        client.close()
            finally:
                connection.exec_driver_sql(f'DROP DATABASE "{name}"')
    finally:
        admin.dispose()
