from fastapi.testclient import TestClient

from app.main import app
from app.config import settings
from app.security import api_auth
from app.storage.token_store import TokenStore
from app.storage.user_store import UserStore
from app.storage.generation_store import GenerationStore
from app.api import auth_routes, routes, token_routes


def _fresh_client(tmp_path, monkeypatch):
    db_path = str(tmp_path / "rbac.sqlite3")
    monkeypatch.setattr(settings, "OPERATOR_API_TOKEN", "")
    monkeypatch.setattr(settings, "REVIEWER_API_TOKEN", "")
    monkeypatch.setattr(settings, "ADMIN_API_TOKEN", "")

    users = UserStore(db_path)
    tokens = TokenStore(db_path)
    gens = GenerationStore(db_path)

    monkeypatch.setattr(routes, "generation_store", gens)
    monkeypatch.setattr(auth_routes, "user_store", users)
    monkeypatch.setattr(api_auth, "user_store", users)
    monkeypatch.setattr(token_routes, "token_store", tokens)
    monkeypatch.setattr(api_auth, "token_store", tokens)
    return TestClient(app)


def test_bootstrap_admin_and_three_role_rbac_flow(tmp_path, monkeypatch):
    client = _fresh_client(tmp_path, monkeypatch)

    status_before = client.get("/api/v1/auth/bootstrap-status")
    assert status_before.status_code == 200
    assert status_before.json()["bootstrap_required"] is True

    boot = client.post(
        "/api/v1/auth/bootstrap-admin",
        json={
            "username": "chief.admin",
            "display_name": "Chief Admin",
            "password": "AdminPassword123!",
        },
    )
    assert boot.status_code == 201
    admin_token = boot.json()["access_token"]
    assert admin_token.startswith("fxs_")
    assert boot.json()["user"]["role"] == "admin"
    assert "users:manage" in boot.json()["permissions"]
    assert "tokens:manage" in boot.json()["permissions"]

    # Second bootstrap attempt must fail with 409
    second_boot = client.post(
        "/api/v1/auth/bootstrap-admin",
        json={
            "username": "attacker",
            "display_name": "Attacker",
            "password": "AttackerPassword123!",
        },
    )
    assert second_boot.status_code == 409

    admin_headers = {"Authorization": f"Bearer {admin_token}"}
    assert client.post(
        "/api/v1/users",
        json={
            "username": "op.one",
            "display_name": "Operator One",
            "password": "OperatorPass123!",
            "role": "operator",
        },
        headers=admin_headers,
    ).status_code == 201
    assert client.post(
        "/api/v1/users",
        json={
            "username": "op.two",
            "display_name": "Operator Two",
            "password": "OperatorPass123!",
            "role": "operator",
        },
        headers=admin_headers,
    ).status_code == 201
    assert client.post(
        "/api/v1/users",
        json={
            "username": "rev.one",
            "display_name": "Reviewer One",
            "password": "ReviewerPass123!",
            "role": "reviewer",
        },
        headers=admin_headers,
    ).status_code == 201

    op1_login = client.post("/api/v1/auth/login", json={"username": "op.one", "password": "OperatorPass123!"})
    op2_login = client.post("/api/v1/auth/login", json={"username": "op.two", "password": "OperatorPass123!"})
    rev_login = client.post("/api/v1/auth/login", json={"username": "rev.one", "password": "ReviewerPass123!"})
    op1_headers = {"Authorization": f"Bearer {op1_login.json()['access_token']}"}
    op2_headers = {"Authorization": f"Bearer {op2_login.json()['access_token']}"}
    rev_headers = {"Authorization": f"Bearer {rev_login.json()['access_token']}"}

    # Operator 1 generates a draft
    gen1 = client.post(
        "/api/generate",
        json={"source_text": "Water supply maintenance begins at 9 AM Monday.", "output_types": ["advisory"]},
        headers=op1_headers,
    )
    assert gen1.status_code == 200
    gen1_id = gen1.json()["generation_id"]
    out1_id = gen1.json()["outputs"][0]["output_id"]

    # Operator 2 cannot see Operator 1's generation
    op2_list = client.get("/api/v1/generations", headers=op2_headers).json()["generations"]
    assert all(g["generation_id"] != gen1_id for g in op2_list)
    assert client.get(f"/api/v1/generations/{gen1_id}", headers=op2_headers).status_code == 403

    # Reviewer CAN inspect and approve Operator 1's draft
    assert client.get(f"/api/v1/generations/{gen1_id}", headers=rev_headers).status_code == 200
    assert client.post(f"/api/v1/outputs/{out1_id}/approve", headers=rev_headers).status_code == 200

    # Separation of duties: Reviewer cannot self-approve a draft they generated themselves
    rev_gen = client.post(
        "/api/generate",
        json={"source_text": "Power maintenance scheduled on Sunday morning.", "output_types": ["advisory"]},
        headers=rev_headers,
    )
    assert rev_gen.status_code == 200
    rev_out_id = rev_gen.json()["outputs"][0]["output_id"]
    self_approve = client.post(f"/api/v1/outputs/{rev_out_id}/approve", headers=rev_headers)
    assert self_approve.status_code == 403
    assert "Separation of duties" in self_approve.json()["detail"]

    # Admin cannot generate or approve, can manage tokens & view audit trail
    assert client.post("/api/v1/security/inspect", json={"source_text": "hello"}, headers=admin_headers).status_code == 403
    assert client.get("/api/v1/security/audit-trail", headers=admin_headers).status_code == 200

    tok = client.post(
        "/api/v1/tokens",
        json={"token_name": "CI Operator", "role": "operator"},
        headers=admin_headers,
    )
    assert tok.status_code == 201
    assert tok.json()["token_value"].startswith("ftx_")
    assert client.get("/api/v1/tokens/health-report", headers=admin_headers).status_code == 200

    # Operator logout invalidates session token
    assert client.post("/api/v1/auth/logout", headers=op1_headers).status_code == 200
    assert client.get("/api/v1/auth/session", headers=op1_headers).status_code == 401
