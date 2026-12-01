import json
import logging
import re
import threading
from typing import Any, Dict, Optional

import httpx

from ..config import settings

logger = logging.getLogger(__name__)
_local_semaphore_lock = threading.Lock()
_local_semaphores: Dict[int, threading.Semaphore] = {}


def _get_local_semaphore() -> threading.Semaphore:
    limit = max(1, int(getattr(settings, "LOCAL_LLM_MAX_CONCURRENCY", 1)))
    with _local_semaphore_lock:
        sem = _local_semaphores.get(limit)
        if sem is None:
            sem = threading.Semaphore(limit)
            _local_semaphores[limit] = sem
        return sem


def _clean_json_text(raw_text: str) -> Dict[str, Any]:
    text = (raw_text or "").strip()
    if not text:
        raise ValueError("The model returned an empty response.")
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    text = text.strip()
    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", text, flags=re.DOTALL)
        if not match:
            raise
        result = json.loads(match.group(0))
    if not isinstance(result, dict):
        raise ValueError("The model response must be a JSON object.")
    return result


class ModelClient:
    """
    Provider-agnostic LLM API client supporting Google Gemini, local Ollama /
    llama.cpp runtimes, and deterministic offline heuristic fallback.
    """

    def __init__(self, api_key: Optional[str] = None, model_name: Optional[str] = None):
        self.api_key = settings.GEMINI_API_KEY if api_key is None else api_key
        self.model_name = model_name or settings.DEFAULT_MODEL
        self._mock_response: Optional[Dict[str, Any]] = None

    def set_mock_response(self, response: Optional[Dict[str, Any]]):
        """Allows test suites to inject deterministic mock outputs."""
        self._mock_response = response

    def active_provider(self) -> str:
        provider = settings.LLM_PROVIDER
        if provider == "template":
            return "template"
        if provider == "local":
            return "local" if settings.LOCAL_LLM_BASE_URL.strip() else "template"
        if provider == "gemini":
            return "gemini" if self.api_key else "template"
        # Auto mode: prefer configured Gemini key, else local LLM if configured, else template
        if self.api_key:
            return "gemini"
        if settings.LOCAL_LLM_BASE_URL.strip():
            return "local"
        return "template"

    def generate_json(
        self,
        prompt: str,
        source_text_hint: str = "",
        *,
        allow_heuristic_fallback: bool = True,
    ) -> Dict[str, Any]:
        """
        Executes model completion via active provider or returns deterministic fallback.
        """
        if self._mock_response is not None:
            return self._mock_response

        provider = self.active_provider()

        if provider == "local":
            try:
                return self._call_local_llm(prompt)
            except Exception as exc:
                logger.error("Local LLM JSON generation failed (%s).", type(exc).__name__)
                if not allow_heuristic_fallback:
                    raise RuntimeError(
                        f"Local LLM ({settings.LOCAL_LLM_MODEL}) failed to respond. Check Ollama is running."
                    ) from exc

        elif provider == "gemini" and self.api_key:
            try:
                from google import genai

                client = genai.Client(api_key=self.api_key)
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config={"response_mime_type": "application/json"},
                )
                return _clean_json_text(response.text or "")
            except Exception as exc:
                logger.error("Gemini JSON generation failed (%s).", type(exc).__name__)
                if not allow_heuristic_fallback:
                    status_code = getattr(exc, "code", None)
                    if status_code == 503:
                        message = "Gemini is temporarily busy (HTTP 503). Retry shortly."
                    elif status_code == 429:
                        message = "Gemini request quota is temporarily exhausted (HTTP 429). Using a labeled template draft."
                    elif status_code == 404:
                        message = "The configured Gemini model is unavailable (HTTP 404). Check MODEL_NAME."
                    elif isinstance(exc, (json.JSONDecodeError, ValueError)):
                        message = "The configured AI model failed to generate valid JSON."
                    else:
                        message = "Gemini could not generate this draft. Check the backend logs and API access."
                    raise RuntimeError(message) from exc

        if not allow_heuristic_fallback:
            raise RuntimeError("AI generation requires GEMINI_API_KEY to be configured.")
        return self._heuristic_extraction(source_text_hint)

    def _call_local_llm(self, prompt: str) -> Dict[str, Any]:
        base_url = settings.LOCAL_LLM_BASE_URL.strip().rstrip("/")
        if not base_url:
            raise RuntimeError("LOCAL_LLM_BASE_URL is not configured.")

        sem = _get_local_semaphore()
        timeout = float(settings.LOCAL_LLM_TIMEOUT_SECONDS)

        with sem:
            if settings.LOCAL_LLM_RUNTIME == "ollama":
                for suffix in ("/api/chat", "/api", "/v1"):
                    if base_url.endswith(suffix):
                        base_url = base_url[: -len(suffix)]
                        break
                payload = {
                    "model": settings.LOCAL_LLM_MODEL,
                    "messages": [{"role": "user", "content": prompt}],
                    "stream": False,
                    "format": "json",
                    "options": {
                        "num_ctx": int(settings.LOCAL_LLM_NUM_CTX),
                    },
                }
                with httpx.Client(timeout=timeout) as client:
                    resp = client.post(f"{base_url}/api/chat", json=payload)
                    resp.raise_for_status()
                    data = resp.json()
                raw_text = (data.get("message") or {}).get("content", "")
                return _clean_json_text(raw_text)

            for suffix in ("/v1/chat/completions", "/v1"):
                if base_url.endswith(suffix):
                    base_url = base_url[: -len(suffix)]
                    break
            payload = {
                "model": settings.LOCAL_LLM_MODEL,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
            }
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(f"{base_url}/v1/chat/completions", json=payload)
                resp.raise_for_status()
                data = resp.json()
            choices = data.get("choices") or []
            raw_text = (choices[0].get("message") or {}).get("content", "") if choices else ""
            return _clean_json_text(raw_text)

    def _heuristic_extraction(self, text: str) -> Dict[str, Any]:
        """
        Source-grounded heuristic extractor ensuring zero external dependencies.
        Extracts real sentences, identifies entities, and assesses urgency.
        """
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        first_line = lines[0] if lines else "General Announcement"

        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 15]
        key_facts = sentences[:4]

        entity_matches = re.findall(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\b", text)
        filtered_entities = list(dict.fromkeys([e for e in entity_matches if len(e) > 3]))[:5]

        lower_text = text.lower()
        if any(w in lower_text for w in ["critical", "emergency", "immediate", "fatal", "outage"]):
            urgency = "critical"
        elif any(w in lower_text for w in ["urgent", "warning", "severe", "alert", "danger"]):
            urgency = "high"
        elif any(w in lower_text for w in ["important", "advisory", "notice", "update"]):
            urgency = "medium"
        else:
            urgency = "low"

        if any(w in lower_text for w in ["cyber", "vulnerability", "malware", "phishing", "breach"]):
            domain = "Cybersecurity"
        elif any(w in lower_text for w in ["health", "virus", "hospital", "medical", "disease"]):
            domain = "Public Health"
        elif any(w in lower_text for w in ["flood", "cyclone", "weather", "storm", "earthquake"]):
            domain = "Disaster Management"
        elif any(w in lower_text for w in ["policy", "government", "ministry", "official", "directive"]):
            domain = "Governance"
        else:
            domain = "Operations"

        return {
            "topic": first_line[:120],
            "domain": domain,
            "key_facts": key_facts,
            "entities": filtered_entities,
            "urgency": urgency,
            "constraints": ["Preserve original source facts strictly"],
            "missing_information": [],
        }
