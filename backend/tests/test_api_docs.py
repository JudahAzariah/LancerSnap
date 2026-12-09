"""The interactive API docs are off unless a setting turns them on (LS-33).

A tunnel makes the backend public, and the docs list every endpoint.
"""

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

DOC_PATHS = ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"]


def client_with(**settings: object) -> TestClient:
    return TestClient(create_app(Settings(_env_file=None, **settings)))


def test_the_docs_are_off_by_default() -> None:
    assert Settings(_env_file=None).api_docs is False


@pytest.mark.parametrize("path", DOC_PATHS)
def test_no_docs_are_served_when_off(path: str) -> None:
    response = client_with().get(path)
    assert response.status_code == 404
    assert "openapi" not in response.text.lower()


def test_health_still_works_when_the_docs_are_off() -> None:
    response = client_with().get("/health")
    assert response.status_code == 200 and response.json() == {"status": "ok"}


def test_protected_endpoints_still_need_sign_in_when_the_docs_are_off() -> None:
    assert client_with().get("/me").status_code == 401


def test_the_docs_are_served_when_turned_on() -> None:
    client = client_with(api_docs=True)
    assert client.get("/docs").status_code == 200
    assert client.get("/redoc").status_code == 200
    spec = client.get("/openapi.json")
    assert spec.status_code == 200 and "/reports" in spec.json()["paths"]


def test_the_setting_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_DOCS", "true")
    assert Settings(_env_file=None).api_docs is True


def test_the_security_matrix_still_sees_every_endpoint_when_the_docs_are_off() -> None:
    # The security matrix reads the schema in code, not from /openapi.json.
    spec = create_app(Settings(_env_file=None)).openapi()
    assert "/reports" in spec["paths"] and "/health" in spec["paths"]
