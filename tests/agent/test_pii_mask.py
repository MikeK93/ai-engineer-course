"""PII mask. No model and no third-party recognizer."""

from src.agent.core.pii_mask import mask_pii


def test_email_is_masked():
    masked = mask_pii("Email the broker at ada.lovelace@example.com today.")
    assert "ada.lovelace@example.com" not in masked
    assert "broker" in masked


def test_plus_380_us_and_e164_are_masked():
    secrets = ("+380501234567", "+380 50 123 45 67", "(415) 555-2671", "+49 151 23456789")
    masked = mask_pii("Call " + " or ".join(secrets) + ".")
    for secret in secrets:
        assert secret not in masked
    assert masked.startswith("Call ")


def test_sample_ipn_is_masked_and_a_price_is_not():
    masked = mask_pii("ІПН 1234567899 and asking price 1189900.")
    assert "1234567899" not in masked
    assert "1189900" in masked
