"""The rule of the secrets: whatever abrain 0.6.0 refused is refused. ``secrets_060``
is what 0.6.0 took for a secret. Every value here is drawn or invented. Standard library only."""

import random
import string
import subprocess
import sys
import unittest
from pathlib import Path

from fixtures import checks  # noqa: F401  (fixtures puts lib/ on the path)
import secrets_060

LIB = Path(checks.__file__).resolve().parent
WORDS = ("tigre bleu croissant marlow sunflower hunter garden kettle rose pain secret vault coffre windows office base minute annee jour heure le la au ask see "
         "bitwarden admin lyon spring summer hiver soleil monkey").split()
LINKS = "avec sans dans par pour with from the same as see voir not".split()
MAKERS = "Microsoft Windows Office Samsung Netflix Iphone Google Freebox Livebox".split()
VAULTS = "Bitwarden 1Password LastPass KeePass Dashlane Coffre Trousseau vault secrets keychain".split()
UNITS = "h min sec days jours chars mois ans bits digits".split()
METHODS = "SHA-256 AES-256 WPA3 OAuth2 Base64 UTF-8 ISO-9001 TLS-1 Argon2".split()
SYMBOLS = "!@#$%&*?.-_+=:/()[]{};,~^"
LETTERS = string.ascii_letters + string.digits


def forms(r):
    """{the name of a form: what draws a value of it}: passwords as people and generators make them, then keys, then the other shapes."""
    word, cap = (lambda: r.choice(WORDS)), (lambda: r.choice(WORDS).capitalize())
    number = lambda: str(r.randint(1, 2099))  # noqa: E731
    some = lambda n, among=LETTERS: "".join(r.choice(among) for _ in range(n))  # noqa: E731
    leet = lambda w: "".join({"a": "4", "e": "3", "i": "1", "o": "0", "s": "5"}.get(c, c) if r.random() < .5 else c for c in w)  # noqa: E731
    digits = lambda n: some(n, string.digits)  # noqa: E731

    def card():
        start = "4" + digits(14)
        return next(start + d for d in string.digits if secrets_060._luhn(start + d))

    return {
        "password": {
            "random": lambda: some(r.randint(8, 16), LETTERS + SYMBOLS),
            "word, symbol, digits": lambda: cap() + r.choice(SYMBOLS) + number(),
            "digits, word, symbol": lambda: str(r.randint(1, 365)) + r.choice(["", ".", "-"]) + cap() + r.choice("!#$%&*?") + word(),
            "word, digits, symbol": lambda: cap() + number() + r.choice("!#$%&*?"),
            "an address in look": lambda: leet(word()).capitalize() + "@" + leet(word()) + "." + number(),
            "words joined, digits": lambda: r.choice("-_.").join([cap(), cap(), number()]),
            "words joined, no digit": lambda: r.choice("-_./").join(cap() for _ in range(r.randint(2, 3))),
            "a call in look": lambda: leet(word()).capitalize() + r.choice("([{") + str(r.randint(10, 999)) + word() + r.choice("$!%"),
            "a date, then a word": lambda: "%02d.%02d.%d%s%s" % (r.randint(1, 28), r.randint(1, 12), r.randint(1960, 2026), r.choice("!-#_"), cap()),
            "a version, then a word": lambda: "%d.%d%s%s" % (r.randint(0, 20), r.randint(0, 20), cap(), r.choice(["", "!" + word()])),
            "capitals and digits": lambda: word().upper() + r.choice(["", "_", "-"]) + number(),
            "ends in =": lambda: some(r.randint(6, 14)) + r.choice(["=", "=="]),
            "a length, then a word": lambda: str(r.randint(1, 99)) + r.choice(["", "-"]) + r.choice(UNITS) + r.choice(["-", "!", "_", ""]) + cap(),
            "a method, then a word": lambda: r.choice(METHODS) + r.choice("-!_/") + cap() + r.choice(["", number()]),
            "a product and a year": lambda: r.choice(MAKERS) + r.choice(["", "-", "_"]) + str(r.randint(1990, 2027)) + r.choice(["", "!", "$"]),
            "a vault, then a value": lambda: r.choice(VAULTS) + r.choice(":/-_.!") + r.choice([lambda: some(9), number, lambda: cap() + number()])(),
            "words that link, digits": lambda: "-".join([word(), r.choice(LINKS), word(), number()]),
            "words that link, no digit": lambda: r.choice("-_.").join([word(), r.choice(LINKS), cap()]),
            "a variable in look": lambda: r.choice(["$%s", "${%s", "$(%s", "%%%s", "{{%s", "@%s", "#%s", "//%s", "~/%s"]) % (cap() + number() + r.choice(["", "!" + word()])),
            "a path in look": lambda: "/".join([word(), cap() + r.choice(["", "!"]), number()]),
            "accents": lambda: r.choice(["Été", "Forêt", "Crème", "Noël"]) + r.choice(["-", "!", ""]) + number(),
        },
        "key or token": {
            "letters and digits": lambda: some(r.randint(16, 48)),
            "base64": lambda: some(r.randint(20, 44), LETTERS + "+/") + r.choice(["", "=", "=="]),
            "base64 for addresses": lambda: some(r.randint(20, 44), LETTERS + "_-"),
            "hexadecimal": lambda: some(r.choice([40, 64]), "0123456789abcdef"),
            "groups of four": lambda: "-".join(some(4, string.ascii_uppercase + string.digits) for _ in range(5)),
            "a prefix": lambda: "%s_%s_%s" % (r.choice(["mk", "pk", "key", "app"]), r.choice(["live", "prod"]), some(24)),
            "two parts": lambda: some(12) + "." + some(24),
            "words and digits": lambda: "-".join([word(), r.choice(LINKS), word(), word(), number()]),
            "a path in look": lambda: "/".join([word(), word(), word(), cap() + number()]),
            "a variable in look": lambda: "_".join([word().upper(), "API", "KEY", word().upper(), number()]),
            "a date, then words": lambda: "%d-%02d-%02d-%s-%s" % (r.randint(1990, 2027), r.randint(1, 12), r.randint(1, 28), word(), word()),
        },
        "": {  # the shapes that are written with their own words
            "a door code": lambda: r.choice(["Digicode : ", "door code: ", "PIN ", "code d'accès : ", "access code = "]) + r.choice([digits(4), digits(5) + "B", digits(3) + "#", digits(3) + "-" + word()]),
            "a card": lambda: "Card " + card(),
            "an account": lambda: r.choice(["numéro de compte : ", "account number ", "RIB "]) + digits(r.randint(8, 20)),
            "a social-security number": lambda: "SSN %03d-%02d-%04d" % (r.randint(1, 600), r.randint(1, 99), r.randint(1, 9999)),
            "a tax number": lambda: "numéro fiscal " + r.choice("0123") + digits(12),
            "a token": lambda: r.choice(["ghp_", "ntn_", "github_pat_", "sk-proj-", "secret_"]) + some(40),
        },
    }


