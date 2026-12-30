"""The shapes of a secret: passwords, tokens, keys, account, card, tax and social-security numbers, access codes.

``find_secrets(text)`` says which kinds are in a text and where, and never gives a value. A Notion id or address is none.
Standard library only."""

import re
from typing import Any, Dict, Iterable, List, Tuple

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

# Two lists and one rule: whatever 0.6.0 refused is refused. ``_SECRET_PATTERNS`` and ``_accept`` are its own (the tag abrain--v0.6.0), run as they were on the text it
# read. No exception is added there, however harmless it looks (a version, a date, an address, a phrase, a vault's bare name): each one let a password
# through that begins, reads like it or follows it. The two there are, ``_NO_SECRET``, hold for a number whose neighbours say what it is, never for its
# look. What later versions catch beside, where 0.6.0 said nothing (a password told in a sentence, set in bold, named MYSQL_PASSWORD, in a table's cell), is ``_SAID_PATTERNS``, with exceptions of its own.
# In a pattern that names what it looks for, ``at`` is that word and ``value`` the secret; elsewhere the whole match is the secret.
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

# {a kind: the number that is none}: « facture 114-12-2026 », which has the shape of an American social-security number, and « PIN 2400 x 45 mm », a wood.
_NO_SECRET = {
    "access code": re.compile(r"\bPIN\s+(\d{3,5}(?:x\d{1,5}){0,2})(?:\s?[x×]\s?\d{1,5}){0,2}\s?[mc]m\b"),
    "social-security number": re.compile(r"(?i)\b(?:facture|devis|invoice|quote)[*_]*\s+(?:n[°o.]*\s*|#\s*)?(\d{3}-(?:0[1-9]|1[0-2])-(?:19|20)\d\d)(?![\w-])")}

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


_HARMLESS = frozenset((
    "1Password", "Bitwarden", "Coffre", "Dashlane", "KeePass", "KeePassXC", "Keychain", "LastPass", "NordPass", "ProtonPass", "Trousseau", "Vaultwarden",  # a vault, bare
    "self-service", "Self-service", "libre-service", "Libre-service", "SSO/Okta",  # how it is had
    "Required", "Optional", "Unchanged", "Unknown", "Obligatoire", "Facultatif", "Inchangé", "Inconnu",  # what a form or a table says of it
    "Stored", "Contact", "Demander"))  # the first word of a sentence: « Stored in the safe », « Contact IT », « Demander à l'accueil »


# What a secret is written beside. Its name may be joined to others (MYSQL_PASSWORD, MDP_SMTP, dbPassword) and said of something (« du wifi », « for
# the staging site »), then set apart by a sign, a table's cell or a verb. The value is judged by ``_accept_said``. A word that describes the secret
# (« password policy: », TOKEN_LIMIT=) opens none.
_CHANGES = r"(?:(?:chang|rotat|expir|updat|renew|reset|sent|shar|modifi|renouvel|r[ée]initialis|envoy|partag)[^\W_]*(?![^\W_]))"
_DESCRIBES = (r"(?:%s|(?:policy|manager|length|rules?|hint|field|form|page|screen|counts?|budget|limits?|usage|price|cost|sale|ticket|issue|bug|version|release|hash|"
              r"algorithm|url|file|ttl|min|max|minimum|maximum|type|format|date|name|header|strength|generator|holder|owner|id|lost|forgotten|politique|longueur|r[èe]gles?|champ|"
              r"formulaire|[ée]cran|gestionnaire|oubli[^\W_]*|perdu|prix|co[ûu]t)(?![^\W_]))" % _CHANGES)
_JOINED = r"(?:(?<![^\W_])|(?-i:(?<=[a-z])(?=[A-Z])))"
_TAIL = r"(?:_(?!%s)[A-Za-z0-9]+){0,4}" % _DESCRIBES
_PASSWORD = (r"(?:(?:passwords?|passwd|passphrase|passcode|pwd|pw|(?<=_)pass|mots?[ _]de[ _]passe|mdp|phrase secr[èe]te|psk|pre-?shared key|cl[ée] pr[ée]-?partag[ée]e|"
             r"cl[ée] (?:du |de la )?(?:wi-?fi|wpa\d?|r[ée]seau|box)|(?:wi-?fi|wpa\d?|network) key)%s)" % _TAIL)
_KEY = (r"(?:(?:(?:secret[_ -]?)?access[_ -]?key|api[_ -]?key|secret[_ -]?key|client[_ -]?secret|(?:auth|access|refresh)[_ -]?token|cl[ée][ _](?:d['’]\s?)?api|"
        r"cl[ée] secr[èe]te|bearer|token|jeton|secret)%s)" % _TAIL)
