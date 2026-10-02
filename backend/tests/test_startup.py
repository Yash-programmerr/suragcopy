"""Tests that the FastAPI app builds and starts cleanly."""

from fastapi import FastAPI


def test_app_is_created(app):
    assert isinstance(app, FastAPI)


def test_app_has_title_and_version(app):
    assert app.title
    assert app.version == "0.1.0"


def test_docs_endpoint_available(client):
    response = client.get("/docs")
    assert response.status_code == 200
