from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from openapi_spec_validator import validate
from sqlalchemy.orm import sessionmaker

from app.core import config as config_mod
from app.core.cache import project_cache
from app.core.rate_limit import rate_limiter
from app.db import Base, build_engine, get_db
from app.main import create_app
from app.ml import pipeline as pipeline_mod
from app.services import analysis_service as analysis_mod


@pytest.fixture()
def api_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    engine = build_engine("sqlite:///:memory:")
    import app.models.orm  # noqa: F401

    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

    # Point storage and ML backend to isolated test paths/stub
    test_settings = config_mod.Settings(
        database_url="sqlite:///:memory:",
        storage_dir=tmp_path / "storage",
        jwt_secret="test-secret-key-at-least-32-characters-long",
        jwt_algorithm="HS256",
        jwt_ttl_seconds=3600,
        cors_origins=("http://localhost:5173",),
        rate_limit_per_minute=60,
        max_upload_bytes=20 * 1024 * 1024,
        ml_backend="stub",
        embedding_model="stub-bow-v1",
        nli_model="stub-overlap-v1",
        nli_class_weights=(1.0, 1.0, 1.0),
        nli_max_length=320,
        claim_mode="hybrid",
        claim_threshold=0.35,
        max_claims_per_doc=20,
        passage_target_chars=500,
        top_k=5,
        min_retrieval_score=0.20,
        ml_batch_size=8,
        ml_device="cpu",
        log_level="WARNING",
    )

    monkeypatch.setattr(config_mod, "settings", test_settings)
    monkeypatch.setattr("app.core.security.settings", test_settings)
    monkeypatch.setattr("app.services.auth_service.settings", test_settings)
    monkeypatch.setattr("app.services.project_service.settings", test_settings)
    monkeypatch.setattr("app.services.document_service.settings", test_settings)
    monkeypatch.setattr("app.services.graph_service.settings", test_settings)
    monkeypatch.setattr("app.core.rate_limit.settings", test_settings)
    monkeypatch.setattr(pipeline_mod, "default_settings", test_settings)
    monkeypatch.setattr(pipeline_mod, "_cached_components", None)
    monkeypatch.setattr(pipeline_mod, "_cached_key", None)
    monkeypatch.setattr("app.api.v1.analysis.SessionLocal", TestingSession)
    monkeypatch.setattr(analysis_mod, "SessionLocal", TestingSession)

    project_cache.clear()
    rate_limiter.reset()

    app = create_app()

    def _override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_db
    with TestClient(app) as client:
        yield client


def _register(client: TestClient, email: str, password: str = "StrongPass123!", name: str = "Researcher") -> dict:
    resp = client.post("/api/v1/auth/register", json={"email": email, "password": password, "display_name": name})
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_openapi_spec_is_valid_openapi3(api_client: TestClient):
    spec = api_client.get("/openapi.json").json()
    validate(spec)
    assert "HTTPBearer" in spec["components"]["securitySchemes"]


def test_health_metrics_and_request_id_header(api_client: TestClient):
    res = api_client.get("/health", headers={"X-Request-ID": "trace-123"})
    assert res.status_code == 200
    assert res.headers["X-Request-ID"] == "trace-123"
    assert res.json()["status"] == "ok"

    m = api_client.get("/metrics")
    assert m.status_code == 200
    assert "factmap_http_requests_total" in m.text


def test_auth_lifecycle_and_errors(api_client: TestClient):
    auth = _register(api_client, "alice@ehu.lt", name="Alice")
    headers = {"Authorization": f"Bearer {auth['token']}"}

    # Duplicate email -> 409
    dup = api_client.post(
        "/api/v1/auth/register",
        json={"email": "ALICE@ehu.lt", "password": "StrongPass123!", "display_name": "Alice 2"},
    )
    assert dup.status_code == 409 and dup.json()["code"] == "duplicate_email"

    # Bad password -> 401
    bad = api_client.post("/api/v1/auth/login", json={"email": "alice@ehu.lt", "password": "wrong"})
    assert bad.status_code == 401 and bad.json()["code"] == "invalid_login"

    # Valid login + /me
    ok = api_client.post("/api/v1/auth/login", json={"email": "alice@ehu.lt", "password": "StrongPass123!"})
    assert ok.status_code == 200 and ok.json()["token_type"] == "bearer"

    me = api_client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200 and me.json()["email"] == "alice@ehu.lt"

    # Missing / invalid token -> 401
    assert api_client.get("/api/v1/auth/me").status_code == 401
    assert api_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer broken.token"}).status_code == 401


