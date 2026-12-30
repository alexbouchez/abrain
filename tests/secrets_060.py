"""What abrain 0.6.0 took for a secret: its patterns and what they accept, copied from ``lib/checks.py`` at the tag abrain--v0.6.0 and never changed.
``test_guard`` and ``test_secret_shapes`` hold the present ones to it: whatever 0.6.0 refused is refused."""

import re
from typing import Any, List, Tuple

_UUID = re.compile(
    r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{8}-?[0-9A-Fa-f]{4}-?[0-9A-Fa-f]{4}-?[0-9A-Fa-f]{4}-?[0-9A-Fa-f]{12})(?![0-9A-Fa-f])"
)


def _luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _card_brand(digits: str) -> bool:
    if len(digits) == 15:
        return digits[:2] in ("34", "37")
    if len(digits) == 16:
        if digits[0] == "4":
            return True
        if 51 <= int(digits[:2]) <= 55 or 2221 <= int(digits[:4]) <= 2720:
            return True
        return digits.startswith("6011") or digits.startswith("65") or 644 <= int(digits[:3]) <= 649
    return False


def _iban_ok(candidate: str) -> bool:
    text = candidate.replace(" ", "").upper()
    if not (15 <= len(text) <= 34):
        return False
    rearranged = text[4:] + text[:4]
    digits = "".join(str(int(c, 36)) for c in rearranged)
    return int(digits) % 97 == 1


def _nir_ok(match: "re.Match") -> bool:
    sex, year, month, dept, commune, order, key = match.groups()
    month_value = int(month)
    if not (1 <= month_value <= 12 or 20 <= month_value <= 42 or 50 <= month_value <= 99):
        return False
    dept_digits = {"2A": "19", "2B": "18"}.get(dept.upper(), dept)
    number = int(sex + year + month + dept_digits + commune + order)
    return 97 - (number % 97) == int(key)


_SCRUB = re.compile(
    r"https?://[^\s)\]>\"']*notion\.(?:so|site|com)[^\s)\]>\"']*|(?:collection|user|view)://[0-9A-Fa-f-]+|"
    r"space_permission_group-[0-9A-Fa-f-]+|" + _UUID.pattern
)

_SECRET_PATTERNS: List[Tuple[str, "re.Pattern", Any]] = [
    ("private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), None),
    ("API token", re.compile(
        r"(?<![A-Za-z0-9])(?:sk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{22,}|"
        r"xox[abposr]-[A-Za-z0-9\-]{10,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_\-]{35}|ntn_[A-Za-z0-9]{30,}|"
        r"secret_[A-Za-z0-9]{30,}|glpat-[A-Za-z0-9_\-]{20,}|(?:sk|rk)_live_[A-Za-z0-9]{16,})"), None),
    ("token (JWT)", re.compile(r"eyJ[A-Za-z0-9_\-]{8,}\.eyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"), None),
    ("key or token", re.compile(
        r"(?i)\b(?P<at>api[_ -]?key|secret[_ -]?key|client[_ -]?secret|access[_ -]?key|auth[_ -]?token|access[_ -]?token|bearer|token|secret)"
        r"\s*[:=]\s*[\"']?(?P<value>[A-Za-z0-9_\-./+=]{16,})"), "mixed"),
    ("password", re.compile(r"(?i)\b(?P<at>password|passwd|pwd|passcode|mot de passe|mdp)\s*[:=]\s*(?P<value>\S{6,})"), "password"),
    ("card number", re.compile(r"(?<![\w-])(\d(?:[ -]?\d){14,15})(?![\w-])"), "card"),
    ("account number (IBAN)", re.compile(r"(?<![A-Za-z0-9])([A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?)(?![A-Za-z0-9])"), "iban"),
    ("account number", re.compile(
        r"(?i)\b(?P<at>account (?:number|no\.?|#)|num[ée]ro de compte|n[°o] de compte|compte n[°o]|RIB)\b\D{0,15}?(?P<value>[A-Z0-9](?:[ -]?[A-Z0-9]){7,33})"), "digits8"),
    ("social-security number", re.compile(
        r"(?<![\w])([12]) ?(\d{2}) ?(\d{2}) ?(\d{2}|2[ABab]) ?(\d{3}) ?(\d{3}) ?(\d{2})(?![\w])"), "nir"),
    ("social-security number", re.compile(r"(?<![\w-])(?!000|666|9\d\d)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\w-])"), None),
    ("tax-reference number", re.compile(
        r"(?i)\b(?P<at>num[ée]ro fiscal|n[°o] fiscal|identifiant fiscal|r[ée]f[ée]rence fiscale|tax reference|tax id|taxpayer id|SPI|NIF|TIN)\b"
        r"\D{0,20}?(?P<value>[0-3](?: ?\d){12})(?!\d)"), None),
    # « PIN » alone is a code in capitals only: « the pin: 2024 » is a version pin, then a year.
    ("access code", re.compile(
        r"\b(?P<at>(?i:digicode|code d['’]acc[eè]s|code (?:de la )?porte|access code|door code|code pin|pin code)|PIN)\b"
        r"\s*[:=]?\s*(?P<value>[0-9A-Za-z#*]{4,10})\b"), "code"),
]

_PASSWORD_SYMBOLS = set("!@#$%^&*()-_=+[]{};:<>/?|~`\\")


def _accept(kind: Any, match: "re.Match") -> bool:
    if kind is None:
        return True
    value = match.group("value") if "value" in match.re.groupindex else match.group(0)
    if kind == "mixed":
        return bool(re.search(r"[A-Za-z]", value) and re.search(r"\d", value))
    if kind == "password":
        value = value.rstrip(".,;:'\")")
        if len(value) < 6 or set(value) <= set("*x•.") or value.startswith("<") or value.startswith("["):
            return False
        has_digit = any(c.isdigit() for c in value)
        has_symbol = any(c in _PASSWORD_SYMBOLS for c in value)
        has_case = any(c.isupper() for c in value) and any(c.islower() for c in value)
        return has_digit or has_symbol or has_case
    if kind == "card":
        digits = re.sub(r"\D", "", value)
        return _card_brand(digits) and _luhn(digits)
    if kind == "iban":
        return _iban_ok(value)
    if kind == "digits8":
        return len(re.sub(r"\D", "", value)) >= 8
    if kind == "nir":
        return _nir_ok(match)
    if kind == "code":
        return sum(c.isdigit() for c in value) >= 3
    return True


def values(text: str) -> List[Tuple[str, str]]:
    """[(kind, value)] of every secret 0.6.0 refused in text, read as its ``find_secrets`` read it."""
    clean = _SCRUB.sub(" ", text)
    return [(label, match.group("value") if "value" in pattern.groupindex else match.group(0))
            for label, pattern, kind in _SECRET_PATTERNS for match in pattern.finditer(clean) if _accept(kind, match)]
