import socket
import threading
import time
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from bus_bahn_hotline.api.app import create_app
from bus_bahn_hotline.config import Settings

SECRET = "synthetic-secret-123"


def make_settings(port: int, timeout: float = 2.0) -> Settings:
    return Settings(
        _env_file=None,  # pyright: ignore[reportCallIssue]
        app_env="test",
        database_url=f"postgresql+asyncpg://bbh_app:{SECRET}@127.0.0.1:{port}/bbh",
        db_ready_timeout_seconds=timeout,
    )


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


@pytest.fixture
def stalled_server_port() -> Iterator[int]:
    """A TCP server that accepts connections but never speaks the PostgreSQL protocol."""
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen()
    port: int = server.getsockname()[1]
    accepted: list[socket.socket] = []
    stop = threading.Event()

    def accept_loop() -> None:
        server.settimeout(0.1)
        while not stop.is_set():
            try:
                conn, _ = server.accept()
                accepted.append(conn)
            except TimeoutError:
                continue

    thread = threading.Thread(target=accept_loop, daemon=True)
    thread.start()
    yield port
    stop.set()
    thread.join()
    for conn in accepted:
        conn.close()
    server.close()


def test_liveness_ok_without_database() -> None:
    with TestClient(create_app(make_settings(free_port()))) as client:
        response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_503_when_database_unreachable() -> None:
    with TestClient(create_app(make_settings(free_port()))) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "checks": {"database": "unavailable"}}
    assert SECRET not in response.text
    assert "127.0.0.1" not in response.text


def test_readiness_times_out_on_stalled_database(stalled_server_port: int) -> None:
    timeout = 0.5
    with TestClient(create_app(make_settings(stalled_server_port, timeout))) as client:
        started = time.monotonic()
        response = client.get("/health/ready")
        elapsed = time.monotonic() - started

    assert response.status_code == 503
    assert elapsed < timeout + 1.0


def test_openapi_docs_disabled_in_production() -> None:
    settings = make_settings(free_port()).model_copy(update={"app_env": "production"})

    with TestClient(create_app(settings)) as client:
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404