_CODE = (r"(?:digicode|code (?:d['’]|de l['’]|de la |de |du )?(?:acc[eè]s|entr[ée]e|porte|alarme|portail|portillon|coffre|bo[îi]te [àa] cl[ée]s|b[âa]timent|immeuble|parking|garage)|"
         r"(?:access|door|gate|alarm|entry|safe|lockbox|garage) code|code pin|pin code|(?-i:PIN))")
_OF = r"[*_`]*(?:\s+(?!%s)[^\s:=|.,;!?]{1,30}(?:\s+(?!%s)[^\s:=|.,;!?]{1,30}){0,6}?|\s*\([^()\n]{1,40}\))" % (_DESCRIBES, _CHANGES)
# Each run of blanks is read whole, up to what is not one ((?!\s)): two runs side by side that share it out take minutes on a long one.
_SIGN = (r"[\"'*_`»”]*\s*(?::=|[:=])[^\S\n]*(?![^\S\n])[*_`]*(?:\s*\n[^\S\n]*(?!\s|[A-Za-z_][\w.\-]*[ \t]*[:=][ \t]*[^\s=]))?"  # an empty one, then the next line's name, gives nothing
         r"[^\S\n]*(?!\s)[\"'*_`«“(]*[^\S\n]*")
_CELL = r"[*_`]*\s*(?:\||</t[dh]>\s*<t[dh]>)\s*[*_`]*"
_VERB = (r"(?:[\"'*_`»”]*\s+(?:(?:(?:is|was|has been|est|a [ée]t[ée])\s+)?(?:changed|set|reset|chang[ée]e?|remplac[ée]e?)\s+(?:to|en|par)|"
         r"(?:is|are|was|est|sont|[ée]tait|devient|becomes)(?:\s+(?:now|still|maintenant|d[ée]sormais|toujours|le))?)|,?\s+c['’]est)(?:\s*:)?\s+(?!\s)[\"'*_`«“]*\s*")
_LOGIN = (r"(?:login|logins|identifiants?|credentials)[*_`]*\s*(?!\s):?[*_`]*\s*(?!\s)(?:(?:is|are|est|sont)\s+)?(?!%s|(?:button|link|flow|bouton|lien)\b)[\w.@+\-]{2,60}" % _DESCRIBES)

# A Notion id left out of the text (``_SCRUB``) has the shape of many API keys: right after a key's name and its sign, it is one.
_KEYED = re.compile(r"(?i)%s%s(?:%s?(?:%s|%s|%s)|\s+)[\w\-.]{0,20}$" % (_JOINED, _KEY, _OF, _SIGN, _CELL, _VERB))

# What 0.6.0 did not refuse. ``at`` and ``value`` as above.
_SAID_PATTERNS: List[Tuple[str, "re.Pattern", Any]] = [
    ("private key", re.compile(r"-----BEGIN PGP PRIVATE KEY BLOCK-----"), None),
    ("API token", re.compile(
        r"(?<![A-Za-z0-9])(?:ASIA[0-9A-Z]{16}|(?:sk|rk)_test_[A-Za-z0-9]{16,}|(?:npm|hf)_[A-Za-z0-9]{30,}|whsec_[A-Za-z0-9+/=]{24,}|hooks\.slack\.com/services/\w+/\w+/\w{16,}|shpat_[A-Fa-f0-9]{32}|"
        r"SG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}|sbp_[A-Za-z0-9]{32,}|GOCSPX-[A-Za-z0-9_\-]{24,}|ya29\.[A-Za-z0-9_\-]{24,}|(?:pplx|xai)-[A-Za-z0-9]{40,}|ops_eyJ[A-Za-z0-9_\-]{24,})"), None),
    ("password in an address", re.compile(
        r"(?i)\b(?P<at>[a-z][a-z0-9+.\-]{1,20})://(?P<who>[^\s/:@<>|\"']*):(?P<value>[^\s/@<>|\"']{3,})@(?P<host>[\w.\-\[]+)"), "address"),
    ("key or token", re.compile(
        r"(?i)%s(?P<at>%s)%s?(?:%s|%s|%s)(?P<value>[A-Za-z0-9_\-./+=:]{16,})" % (_JOINED, _KEY, _OF, _SIGN, _CELL, _VERB)), "mixed"),
    ("key or token", re.compile(r"(?i)%s(?P<at>%s)\s+(?P<value>[A-Za-z0-9_\-./+=]{16,})" % (_JOINED, _KEY)), "mixed"),
    ("password", re.compile(r"(?i)%s(?P<at>%s)%s(?P<value>(?![|<])\S{6,})" % (_JOINED, _PASSWORD, _SIGN)), "password"),
    ("password", re.compile(r"(?i)%s(?P<at>%s)(?:%s|%s%s|%s?%s)(?P<value>[^\s|<]{6,})" % (_JOINED, _PASSWORD, _CELL, _OF, _SIGN, _OF, _VERB)), "said"),
    ("password", re.compile(r"(?i)%s(?P<at>%s|pass\s*[:=])\s+(?P<value>[^\s|<]{6,})" % (_JOINED, _PASSWORD)), "beside"),
    ("password", re.compile(r"(?i)\b(?P<at>%s)\s*[/,;|:]\s*(?!//)(?P<value>[^\s|<]{6,})" % _LOGIN), "paired"),
    ("password", re.compile(r"(?i)\b(?P<at>acc[èe]s|access|account|compte)\b[^\n|]{0,60}?[\w.+\-]{1,64}@[\w\-]+(?:\.[\w\-]+)*\.[a-z]{2,}\s*/\s*(?P<value>[^\s|<]{6,})"), "marked"),
    ("access code", re.compile(r"(?i)\b(?P<at>%s)\b(?:\s*|%s?(?:%s|%s|%s))(?P<value>\d{3} \d{3}|(?=(?:[A-Za-z#*]*\d){3})[0-9A-Za-z#*]{4,10})(?!\w|[-/.]\d)" % (_CODE, _OF, _SIGN, _CELL, _VERB)), None),
]

