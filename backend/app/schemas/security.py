from enum import Enum
from typing import Dict, List, Optional
from pydantic import BaseModel, Field


class SecurityDecision(str, Enum):
    ALLOW = "allow"
    REVIEW = "review"
    BLOCK = "block"


class SecurityAssessmentResult(BaseModel):
    """
    Contract matching Section 6.3 of Member 2 document.
    """
    decision: SecurityDecision = Field(
        ...,
        description="Security outcome decision: allow, review, or block"
    )
    risk_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="Calculated risk score from 0.0 (safe) to 1.0 (malicious)"
    )
    detected_signals: List[str] = Field(
        default_factory=list,
        description="Identified security signals or pattern flags"
    )
    reason_code: str = Field(
        default="SEC_OK",
        description="Machine-readable security code (e.g. SEC_INJECTION_DETECTED)"
    )
    explanation: str = Field(
        default="Input cleared all security validation checks.",
        description="Safe, non-leaking explanation of the security assessment"
    )
    sensitive_flags: List[str] = Field(
        default_factory=list,
        description="PII / sensitive data categories detected and redacted"
    )
    pii_redacted_count: int = Field(
        default=0,
        ge=0,
        description="Total number of PII/sensitive spans masked before LLM processing"
    )
    sandbox_wrapped: bool = Field(
        default=True,
        description="Whether source text is isolated inside <untrusted_source_content> delimiters"
    )

    @property
    def is_blocked(self) -> bool:
        return self.decision == SecurityDecision.BLOCK


class SecurityInspectRequest(BaseModel):
    source_text: str = Field(..., min_length=1, max_length=50000)
    source_filename: Optional[str] = Field(default=None, max_length=255)


class SecurityInspectResponse(BaseModel):
    request_id: str
    security: SecurityAssessmentResult
    sanitized_preview: str
    redacted_counts: Dict[str, int] = Field(default_factory=dict)
    total_redactions: int = Field(default=0, ge=0)
    signal_matches: List[str] = Field(default_factory=list)
    redaction_tokens: List[str] = Field(default_factory=list)
    content_type: str
    domain: str
    suggested_outputs: List[str] = Field(default_factory=list)
    source_length: int = Field(default=0, ge=0)
    sanitized_length: int = Field(default=0, ge=0)
    sandbox_tag: str = "<untrusted_source_content>"
    policy_thresholds: Dict[str, float] = Field(default_factory=dict)