def test_full_research_workflow_projects_docs_analyze_graph_override_export_delete(api_client: TestClient):
    alice = _register(api_client, "alice@ehu.lt", name="Alice")
    bob = _register(api_client, "bob@ehu.lt", name="Bob")
    h_alice = {"Authorization": f"Bearer {alice['token']}"}
    h_bob = {"Authorization": f"Bearer {bob['token']}"}

    # Create project + duplicate check + blank check
    assert api_client.post("/api/v1/projects", json={"name": "   "}, headers=h_alice).status_code == 422
    proj = api_client.post("/api/v1/projects", json={"name": "SciFact Review"}, headers=h_alice)
    assert proj.status_code == 201
    pid = proj.json()["id"]

    assert api_client.post("/api/v1/projects", json={"name": "scifact review"}, headers=h_alice).status_code == 409

    # Cross-user isolation (Bob cannot access or delete Alice's project)
    assert api_client.get(f"/api/v1/projects/{pid}/documents", headers=h_bob).status_code == 404
    assert api_client.delete(f"/api/v1/projects/{pid}", headers=h_bob).status_code == 404

    # Analyze with 0 ready documents -> 409
    assert api_client.post(f"/api/v1/projects/{pid}/analyze?sync=true", headers=h_alice).status_code == 409

    # Upload validation: unsupported type -> 415, empty -> 413, whitespace -> 422 (failed doc!)
    assert (
        api_client.post(
            f"/api/v1/projects/{pid}/documents",
            files={"file": ("img.png", b"1234", "image/png")},
            headers=h_alice,
        ).status_code
        == 415
    )
    assert (
        api_client.post(
            f"/api/v1/projects/{pid}/documents",
            files={"file": ("empty.txt", b"", "text/plain")},
            headers=h_alice,
        ).status_code
        == 413
    )
    failed_doc = api_client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("blank.txt", b"   \n\t  ", "text/plain")},
        headers=h_alice,
    )
    assert failed_doc.status_code == 422 and failed_doc.json()["code"] == "extract_failed"

    # Upload two real scientific plain-text documents
    paper_a = (
        b"Experimental results demonstrate that dense retrieval significantly improves verification recall by 18%. "
        b"Our evaluation confirms that domain pretraining outperforms general BERT on scientific text."
    )
    paper_b = (
        b"In contrast, our clinical ablation shows that dense retrieval does not improve verification recall on noisy scans. "
        b"Independent experiments confirm that domain pretraining outperforms general BERT on biomedical benchmarks."
    )
    d1 = api_client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("paper_a.txt", paper_a, "text/plain")},
        headers=h_alice,
    )
    assert d1.status_code == 201 and d1.json()["status"] == "ready"
    d1_id = d1.json()["id"]

    # Duplicate SHA-256 -> 409
    assert (
        api_client.post(
            f"/api/v1/projects/{pid}/documents",
            files={"file": ("paper_a_copy.txt", paper_a, "text/plain")},
            headers=h_alice,
        ).status_code
        == 409
    )

    d2 = api_client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("paper_b.txt", paper_b, "text/plain")},
        headers=h_alice,
    )
    assert d2.status_code == 201

    # List documents paginated
    docs_res = api_client.get(f"/api/v1/projects/{pid}/documents?limit=10&offset=0", headers=h_alice)
    assert docs_res.status_code == 200 and docs_res.json()["total"] == 3  # 2 ready + 1 failed

    # UC-01 A1: failed document does NOT block analysis of ready documents!
    run = api_client.post(f"/api/v1/projects/{pid}/analyze?sync=true", headers=h_alice)
    assert run.status_code == 202 and len(run.json()["job_ids"]) == 3

    jobs = api_client.get(f"/api/v1/projects/{pid}/jobs", headers=h_alice)
    assert jobs.status_code == 200
    assert {"extract_claims", "retrieve", "nli"} <= {j["kind"] for j in jobs.json()["jobs"]}

    # Claims + filters + search + pagination
    claims_res = api_client.get(f"/api/v1/projects/{pid}/claims", headers=h_alice)
    assert claims_res.status_code == 200
    claims_data = claims_res.json()
    assert claims_data["total"] >= 2
    assert len(claims_data["claims"]) >= 2

    search_res = api_client.get(f"/api/v1/projects/{pid}/claims?search=pretraining&document_id={d1_id}", headers=h_alice)
    assert search_res.status_code == 200 and search_res.json()["total"] >= 1

    # Graph endpoint (also exercises TTL cache on 2nd call)
    g1 = api_client.get(f"/api/v1/projects/{pid}/graph", headers=h_alice)
    assert g1.status_code == 200 and len(g1.json()["nodes"]) >= 3 and len(g1.json()["edges"]) >= 2
    g2 = api_client.get(f"/api/v1/projects/{pid}/graph", headers=h_alice)
    assert g2.json() == g1.json()

    # Override NLI label (US-09)
    first_edge = next(ev for c in claims_data["claims"] for ev in c["evidence"])
    assert api_client.patch(f"/api/v1/evidence/{first_edge['id']}", json={"user_label": "contradiction"}, headers=h_bob).status_code == 404
    ov = api_client.patch(
        f"/api/v1/evidence/{first_edge['id']}",
        json={"user_label": "contradiction"},
        headers=h_alice,
    )
    assert ov.status_code == 200 and ov.json()["user_label"] == "contradiction"

    # Export JSON & CSV (US-08)
    exp_json = api_client.get(f"/api/v1/projects/{pid}/export?format=json", headers=h_alice)
    assert exp_json.status_code == 200 and exp_json.json()["project_id"] == pid
    exp_csv = api_client.get(f"/api/v1/projects/{pid}/export?format=csv", headers=h_alice)
    assert exp_csv.status_code == 200 and "effective_label" in exp_csv.text

    # List projects shows doc_count and claim_count
    plist = api_client.get("/api/v1/projects", headers=h_alice)
    assert plist.status_code == 200 and plist.json()["projects"][0]["claim_count"] >= 2

    # GDPR cascading delete (US-11)
    deleted = api_client.delete(f"/api/v1/projects/{pid}", headers=h_alice)
    assert deleted.status_code == 200 and deleted.json()["deleted"] == pid
    assert api_client.get(f"/api/v1/projects/{pid}/claims", headers=h_alice).status_code == 404