# A value that holds no secret, where 0.6.0 said nothing: it points to where one is kept (a vault, a variable, a file, an address, a person), or gives a
# date, a version, a length or a method. Each holds for a value it covers whole: a password may begin like any of them.
_KEPT_IN = re.compile(r"(?i)(?:(?:[\w.\-]+/)*(?:1password|bitwarden|vaultwarden|lastpass|keepass(?:xc)?|dashlane|nordpass|protonpass|keychain|trousseau|coffre|vault|secrets?)"
                      r"(?:/[\w.\-]+)+/?|(?:1password|bitwarden|vaultwarden|lastpass|keepass(?:xc)?|dashlane|nordpass|protonpass)(?:[-_.:/][^\W_]+)*)$")
_POINTS = re.compile(
    r"(?:<|\[|\{\{[\w.\-]+\}?\}?$|\$\{\{?[^{}!#$]+\}?\}?$|\$_?[A-Z][A-Z0-9_]*(?:\[%(name)s\]?)?$|%%[A-Z][A-Z0-9_]+%%$|"  # a placeholder, a variable
    r"(?:process|os|import)\.[\w.]+(?:[\[(]%(name)s[\])]?)?!?$|(?:ENV|env)[\[(.]%(name)s[\])]?$|secrets?\.[A-Z0-9_]+$|vault:[\w./#\-]+$|"
    r"[A-Z0-9_]*(?:PASS|PWD|MDP|SECRET|KEY|TOKEN|AUTH|CRED)[A-Z0-9]*(?:_[A-Z0-9]+)*$|[A-Z]+(?:_[A-Z]+)+$|"  # the name of a variable
    r"[A-Za-z][A-Za-z0-9+.\-]*://[\w.\-]|//[\w\-]+\.[a-z]|(?:~|\.{1,2})?(?:/[\w.\-]+){2,}/?$|(?:\.{1,2}/)?[\w.\-]+(?:/[\w.\-]+)+\.[a-z]{1,5}(?::[\d\-]+)?$|[@#][^\W\d]+$)"  # an address, a file, whom to ask
    % {"name": r"(?:['\"]?[\w.\-]+['\"]?)?"})
_MAIL = re.compile(r"[\w.+\-]{2,}@[\w\-]+(?:\.[\w\-]+)*\.[A-Za-z]{2,}$")
_CALL = re.compile(r"[A-Za-z_][A-Za-z_.]*\((?:['\"][\w.\-/ ]*['\"]?|[A-Za-z_][\w.]*(?:\[['\"\w.\-]*\]?)?)?(?:,.*)?$")
_WHOLE = re.compile(
    r"(?i)(?:v?\d{1,4}(?:\.\d{1,4})+(?:-(?:alpha|beta|rc|dev)[\w.]*)?|"  # a version, a date with or without its hour
    r"(?:(?:19|20)\d\d[-/.](?:0?[1-9]|1[0-2])(?:[-/.]\d{1,2})?|\d{1,2}[-/.]\d{1,2}[-/.](?:19|20)?\d\d|\d{1,2}[-/.](?:19|20)\d\d)(?:T\d\d:\d\d[\d:.]*Z?)?)$")
