"""PII masking and contact normalization utilities."""

import re
from typing import Optional

EMAIL_REGEX = re.compile(r"([a-zA-Z0-9_.+-]+)@([a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)")
PHONE_REGEX = re.compile(r"(?<![a-zA-Z0-9_])(\+?\d[\d\s\-()]{6,}\d)(?![a-zA-Z0-9_])")


def normalize_email(email: Optional[str]) -> Optional[str]:
    """Lowercase, trim whitespace and trailing sentence punctuation for cross-channel matching."""
    if not email:
        return None
    cleaned = email.strip().rstrip(".,;:!?").lower()
    if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
        return None
    return cleaned


def normalize_phone(phone: Optional[str]) -> Optional[str]:
    """Normalize phone numbers to last 10 digits or E.164-like digits for deduplication."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) < 7:
        return None
    # Handle Indian +91 / leading 0 or international prefixes consistently
    if len(digits) > 10 and digits.startswith("91") and len(digits) == 12:
        return "+91" + digits[2:]
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 11 and digits.startswith("0"):
        return "+91" + digits[1:]
    return "+" + digits


def mask_email(email: Optional[str]) -> Optional[str]:
    """Mask email local-part for safe application logging (e.g., ra***@example.com)."""
    if not email:
        return None
    if "@" not in email:
        return "***"
    local, domain = email.split("@", 1)
    if len(local) <= 2:
        masked_local = local[0] + "***"
    else:
        masked_local = local[:2] + "***"
    return f"{masked_local}@{domain}"


def mask_phone(phone: Optional[str]) -> Optional[str]:
    """Mask phone number leaving only last 4 digits (e.g., ******3210)."""
    if not phone:
        return None
    digits = re.sub(r"\D", "", phone)
    if len(digits) <= 4:
        return "****"
    return "*" * (len(digits) - 4) + digits[-4:]


def mask_pii_in_text(text: str) -> str:
    """Redact emails and phone numbers in arbitrary log strings."""
    if not text:
        return text
    masked = EMAIL_REGEX.sub(lambda m: mask_email(m.group(0)) or "***", text)
    masked = PHONE_REGEX.sub(lambda m: mask_phone(m.group(0)) or "****", masked)
    return masked
