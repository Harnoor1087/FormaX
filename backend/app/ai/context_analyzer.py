import re
from typing import Optional
from .prompt_builder import build_context_analysis_prompt
from .model_client import ModelClient
from ..schemas.context import ExtractedContext

class ContextAnalyzer:
    """
    Analyzes normalized source content to extract grounded topic, domain,
    facts, entities, and urgency (Section 3.3).
    """

    def __init__(self, model_client: Optional[ModelClient] = None):
        self.model_client = model_client or ModelClient()

    def analyze(self, normalized_text: str) -> ExtractedContext:
        """
        Executes intent & context analysis and validates output into Pydantic schema.
        """
        prompt = build_context_analysis_prompt(normalized_text)
        raw_data = self.model_client.generate_json(prompt, source_text_hint=normalized_text)
        
        def _str_list(val) -> list[str]:
            if not isinstance(val, list):
                return [str(val).strip()] if isinstance(val, str) and val.strip() else []
            out = []
            for item in val:
                if isinstance(item, str) and item.strip():
                    out.append(item.strip())
                elif isinstance(item, dict):
                    joined = " ".join(str(v).strip() for v in item.values() if v is not None).strip()
                    if joined:
                        out.append(joined)
            return out

        # Validate against ExtractedContext Pydantic schema
        try:
            topic = raw_data.get("topic", "General Analysis")
            if isinstance(topic, str):
                topic = topic.strip()
                first_sentence = re.match(r"(.+?[.!?])(?:\s|$)", topic)
                if first_sentence:
                    topic = first_sentence.group(1).rstrip(".!?")
            else:
                topic = str(topic or "General Analysis")
            urgency = str(raw_data.get("urgency", "medium") or "medium").strip().lower()
            if urgency not in {"low", "medium", "high", "critical"}:
                urgency = "medium"
            return ExtractedContext(
                topic=topic or "General Analysis",
                domain=str(raw_data.get("domain") or "General"),
                key_facts=_str_list(raw_data.get("key_facts", [])),
                entities=_str_list(raw_data.get("entities", [])),
                urgency=urgency,
                constraints=_str_list(raw_data.get("constraints", [])),
                missing_information=_str_list(raw_data.get("missing_information", [])),
            )
        except Exception:
            # Fallback if raw_data was malformed
            return ExtractedContext(
                topic=normalized_text[:100],
                domain="General",
                key_facts=[normalized_text[:200]],
                entities=[],
                urgency="medium",
                constraints=["Preserve source claims"],
                missing_information=["Model response required formatting normalization"],
            )