_MEASURE_OR_METHOD = re.compile(
    r"(?i)(?:\d+[-+]?(?:char(?:acter)?s?|car(?:act[èe]res?)?|digits?|chiffres?|days?|jours?|weeks?|semaines?|months?|mois|years?|ans?|hours?|heures?|h|min(?:ute)?s?|"
    r"sec(?:ond)?s?|secondes?|bits?|octets?|bytes?)|sha[-_]?(?:1|2|3|224|256|384|512)|aes[-_]?(?:128|192|256)|rsa[-_]?\d{4}|md[45]|wpa[23]?|oauth[12]?|base(?:32|58|64|85)|"
    r"utf[-_]?(?:8|16|32)|tls[-_]?1?|argon2|pbkdf2|fido2?|iso[-_]?\d{4,5}|windows[-_]?(?:7|8|10|11|20\d\d)|(?:office|microsoft)[-_]?(?:365|20\d\d))(?P<rest>[-_/+]\D+)?$")
_POINTING = set("see voir ask in to be not by with from same as dans chez par avec non pas demander".split())  # an article alone (« La-Rose-2024 ») points nowhere
_WORDS_ONLY = re.compile(r"(?:[^\W\d_]?[^\W\d_A-Z]*|[^\W\d_a-z]+)")  # one word: lower case, capitalised, or all capitals
_ENDS = re.compile(r"(?:\s*[\"'*_`»”)\]])*\s*(?:$|[|.,;\n(<–—])")
_STANDS_ALONE = re.compile(r"(?:\s*[\"'*_`»”)\]])*(?:$|\s*[|.,;:!?\n(<–—]|\s+(?:and|or|for|on|since|until|but|at|in|to|now|with|et|ou|pour|sur|depuis|mais|à|dans|avec|jusqu)\b)")


def _worded(value: str) -> List[str]:
    """The parts of a value made of words and short numbers alone (« see-the-1password-vault-entry »); [] when one part is neither, as in a key."""
    parts = [p for p in re.split(r"[-_/.:+&'’]", value) if p]
    return parts if all(re.fullmatch(r"[A-Za-z]{0,2}\d{1,4}", p) or _WORDS_ONLY.fullmatch(p) or p.lower() == "1password" for p in parts) else []


def _mixed(value: str) -> bool:
    """Whether a value has digits, symbols, small letters and capitals, as a strong password does."""
    return all(any(test(c) for c in value) for test in (str.isdigit, str.isupper, str.islower, lambda c: not c.isalnum()))


def _elsewhere(value: str) -> bool:
    """Whether a value says where a secret is, when it changed or what it must be, and is none itself. A strong mixture is no address, call nor phrase, and
    what follows a length or a method is words, with no digit. Past a thousand characters, it says nothing of the kind."""
    if len(value) > 1000:
        return False
    if value in _HARMLESS or _KEPT_IN.match(value) or _POINTS.match(value) or _WHOLE.match(value) or (_MAIL.match(value) or _CALL.match(value)) and not _mixed(value):
        return True
    said = _MEASURE_OR_METHOD.match(value)
    if said and (not said.group("rest") or _worded(said.group("rest"))):
        return True
    parts, own = _worded(value), re.sub(r"(?i)1password", "", value)
    return len(parts) > 1 and ((any(p.lower() in _POINTING for p in parts) and not _mixed(own)) or (len(parts) <= 3 and not any(c.isdigit() for c in own)))


