"""Real PostgreSQL integration checks; run with RUN_DB_TESTS=1."""

import os

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.database import get_sync_db_session, get_sync_session_factory
from app.main import create_app
from app.models import User

pytestmark = pytest.mark.skipif(os.getenv("RUN_DB_TESTS") != "1", reason="Set RUN_DB_TESTS=1 against a migrated local database")


def test_owned_projects_investigations_and_geometry():
    engine = get_sync_session_factory().kw["bind"]
    with engine.connect() as connection:
        outer = connection.begin()
        session = Session(bind=connection, join_transaction_mode="create_savepoint")
        app = create_app()
        app.dependency_overrides[get_sync_db_session] = lambda: session
        try:
            with TestClient(app) as client:
                assert client.get("/api/v1/projects").status_code == 401
                session.add(User(email="pilot@example.org", password_hash=PasswordHasher().hash("strong-local-password")))
                session.commit()
                signup = client.post("/api/v1/auth/login", json={"email": "pilot@example.org", "password": "strong-local-password"})
                assert signup.status_code == 200, signup.text
                assert client.get("/api/v1/auth/me").json()["email"] == "pilot@example.org"

                project_response = client.post("/api/v1/projects", json={"name": "Mumbai pilot"})
                assert project_response.status_code == 201, project_response.text
                project_id = project_response.json()["id"]
                aoi_geom = {"type": "Polygon", "coordinates": [[[72.91, 19.04], [72.92, 19.04], [72.92, 19.05], [72.91, 19.05], [72.91, 19.04]]]}
                aoi_response = client.post(f"/api/v1/projects/{project_id}/aois", json={"name": "Creek", "geometry": aoi_geom})
                assert aoi_response.status_code == 201, aoi_response.text
                aoi_id = aoi_response.json()["id"]
                assert 0 < aoi_response.json()["area_km2"] < 100
                assert len(client.get(f"/api/v1/projects/{project_id}/aois").json()) == 1
                invalid = client.post(f"/api/v1/projects/{project_id}/aois", json={"name": "Bad", "geometry": {"type": "Point", "coordinates": [72.91, 19.04]}})
                assert invalid.status_code == 422

                created = client.post(f"/api/v1/projects/{project_id}/investigations", json={"name": "Construction", "query": "recent development", "aoi_id": aoi_id})
                assert created.status_code == 201, created.text
                inv_id = created.json()["id"]
                assert created.json()["status"] == "ready"
                assert client.put(f"/api/v1/investigations/{inv_id}/saved").json()["saved"] is True
                assert client.get("/api/v1/investigations").json()[0]["id"] == inv_id

                # Different account has no access, even with valid resource IDs.
                other = User(email="other@example.org", password_hash=PasswordHasher().hash("other-local-password"))
                session.add(other)
                session.commit()
                client.post("/api/v1/auth/logout")
                assert client.post("/api/v1/auth/login", json={"email": "other@example.org", "password": "other-local-password"}).status_code == 200
                assert client.get(f"/api/v1/projects/{project_id}").status_code == 404
                assert client.get(f"/api/v1/investigations/{inv_id}").status_code == 404
                assert client.get("/api/v1/projects").json() == []
        finally:
            session.close()
            outer.rollback()
