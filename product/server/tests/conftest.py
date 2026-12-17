import pytest
from fastapi.testclient import TestClient

from boxgrid import db
from boxgrid.main import create_app


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BOXGRID_DB", str(tmp_path / "test.db"))
    app = create_app()
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def conn(tmp_path):
    c = db.connect(tmp_path / "unit.db")
    db.init_db(c)
    yield c
    c.close()