NAMES = {"password": ("Password", "password", "PASSWORD", "Mot de passe", "mot de passe", "mdp", "MDP", "pwd", "passwd", "Passcode", "The router password", "Wi-Fi password"),
         "key or token": ("api_key", "API key", "token", "Token", "client_secret", "SECRET KEY", "access token", "auth-token", "Bearer", "secret")}
SIGNS = (": ", " : ", "=", " = ", ":", ":  ", ":\n", ":\n\n", "=\n", " :\n  ", ": \n \n", "\u00a0: ", ":\u00a0", "\u202f:\u00a0", "\t:\t", "\n: ")
PLACES = ("%s", "%s", "- %s", "Set-up notes.\n\n%s\n\nThen restart.", "Login: shop\n%s\nMAIL_HOST=smtp.example.com:587", "| Wi-Fi | %s | 2026 |", "|%s|", "%s, for the shop", "(%s)", "%s<br>Login: shop2",
          "Password: none\n%s", "%s Then Login: paul", "> **Note** %s", "1. %s\n2. Password: none")


def kept(text):
    """The secrets 0.6.0 refused in text."""
    return list(secrets_060.values(text))


class TestWhat060Refused(unittest.TestCase):
    DRAWN = 40000

    def test_the_places_hold_no_secret_of_their_own(self):
        """One would hide a drawn password that passes."""
        for place in PLACES:
            with self.subTest(place):
                self.assertEqual((checks.find_secrets(place % "here"), kept(place % "here")), ([], []))

    def test_nothing_it_refused_passes(self):
        r = random.Random(60)
        drawn = [(named, form, draw) for named, group in forms(r).items() for form, draw in group.items()]
        refused, passed = {form: 0 for form in ((n, f) for n, f, _ in drawn)}, []
        for index in range(self.DRAWN):
            named, form, draw = drawn[index % len(drawn)]
            text = r.choice(PLACES) % ((r.choice(NAMES[named]) + r.choice(SIGNS) if named else "") + draw())
            before = kept(text)
            refused[named, form] += bool(before)
            missing = {kind for kind, _value in before} - set(checks.find_secret_shapes(text)) if before else ()
            if missing:
                passed.append((form, text, sorted(missing)))
        self.assertEqual(passed[:20], [], "%d of %d pass" % (len(passed), self.DRAWN))
        self.assertGreater(sum(refused.values()), 20000)  # what 0.6.0 let through proves nothing
        self.assertEqual([form for form, count in refused.items() if count < 100], [])

    def test_its_patterns_are_run_as_they_were(self):
        """A shape it did not have goes to ``_SAID_PATTERNS``."""
        shape = lambda patterns: [(label, pattern.pattern, pattern.flags, kind) for label, pattern, kind in patterns]  # noqa: E731
        self.assertEqual(shape(checks._SECRET_PATTERNS), shape(secrets_060._SECRET_PATTERNS))
        self.assertEqual(checks._SCRUB.pattern, secrets_060._SCRUB.pattern)

    def test_the_forms_that_once_passed(self):
        for text in ("Password: MONKEY2024", "Password:\nxK9mP2vQ7=", "Password: 24h-Marlow", "Password: Microsoft2024", "Password: Bitwarden:xK9mP2vQ7", "Mot de passe : soleil-avec-lune-99",
                     "Password:\n\nTigre9!bleu", "Password:\u00a0Tigre9!bleu", "Mot de passe\u00a0:\u00a0Tigre9!bleu", "Password: Soleil-Maison", "Password: P@ssw0rd.2024", "Password: 4.8Tigre!bleu"):
            with self.subTest(text):
                self.assertEqual(checks.find_secret_shapes(text), ["password"])


