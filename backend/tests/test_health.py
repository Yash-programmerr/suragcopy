"""Tests for GET /api/v1/health."""


def test_health_endpoint_returns_ok(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200

    body = response.json()
    assert body["status"] == "ok"
    assert "service" in body
    assert "environment" in body


def test_health_endpoint_content_type(client):
    response = client.get("/api/v1/health")
    assert response.headers["content-type"].startswith("application/json")
