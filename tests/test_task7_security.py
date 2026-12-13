"""Task 7: authentication, ingestion allowlist, production guard, CORS."""

import asyncio
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from api.core import ingest_policy as policy
from api.core.config import (
    Settings,
    cors_settings,
    enforce_production_settings,
    production_config_problems,
    settings,
)
from api.core.exceptions import InvalidDocumentRefError
from api.core.security import create_access_token

# ── allowlist and local paths ────────────────────────────────────────────────

DOMAINS = ["skcet.ac.in", "tneaonline.org"]


@pytest.mark.parametrize(
    "host, ok",
    [
        ("skcet.ac.in", True),
        ("www.skcet.ac.in", True),
        ("SKCET.AC.IN.", True),
        ("evilskcet.ac.in", False),
        ("skcet.ac.in.evil.com", False),
        ("169.254.169.254", False),
        ("localhost", False),
    ],
)
def test_is_allowed_host(host, ok):
    assert policy.is_allowed_host(host, DOMAINS) is ok


@pytest.fixture
def allow(monkeypatch):
    monkeypatch.setattr(settings, "INGEST_ALLOWED_DOMAINS", ",".join(DOMAINS))


@pytest.mark.parametrize(
    "url",
    [
        "https://skcet.ac.in/cutoffs.pdf",
        "https://www.tneaonline.org/a/b.pdf",
        "https://skcet.ac.in:443/x.pdf",
    ],
)
def test_validate_remote_url_accepts(allow, url):
    assert policy.validate_remote_url(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "http://skcet.ac.in/cutoffs.pdf",  # not https
        "https://example.com/x.pdf",  # not allowlisted
        "https://user:pw@skcet.ac.in/x.pdf",  # credentials
        "https://skcet.ac.in:8443/x.pdf",  # non-default port
        "file:///etc/passwd",
        "https://169.254.169.254/latest/meta-data",
    ],
)
def test_validate_remote_url_rejects(allow, url):
    with pytest.raises(InvalidDocumentRefError):
        policy.validate_remote_url(url)