class TestAHarmlessWord(unittest.TestCase):
    """A vault's bare name or what a form says is refused straight after « Password: », as 0.6.0 did, since the password may follow it; every other wording says it."""

    def test_after_a_plain_name_it_is_refused_with_what_follows(self):
        for text in ("Password: Bitwarden", "Password: 1Password", "Mot de passe : Inchangé", "Password: self-service", "Password: Coffre Soleil-Maison", "Password: Bitwarden kQzWvXrTpLm",
                     "Password: Bitwarden\nxK9mP2vQ7", "Password: Bitwarden xK9mP2vQ7", "Password: Stored Tigre9!bleu", "Password: Unchanged (Hunter22!)", "Password: 1Password / Tigre!bleu"):
            with self.subTest(text):
                self.assertEqual(checks.find_secret_shapes(text), ["password"])

    def test_said_otherwise_it_passes(self):
        for value in sorted(checks._HARMLESS):
            for text in ("The password is in %s", "Password: see %s, entry Shop", "Mot de passe : voir %s", "MYSQL_PASSWORD=%s", "**Password**: %s"):
                with self.subTest(text % value):
                    self.assertEqual(checks.find_secrets(text % value), [])


class TestLongTexts(unittest.TestCase):
    """The guard has twenty seconds, and a write it has not answered by then is refused (``onFailure`` in hooks.json). Two runs of blanks side by side in
    a pattern pass that on a few hundred of them. 0.6.0's access code has two after « PIN » and is run as it was: about 70,000 blanks reach the limit."""

    TEXTS = """[a + s * (20000 // len(s)) + z for a, s, z in (
        ("password:", " ", ""), ("password:", "\\n", ""), ("password:", " \\n", ""), ("password:", "* ", ""), ("password:", "\\"", ""), ("password", " ", ""), ("password is", " ", ""),
        ("password is", "\\n", ""), ("password of", " ", ""), ("password ", "of the ", ""), ("password |", " ", ""), ("token:", " ", ""), ("token is", " ", ""), ("door code:", " ", ""),
        ("door code is", " ", ""), ("login", " ", ""), ("login:", " ", ""), ("login abc", " ", ""), ("account ", "a", ""), ("account a@", "a.", ""), ("the password is Tigre-42", " ", ""),
        ("DB_PASSWORD=", "PASS", "!"), ("DB_PASSWORD=", "PASS_", "!"), ("DB_PASSWORD=", "vault/", "!"), ("DB_PASSWORD=", "a.", "!"), ("DB_PASSWORD=", "ab-", "1"), ("ab://a", ":", ""),
        ("", "password: ", ""), ("", "password:\\n", ""), ("", "account-", ""), ("", "a_b_", ""), ("", "| password | x |\\n", ""), ("", "api_key: 0123456789abcdef0123456789abcdef ", ""))]"""

    def test_none_takes_long(self):
        code = "import sys; sys.path.insert(0, %r); import checks\nfor text in %s: checks.find_secrets(text)" % (str(LIB), self.TEXTS)
        self.assertEqual(subprocess.run([sys.executable, "-B", "-c", code], timeout=60).returncode, 0)


if __name__ == "__main__":
    unittest.main()
