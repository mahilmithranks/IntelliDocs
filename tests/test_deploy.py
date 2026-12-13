"""Tests for deployment helpers: static UI mounting and optional CORS middleware."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from app.main import mount_frontend_ui


def test_mount_frontend_ui_serves_index_and_assets(tmp_path: Path) -> None:
    """mount_frontend_ui mounts / and /assets when frontend/dist exists and skips when absent."""
    app_no_ui = FastAPI()
    assert mount_frontend_ui(app_no_ui, tmp_path / "missing_dist") is False

    dist_dir = tmp_path / "dist"
    assets_dir = dist_dir / "assets"
    assets_dir.mkdir(parents=True)
    (dist_dir / "index.html").write_text("<html><body><h1>IntelliDocs UI</h1></body></html>", encoding="utf-8")
    (assets_dir / "app.js").write_text("console.log('ok');", encoding="utf-8")

    app_with_ui = FastAPI()

    @app_with_ui.get("/health")
    def _health() -> dict[str, str]:
        return {"status": "ok"}

    assert mount_frontend_ui(app_with_ui, dist_dir) is True

    with TestClient(app_with_ui) as client:
        r_index = client.get("/")
        assert r_index.status_code == 200
        assert "IntelliDocs UI" in r_index.text

        r_asset = client.get("/assets/app.js")
        assert r_asset.status_code == 200
        assert "console.log('ok')" in r_asset.text

        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json() == {"status": "ok"}


def test_cors_origins_env_adds_cors_headers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Setting CORS_ORIGINS adds Access-Control-Allow-Origin headers when needed."""
    import importlib
    import app.main as main_mod
    from app.config import get_settings

    monkeypatch.setenv("CORS_ORIGINS", "https://example-ui.vercel.app")
    monkeypatch.setenv("WARMUP_ON_STARTUP", "false")
    monkeypatch.setenv("MOCK_LLM", "true")
    get_settings.cache_clear()
    try:
        reloaded = importlib.reload(main_mod)
        with TestClient(reloaded.app) as client:
            resp = client.options(
                "/extract",
                headers={
                    "Origin": "https://example-ui.vercel.app",
                    "Access-Control-Request-Method": "POST",
                },
            )
        assert resp.status_code in (200, 204)
        assert resp.headers.get("access-control-allow-origin") == "https://example-ui.vercel.app"
    finally:
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        get_settings.cache_clear()
        importlib.reload(main_mod)