def test_local_paths_confined_to_data(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    (data / "kb.pdf").write_bytes(b"%PDF")
    (tmp_path / "secret.txt").write_text("x")
    os.symlink(tmp_path / "secret.txt", data / "link.txt")
    monkeypatch.chdir(tmp_path)

    assert policy.validate_local_path("data/kb.pdf").endswith("data/kb.pdf")
    assert policy.validate_local_path(str(data / "kb.pdf"))
    for bad in ("secret.txt", "data/../secret.txt", "data/link.txt", "/etc/passwd"):
        with pytest.raises(InvalidDocumentRefError):
            policy.validate_local_path(bad)


def test_document_service_rejects_before_fetching(allow):
    from api.services import document_service as ds

    with pytest.raises(InvalidDocumentRefError):
        ds._fetch_from_url("http://skcet.ac.in/x.pdf")
    with pytest.raises(InvalidDocumentRefError):
        ds._fetch_from_local_path("/etc/hostname.txt")


def test_redirect_to_disallowed_host_rejected(allow):
    from api.services.document_service import _AllowlistRedirectHandler

    with pytest.raises(InvalidDocumentRefError):
        _AllowlistRedirectHandler().redirect_request(
            None, None, 302, "Found", {}, "http://169.254.169.254/"
        )


def test_scraper_rechecks_redirects(allow, monkeypatch):
    from api.services import web_scraper

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "https://example.com/"})

    real_client = httpx.AsyncClient

    def client_factory(**kwargs):
        kwargs.pop("verify", None)
        return real_client(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(web_scraper.httpx, "AsyncClient", client_factory)
    with pytest.raises(InvalidDocumentRefError):
        asyncio.run(web_scraper.fetch_web_page_and_links("https://skcet.ac.in/"))


# ── endpoint authentication ──────────────────────────────────────────────────


def _token(role):
    claims = {"role": role, "email": f"{role}@example.com"}
    if role == "college":
        claims["college_id"] = 1
    return {"Authorization": f"Bearer {create_access_token(claims)}"}


@pytest.fixture
def client():
    from api.core.database import get_db
    from api.main import app

    async def no_db():
        yield None

    app.dependency_overrides[get_db] = no_db
    yield TestClient(app)
    app.dependency_overrides.clear()


ADMIN_ONLY = [
    ("post", "/documents/process", {"document_ref": "data/x.pdf"}),
    ("delete", "/documents/1", None),
    ("post", "/cutoffs/seed", None),
    ("get", "/escalations", None),
    ("post", "/escalations/1/reply", {"message": "hi"}),
    ("patch", "/escalations/1/status", {"status": "resolved"}),
    ("patch", "/escalations/1/resolve", None),
    ("get", "/analytics/summary", None),
    ("get", "/analytics/conversations", None),
    ("get", "/analytics/conversations/1", None),
]


@pytest.mark.parametrize("method, path, body", ADMIN_ONLY)
def test_admin_endpoints_require_token(client, method, path, body):
    kwargs = {"json": body} if body is not None else {}
    assert getattr(client, method)(path, **kwargs).status_code == 401


@pytest.mark.parametrize("method, path, body", ADMIN_ONLY)
def test_admin_endpoints_reject_college_role(client, method, path, body):
    kwargs = {"json": body} if body is not None else {}
    resp = getattr(client, method)(path, headers=_token("college"), **kwargs)
    assert resp.status_code == 403


def test_scrape_requires_login_and_allowlisted_url(client, allow):
    body = {"urls": ["https://example.com"], "college_name": "X"}
    assert client.post("/documents/scrape", json=body).status_code == 401
    # college accounts may scrape (portal Brochures page), but only allowlisted
    # https URLs; rejected before any network access
    resp = client.post("/documents/scrape", json=body, headers=_token("college"))
    assert resp.status_code == 422
    resp = client.post(
        "/documents/scrape",
        json={"urls": ["http://skcet.ac.in"], "college_name": "X"},
        headers=_token("admin"),
    )
    assert resp.status_code == 422


def test_admin_process_outside_data_is_422(client):
    resp = client.post(
        "/documents/process",
        json={"document_ref": "/etc/passwd.txt"},
        headers=_token("admin"),
    )
    assert resp.status_code == 422


def test_public_endpoints_stay_public(client):
    assert client.get("/health").status_code == 200


# ── production guard and CORS ────────────────────────────────────────────────


def test_defaults_are_flagged_for_production():
    problems = production_config_problems(Settings(_env_file=None))
    assert len(problems) == 3


def test_production_refuses_defaults_without_leaking_values():
    cfg = Settings(_env_file=None, ENVIRONMENT="production")
    with pytest.raises(RuntimeError) as err:
        enforce_production_settings(cfg)
    assert Settings.model_fields["ADMIN_PASSWORD"].default not in str(err.value)
    assert Settings.model_fields["JWT_SECRET_KEY"].default not in str(err.value)


def test_production_starts_when_configured():
    cfg = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        JWT_SECRET_KEY="a-long-random-test-secret",
        ADMIN_PASSWORD="another-test-value",
        WHATSAPP_APP_SECRET="test-app-secret",
    )
    enforce_production_settings(cfg)  # no exception


def test_development_is_not_blocked():
    enforce_production_settings(Settings(_env_file=None, ENVIRONMENT="development"))


def test_cors_never_wildcard_with_credentials():
    assert cors_settings(Settings(_env_file=None)) == {
        "allow_origins": ["*"],
        "allow_credentials": False,
    }
    cfg = Settings(_env_file=None, CORS_ALLOWED_ORIGINS="https://a.example, https://b")
    assert cors_settings(cfg) == {
        "allow_origins": ["https://a.example", "https://b"],
        "allow_credentials": True,
    }