def test_rate_limiter_enforces_429(api_client: TestClient, monkeypatch: pytest.MonkeyPatch):
    user = _register(api_client, "rate@ehu.lt")
    headers = {"Authorization": f"Bearer {user['token']}"}
    pid = api_client.post("/api/v1/projects", json={"name": "Rate Test"}, headers=headers).json()["id"]

    monkeypatch.setattr(rate_limiter, "_max_requests", 2)
    rate_limiter.reset()
    # 2 allowed requests (even though 409 not_ready), 3rd blocked with 429
    assert api_client.post(f"/api/v1/projects/{pid}/analyze?sync=true", headers=headers).status_code == 409
    assert api_client.post(f"/api/v1/projects/{pid}/analyze?sync=true", headers=headers).status_code == 409
    blocked = api_client.post(f"/api/v1/projects/{pid}/analyze?sync=true", headers=headers)
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "rate_limited"
    assert "Retry-After" in blocked.headers


def test_demo_project_launches_russian_cyberleninka_example_with_support_and_contradiction(api_client: TestClient):
    user = _register(api_client, "demo@ehu.lt", name="Demo User")
    headers = {"Authorization": f"Bearer {user['token']}"}

    first = api_client.post("/api/v1/projects/demo", headers=headers)
    assert first.status_code == 201, first.text
    proj = first.json()
    assert proj["document_count"] == 2
    assert proj["claim_count"] >= 4
    assert "КиберЛенинка" in proj["name"]

    # Calling demo again creates a uniquely numbered copy instead of 409 conflict
    second = api_client.post("/api/v1/projects/demo", headers=headers)
    assert second.status_code == 201, second.text
    assert second.json()["name"].endswith("#2")

    # Graph contains both documents, extracted claims, and both entailment & contradiction edges
    graph = api_client.get(f"/api/v1/projects/{proj['id']}/graph", headers=headers)
    assert graph.status_code == 200
    gdata = graph.json()
    doc_nodes = [n for n in gdata["nodes"] if n["type"] == "document"]
    assert len(doc_nodes) == 2
    evidence_labels = {e["label"] for e in gdata["edges"] if e["kind"] == "evidence"}
    assert "entailment" in evidence_labels
    assert "contradiction" in evidence_labels

    # Unknown preset -> 404
    missing = api_client.post("/api/v1/projects/demo?preset=does-not-exist", headers=headers)
    assert missing.status_code == 404

    # Cross-document only filter excludes intra-document passages
    cross_claims = api_client.get(
        f"/api/v1/projects/{proj['id']}/claims?cross_document_only=true",
        headers=headers,
    )
    assert cross_claims.status_code == 200
    for c in cross_claims.json()["claims"]:
        for ev in c["evidence"]:
            assert ev["document_id"] != c["source_document_id"]

    cross_graph = api_client.get(
        f"/api/v1/projects/{proj['id']}/graph?include_neutral=false&cross_document_only=true",
        headers=headers,
    )
    assert cross_graph.status_code == 200
    assert all(
        e["label"] != "neutral"
        for e in cross_graph.json()["edges"]
        if e["kind"] == "evidence"
    )

    # Ad-hoc custom claim verification (Russian text supported!)
    verify_res = api_client.post(
        f"/api/v1/projects/{proj['id']}/verify",
        json={
            "claim_text": "Гибридный формат занятости повышает удержание персонала в IT-компаниях.",
            "top_k": 5,
            "include_neutral": True,
        },
        headers=headers,
    )
    assert verify_res.status_code == 200, verify_res.text
    vdata = verify_res.json()
    assert vdata["verdict"] == "supported"
    assert vdata["checked_passages"] >= 1
    assert any(ev["model_label"] == "entailment" for ev in vdata["evidence"])

    # Document context endpoint returns surrounding text and exact highlight span
    first_ev = vdata["evidence"][0]
    ctx_res = api_client.get(
        f"/api/v1/projects/{proj['id']}/documents/{first_ev['document_id']}/context",
        params={"char_start": first_ev["char_start"], "char_end": first_ev["char_end"], "window": 300},
        headers=headers,
    )
    assert ctx_res.status_code == 200, ctx_res.text
    ctx = ctx_res.json()
    highlighted = ctx["excerpt"][ctx["highlight_start"] : ctx["highlight_end"]]
    assert highlighted == first_ev["passage_text"]
    assert ctx["total_chars"] >= len(highlighted)

    # Get single project + rename project
    fetched = api_client.get(f"/api/v1/projects/{proj['id']}", headers=headers)
    assert fetched.status_code == 200 and fetched.json()["name"] == proj["name"]

    renamed = api_client.patch(
        f"/api/v1/projects/{proj['id']}",
        json={"name": "Renamed Remote Work Review"},
        headers=headers,
    )
    assert renamed.status_code == 200 and renamed.json()["name"] == "Renamed Remote Work Review"
    # Duplicate rename against second project -> 409
    dup_rename = api_client.patch(
        f"/api/v1/projects/{proj['id']}",
        json={"name": second.json()["name"]},
        headers=headers,
    )
    assert dup_rename.status_code == 409

    # Delete a single document from project
    del_doc = api_client.delete(
        f"/api/v1/projects/{proj['id']}/documents/{first_ev['document_id']}",
        headers=headers,
    )
    assert del_doc.status_code == 200 and del_doc.json()["deleted"] == first_ev["document_id"]
    after_docs = api_client.get(f"/api/v1/projects/{proj['id']}/documents", headers=headers)
    assert after_docs.status_code == 200 and after_docs.json()["total"] == 1