def _accept_said(kind: Any, match: "re.Match") -> bool:
    """Whether one of ``_SAID_PATTERNS`` found a secret."""
    if kind is None:
        return True
    value = match.group("value")
    if kind == "mixed":  # a key is made by a machine: words and short numbers are a name
        return bool(re.search(r"[A-Za-z]", value) and re.search(r"\d", value)) and not _elsewhere(value) and not _worded(value)
    if kind == "address":
        named = value.strip("*x•.").lower().replace("-", "").replace("_", "")
        local = match.group("host").lower().startswith(("localhost", "127.")) and value == match.group("who")
        return bool(named) and not local and not _elsewhere(value) and named not in ("password", "passwd", "pass", "pwd", "secret", "token", "mdp", "motdepasse", "yourpassword")
    if kind == "password":  # what a table's row or the page's markup puts after it is no part of it
        value = re.split(r"</|<br|<[a-z\-]+ ", value, maxsplit=1)[0]
        line = match.string[match.string.rfind("\n", 0, match.start()) + 1:match.start()]
        value = value.split("|", 1)[0] if line.lstrip().startswith("|") else value
    if kind in ("password", "said", "beside", "paired", "marked"):
        after = match.string[match.start("value") + len(value.rstrip(".,;:'\"»”)`*_?")):]
        long = len(re.sub(r"(?:\*\*|__)$", "", value.strip("'\"«»“”()`").rstrip(".,;:'\"»”)`"))) >= 6  # its own last sign counts (« Au759? »)
        value = value.strip("'\"«»“”()`*_").rstrip(".,;:'\"»”)`*_?")
        if not long or set(value) <= set("*x•.") or value.startswith("[") or _elsewhere(value):
            return False
        has_digit = any(c.isdigit() for c in value)
        has_symbol = any(c in _PASSWORD_SYMBOLS for c in value)
        has_case = any(c.isupper() for c in value) and any(c.islower() for c in value)
        if kind == "password" and value[1:].islower() and value.isalpha():  # « Password: Croissant », not « Password: Stored in the safe »
            return value[0].isupper() and bool(_ENDS.match(after))
        if kind == "password":
            return has_digit or has_symbol or has_case
        # With no sign before it, a password is told from a word by its digits, and in a sentence from the name of a thing (« SHA-3 hashed ») by what
        # follows it.
        marked = any(c in "!@#$%^&*?" for c in value)
        if kind != "said":
            return has_digit and has_case and (marked or (kind == "paired" and not _worded(value)) or (kind == "beside" and not value.isalnum() and len(value) >= 10))
        return has_digit and (value.isdigit() or any(c.isalpha() for c in value)) and (marked or bool(_STANDS_ALONE.match(after)))
    return True


_MASK = "••••"
_WORD_BEFORE = re.compile(r"(?<![\w•])([^\W\d_]{1,30}[\s:=(«\"']+)$")


def _secret_matches(text: str) -> List[Tuple[str, "re.Match", int, int, bool]]:
    """(label, match, the secret's start and end, accepted) of every shape in text. The end is carried to the next space, so
    that nothing of a secret longer than its shape is left out."""
    found, none = [], {(label, match.span(1)) for label, pattern in _NO_SECRET.items() for match in pattern.finditer(text)}
    for patterns, accept in ((_SECRET_PATTERNS, _accept), (_SAID_PATTERNS, _accept_said)):
        for label, pattern, kind in patterns:
            for match in pattern.finditer(text):
                start, end = match.span("value") if "value" in pattern.groupindex else match.span()
                rest = re.compile(r"\S*").match(text, end)
                found.append((label, match, start, len(text) if label == "private key" else rest.end() if rest else end,
                              (label, (start, end)) not in none and accept(kind, match)))
    return found


def _masked(text: str, matches: Iterable[Tuple[str, "re.Match", int, int, bool]]) -> str:
    """text with what each shape holds masked, a shape the checks let through included."""
    out, at = "", 0
    for start, end in sorted((m[2], m[3]) for m in matches):
        if start >= at:
            out += text[at:start] + _MASK
        at = max(at, end)
    return out + text[at:]


def find_secrets(text: str) -> List[Tuple[str, str]]:
    """[(the kind of secret or identifier shape, where it is)] in text, each kind once, Notion ids and Notion URLs left out.
    Where: the shape's own word, or the word before it, then the value masked (« door code •••• »); "" when no word tells."""
    if not text:
        return []
    found: Dict[str, str] = {}
    # The text as 0.6.0 read it, then with the ids that stand where a key does: most often they are one.
    for clean in dict.fromkeys((_SCRUB.sub(" ", text), _SCRUB.sub(lambda m: m.group(0) if _KEYED.search(text[max(0, m.start() - 120):m.start()]) else " ", text))):
        matches = _secret_matches(clean)
        for label, match, start, _end, accepted in matches:
            if not accepted or label in found:
                continue
            if "at" in match.re.groupindex:
                between = clean[match.end("at"):start]
                before = match.group("at") + (between if re.fullmatch(r"\s*[:=]?\s*", between) else " ")
            else:
                word = _WORD_BEFORE.search(_masked(clean[:start], [m for m in matches if m[3] <= start]))
                before = word.group(1) if word and not any(m[2] < start < m[3] for m in matches) else ""
            found[label] = "« %s%s »" % (" ".join(before.split()) + (" " if before[-1:].isspace() else ""), _MASK) if before else ""
    return list(found.items())
