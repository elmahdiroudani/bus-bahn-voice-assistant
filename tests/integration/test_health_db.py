from fastapi.testclient import TestClient
from sqlalchemy import URL

from bus_bahn_hotline.api.app import create_app
from bus_bahn_hotline.config import Settings


def test_readiness_ok_against_real_database_as_app_role(
    app_url: URL, migrated_database: URL
) -> None:
    settings = Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        app_env="test",
        database_url=app_url.render_as_string(hide_password=False),
    )

    with TestClient(create_app(settings)) as client:
        response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}