def test_guest_demo_login_creates_isolated_session_and_demo_project(api_client: TestClient):
    res = api_client.post("/api/v1/auth/guest")
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["display_name"] == "Guest Researcher"
    assert body["demo_project_id"]

    headers = {"Authorization": f"Bearer {body['token']}"}
    proj = api_client.get(f"/api/v1/projects/{body['demo_project_id']}", headers=headers)
    assert proj.status_code == 200
    assert proj.json()["document_count"] == 2
    assert proj.json()["claim_count"] >= 4


def test_batch_document_upload_partial_success_and_isolation(api_client: TestClient):
    alice = _register(api_client, "batch-alice@ehu.lt", name="Alice")
    bob = _register(api_client, "batch-bob@ehu.lt", name="Bob")
    h_alice = {"Authorization": f"Bearer {alice['token']}"}
    h_bob = {"Authorization": f"Bearer {bob['token']}"}

    proj = api_client.post("/api/v1/projects", json={"name": "Batch Corpus"}, headers=h_alice)
    assert proj.status_code == 201
    pid = proj.json()["id"]

    # Cross-user isolation -> 404
    iso = api_client.post(
        f"/api/v1/projects/{pid}/documents/batch",
        files=[("files", ("a.txt", b"Valid scientific observation about retrieval.", "text/plain"))],
        headers=h_bob,
    )
    assert iso.status_code == 404

    paper_one = b"Study one demonstrates that dense embeddings improve retrieval recall on scientific papers."
    paper_two = b"Study two reports conflicting evidence on small clinical cohorts with noisy scans."
    batch_res = api_client.post(
        f"/api/v1/projects/{pid}/documents/batch",
        files=[
            ("files", ("paper_one.txt", paper_one, "text/plain")),
            # Also exercises octet-stream -> text/plain inference for .txt
            ("files", ("paper_two.txt", paper_two, "application/octet-stream")),
            ("files", ("paper_one_dup.txt", paper_one, "text/plain")),
            ("files", ("figure.png", b"\x89PNG\r\n", "image/png")),
            ("files", ("empty.txt", b"", "text/plain")),
        ],
        headers=h_alice,
    )
    assert batch_res.status_code == 200, batch_res.text
    data = batch_res.json()
    assert data["total"] == 5
    assert data["succeeded_count"] == 2
    assert data["failed_count"] == 3
    assert [doc["original_name"] for doc in data["uploaded"]] == ["paper_one.txt", "paper_two.txt"]
    assert all(doc["status"] == "ready" for doc in data["uploaded"])

    failed_by_name = {item["filename"]: item["code"] for item in data["failed"]}
    assert failed_by_name == {
        "paper_one_dup.txt": "duplicate_file",
        "figure.png": "bad_type",
        "empty.txt": "bad_size",
    }

    listed = api_client.get(f"/api/v1/projects/{pid}/documents", headers=h_alice)
    assert listed.status_code == 200
    assert listed.json()["total"] == 2


