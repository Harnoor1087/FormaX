import os
import sys
import pytest
from fastapi.testclient import TestClient

# Ensure backend root is in python path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.main import app
from app.ai.model_client import ModelClient
from app.ai.content_generator import content_generator
from app.storage.generation_store import GenerationStore
from app.storage.user_store import UserStore
from app.storage.token_store import TokenStore
from app.api import routes, auth_routes, token_routes
from app.security import api_auth
from app.security.audit_logger import audit_logger
from app.security.rate_limiter import rate_limiter
from app.config import settings

TEST_OPERATOR_TOKEN = "test-operator-token-" + ("o" * 40)
TEST_REVIEWER_TOKEN = "test-reviewer-token-" + ("r" * 40)
TEST_ADMIN_TOKEN = "test-admin-token-" + ("a" * 40)


@pytest.fixture(autouse=True)
def disable_external_gemini(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "")
    monkeypatch.setattr(settings, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(settings, "LOCAL_LLM_BASE_URL", "")
    monkeypatch.setattr(settings, "VIDEO_PROVIDER", "auto")
    monkeypatch.setattr(content_generator.model_client, "api_key", "")
    monkeypatch.setattr(routes.analyzer.model_client, "api_key", "")


@pytest.fixture
def client(tmp_path, monkeypatch):
    rate_limiter.reset()
    db_path = str(tmp_path / "test.sqlite3")
    audit_path = str(tmp_path / "audit.jsonl")
    monkeypatch.setattr(settings, "OPERATOR_API_TOKEN", TEST_OPERATOR_TOKEN)
    monkeypatch.setattr(settings, "REVIEWER_API_TOKEN", TEST_REVIEWER_TOKEN)
    monkeypatch.setattr(settings, "ADMIN_API_TOKEN", "")
    monkeypatch.setattr(routes, "generation_store", GenerationStore(db_path))

    monkeypatch.setattr(audit_logger, "log_file", audit_path)
    monkeypatch.setattr(audit_logger, "_db_path", tmp_path / "test.sqlite3")
    audit_logger._initialize_db()
    audit_logger.clear()

    isolated_users = UserStore(db_path)
    isolated_tokens = TokenStore(db_path)
    monkeypatch.setattr(auth_routes, "user_store", isolated_users)
    monkeypatch.setattr(api_auth, "user_store", isolated_users)
    monkeypatch.setattr(token_routes, "token_store", isolated_tokens)
    monkeypatch.setattr(api_auth, "token_store", isolated_tokens)

    test_client = TestClient(app)
    test_client.headers.update({"Authorization": f"Bearer {TEST_REVIEWER_TOKEN}"})
    return test_client


@pytest.fixture
def mock_model():
    client = ModelClient()
    client.set_mock_response({
        "topic": "Severe Weather Warning",
        "domain": "Disaster Management",
        "key_facts": [
            "Heavy rainfall expected across coastal areas",
            "Wind speeds up to 85 km/h recorded",
            "Emergency teams deployed on standby",
        ],
        "entities": ["National Weather Bureau", "Emergency Services"],
        "urgency": "high",
        "constraints": ["Keep warning instructions factual"],
        "missing_information": [],
    })
    return client
