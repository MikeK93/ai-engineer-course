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


def test_us_and_eu_phones_leave_no_digits():
    numbers = (
        "+380 67 123 4567",
        "+380-67-123-4567",
        "+49 151 23456789",
        "+49-151-23456789",
        "+49 (151) 23456789",
        "+49 (0) 151 23456789",
        "+44 20 7946 0958",
        "+44-20-7946-0958",
        "+44 (20) 7946 0958",
        "+33 1 23 45 67 89",
        "+33-1-23-45-67-89",
        "+33 (1) 23 45 67 89",
        "+48 22 123 45 67",
        "+48-512-345-678",
        "+48 (22) 123 45 67",
        "(415) 555-2671",
        "415-555-2671",
        "415.555.2671",
        "+1 415 555 2671",
        "+1-415-555-2671",
        "+1 (415) 555-2671",
    )
    for number in numbers:
        masked = mask_pii(f"Call {number} today.")
        assert not any(ch.isdigit() for ch in masked), masked


def _digits(text: str) -> str:
    return "".join(char for char in text if char.isdigit())


def test_price_id_year_and_postal_code_stay():
    text = "id 12345, year 2026, postal 01001, zip 94107-1234, price 1189900."
    assert mask_pii(text) == text
    glued = (
        ("+44 20 7946 0958 1189900", "1189900"),
        ("+1 415 555 2671 2026", "2026"),
        ("+1 (415) 555-2671 2026", "2026"),
        ("+1 (415) 555-2671 12345", "12345"),
        ("+1 (415) 555-2671 01001", "01001"),
        ("+44 (20) 7946 0958 2026", "2026"),
    )
    for text, keep in glued:
        masked = mask_pii(text)
        assert keep in masked, masked
        assert _digits(masked) == keep, masked
    unit = mask_pii("Call +44 20 7946 0958 (118).")
    assert "(118)" in unit
    assert _digits(unit) == "118"
