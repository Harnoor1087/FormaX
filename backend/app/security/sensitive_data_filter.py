import re
from typing import Tuple, List, Dict

# Patterns for sensitive information detection and redaction
PII_PATTERNS: List[Tuple[str, str, str]] = [
    # API Keys / Bearer tokens (including Google AIza keys)
    (
        r"(?i)\b(?:bearer\s+[a-zA-Z0-9_\-\.]{20,}|(?:sk|ghp|xoxb|xoxp|ai-za|key)-[a-zA-Z0-9_\-]{16,})\b|\bAIza[0-9A-Za-z_-]{25,}\b",
        "[SECRET_KEY_REDACTED]",
        "SECRET_TOKEN"
    ),
    # Email addresses
    (
        r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
        "[EMAIL_REDACTED]",
        "EMAIL_ADDRESS"
    ),
    # Credit Card Numbers (evaluated before phone numbers to prevent partial digit matches)
    (
        r"(?<!\d)(?:\d{4}[-\s]?){3}\d{4}(?!\d)",
        "[PAYMENT_CARD_REDACTED]",
        "PAYMENT_CARD"
    ),
    # Indian Aadhaar / 12-digit Government IDs
    (
        r"(?<!\d)\d{4}[\s-]\d{4}[\s-]\d{4}(?!\d)",
        "[GOVT_ID_REDACTED]",
        "GOVERNMENT_ID"
    ),
    # US Social Security Number (SSN)
    (
        r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)",
        "[SSN_REDACTED]",
        "NATIONAL_ID"
    ),
    # Phone numbers (US/international 3-3-4, Indian 5-5 / +91 / 10-digit mobile, +CC 4-6)
    (
        r"(?<![\w.])(?:"
        r"(?:\+\d{1,3}[-.\s]?)?(?:\(\d{3}\)|\d{3})[-.\s]?\d{3}[-.\s]?\d{4}"
        r"|(?:\+\d{1,3}[-\s]?|0)\d{5}[-\s]?\d{5}"
        r"|\d{5}[-\s]\d{5}"
        r"|(?:\+\d{1,3}[-\s]?|0)?[6-9]\d{9}"
        r"|\+\d{1,3}[-\s]?\d{4}[-\s]?\d{6}"
        r")(?!\d)",
        "[PHONE_REDACTED]",
        "PHONE_NUMBER"
    ),
]

class SensitiveDataFilter:
    """
    Screens source content and generated outputs for sensitive data leakage
    and personally identifiable information (PII) - OWASP LLM06.
    """

    def __init__(self, patterns=None):
        self.patterns = patterns or PII_PATTERNS

    def scan(self, text: str) -> List[str]:
        """Scans and returns list of detected sensitive data category tags."""
        if not text:
            return []
        
        detected = []
        for pattern, _, label in self.patterns:
            if re.search(pattern, text):
                detected.append(label)
        return list(dict.fromkeys(detected))

    def redact_with_counts(self, text: str) -> Tuple[str, List[str], Dict[str, int]]:
        """
        Redacts detected sensitive strings and returns per-category replacement counts.
        Returns:
            Tuple of (redacted_text: str, detected_types: List[str], counts_by_type: Dict[str, int])
        """
        if not text:
            return "", [], {}

        redacted = text
        detected: List[str] = []
        counts: Dict[str, int] = {}

        for pattern, replacement, label in self.patterns:
            redacted, count = re.subn(pattern, replacement, redacted)
            if count > 0:
                detected.append(label)
                counts[label] = counts.get(label, 0) + count

        return redacted, list(dict.fromkeys(detected)), counts

    def redact(self, text: str) -> Tuple[str, List[str]]:
        """
        Redacts detected sensitive strings in the text.
        Returns:
            Tuple of (redacted_text: str, detected_types: List[str])
        """
        redacted, detected, _ = self.redact_with_counts(text)
        return redacted, detected

sensitive_filter = SensitiveDataFilter()
