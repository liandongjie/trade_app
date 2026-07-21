from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import Base


@pytest.fixture
def app_factory(tmp_path: Path):
    apps = []

    def factory(*, demo_mode: bool = True):
        database_path = tmp_path / f"test-{len(apps)}.db"
        settings = Settings(
            app_env="test",
            demo_mode=demo_mode,
            database_url=f"sqlite:///{database_path.as_posix()}",
            business_timezone="Asia/Shanghai",
            _env_file=None,
        )
        app = create_app(settings)
        Base.metadata.create_all(app.state.database.engine)
        apps.append(app)
        return app

    yield factory

    for app in apps:
        app.state.database.engine.dispose()


@pytest.fixture
def client(app_factory):
    app = app_factory()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def fixed_client(client: TestClient):
    response = client.post("/api/v1/demo/scenarios/fixed")
    assert response.status_code == 200, response.text
    return client