def test_unhandled_500_preserves_cors_headers(api_client: TestClient):
    @api_client.app.get("/api/v1/_test_boom")
    def _boom():
        raise RuntimeError("simulated unexpected failure")

    res = api_client.get(
        "/api/v1/_test_boom",
        headers={"Origin": "http://localhost:5173", "X-Request-ID": "boom-req-1"},
    )
    assert res.status_code == 500
    assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert res.headers.get("access-control-allow-credentials") == "true"
    assert res.headers.get("x-request-id") == "boom-req-1"
    body = res.json()
    assert body["code"] == "internal_error"
    assert body["request_id"] == "boom-req-1"


def test_document_upload_strips_nul_bytes_for_postgres_safety(api_client: TestClient):
    user = _register(api_client, "nul-safe@ehu.lt", name="Nul Tester")
    headers = {"Authorization": f"Bearer {user['token']}"}
    pid = api_client.post("/api/v1/projects", json={"name": "NUL Corpus"}, headers=headers).json()["id"]

    payload = b"Scientific claim\x00 with embedded NUL bytes\x00 improves accuracy by 12%."
    res = api_client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("nul_paper.txt", payload, "text/plain")},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    doc_id = res.json()["id"]

    ctx = api_client.get(
        f"/api/v1/projects/{pid}/documents/{doc_id}/context",
        params={"char_start": 0, "char_end": 40},
        headers=headers,
    )
    assert ctx.status_code == 200
    assert "\x00" not in ctx.json()["excerpt"]
    assert "Scientific claim with embedded NUL bytes" in ctx.json()["excerpt"]


def test_document_file_stream_persists_binary_in_db_and_serves_inline(api_client: TestClient):
    user = _register(api_client, "pdf-viewer@ehu.lt", name="Viewer Tester")
    headers = {"Authorization": f"Bearer {user['token']}"}
    pid = api_client.post("/api/v1/projects", json={"name": "Viewer Corpus"}, headers=headers).json()["id"]

    payload = b"Original study confirms dense retrieval improves recall by 18%."
    res = api_client.post(
        f"/api/v1/projects/{pid}/documents",
        files={"file": ("исследование_2026.txt", payload, "text/plain")},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    doc_id = res.json()["id"]

    file_res = api_client.get(
        f"/api/v1/projects/{pid}/documents/{doc_id}/file",
        headers=headers,
    )
    assert file_res.status_code == 200, file_res.text
    assert file_res.content == payload
    assert file_res.headers["content-type"].startswith("text/plain")
    assert "inline;" in file_res.headers["content-disposition"]

    # PUT /{document_id}/file accepts matching binary and rejects mismatched content (422)
    put_ok = api_client.put(
        f"/api/v1/projects/{pid}/documents/{doc_id}/file",
        files={"file": ("исследование_2026.txt", payload, "text/plain")},
        headers=headers,
    )
    assert put_ok.status_code == 200, put_ok.text

    put_bad = api_client.put(
        f"/api/v1/projects/{pid}/documents/{doc_id}/file",
        files={"file": ("other.txt", b"Completely different paper text.", "text/plain")},
        headers=headers,
    )
    assert put_bad.status_code == 422


