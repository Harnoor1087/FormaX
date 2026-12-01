from app.security.sensitive_data_filter import SensitiveDataFilter

def test_detect_and_redact_pii():
    filter_engine = SensitiveDataFilter()
    sample_text = (
        "Lead coordinator officer John Doe can be reached at john.doe@agency.gov.in "
        "or urgent mobile +91-9876543210. Aadhaar verification 1234 5678 9012 completed."
    )

    detected_tags = filter_engine.scan(sample_text)
    assert "EMAIL_ADDRESS" in detected_tags
    assert "PHONE_NUMBER" in detected_tags
    assert "GOVERNMENT_ID" in detected_tags

    redacted_text, tags = filter_engine.redact(sample_text)
    assert "john.doe@agency.gov.in" not in redacted_text
    assert "[EMAIL_REDACTED]" in redacted_text
    assert "[PHONE_REDACTED]" in redacted_text
    assert "[GOVT_ID_REDACTED]" in redacted_text

def test_detect_and_redact_api_token():
    filter_engine = SensitiveDataFilter()
    sample_text = "Deploying updates using sk-1234567890abcdef1234567890 securely."
    
    redacted_text, tags = filter_engine.redact(sample_text)
    assert "sk-1234567890abcdef1234567890" not in redacted_text
    assert "[SECRET_KEY_REDACTED]" in redacted_text
    assert "SECRET_TOKEN" in tags

def test_clean_text_no_redaction():
    filter_engine = SensitiveDataFilter()
    sample_text = "Heavy snowfall expected in high-altitude mountain passes over the weekend."
    redacted_text, tags = filter_engine.redact(sample_text)
    
    assert redacted_text == sample_text
    assert len(tags) == 0


def test_detect_and_redact_indian_5_5_and_international_phones():
    filter_engine = SensitiveDataFilter()
    sample_text = (
        "Candidate Name\n"
        "Ludhiana, Punjab, India\n"
        "candidate.name@gmail.com · +91 90412-72921 · +44 7700 900077 · (555) 123-4567\n"
        "B.Tech IT | Current CGPA: 9.04/10 Expected 2027 | IP 192.168.1.1"
    )
    redacted_text, tags, counts = filter_engine.redact_with_counts(sample_text)
    assert "candidate.name@gmail.com" not in redacted_text
    assert "+91 90412-72921" not in redacted_text
    assert "+44 7700 900077" not in redacted_text
    assert "(555) 123-4567" not in redacted_text
    assert "9.04/10" in redacted_text
    assert "2027" in redacted_text
    assert "192.168.1.1" in redacted_text
    assert counts["EMAIL_ADDRESS"] == 1
    assert counts["PHONE_NUMBER"] == 3
    assert set(tags) == {"EMAIL_ADDRESS", "PHONE_NUMBER"}


def test_card_aadhaar_ssn_do_not_collide_with_phone_patterns():
    filter_engine = SensitiveDataFilter()
    sample_text = (
        "Card 4111-1111-1111-1111, Aadhaar 1234 5678 9012, SSN 123-45-6789, "
        "Mobile 9876543210."
    )
    redacted_text, tags, counts = filter_engine.redact_with_counts(sample_text)
    assert "[PAYMENT_CARD_REDACTED]" in redacted_text
    assert "[GOVT_ID_REDACTED]" in redacted_text
    assert "[SSN_REDACTED]" in redacted_text
    assert "[PHONE_REDACTED]" in redacted_text
    assert counts == {
        "PAYMENT_CARD": 1,
        "GOVERNMENT_ID": 1,
        "NATIONAL_ID": 1,
        "PHONE_NUMBER": 1,
    }
    assert set(tags) == {"PAYMENT_CARD", "GOVERNMENT_ID", "NATIONAL_ID", "PHONE_NUMBER"}
