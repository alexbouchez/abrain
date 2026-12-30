"""The shapes of a secret, and their rule: whatever abrain 0.6.0 refused is refused. ``secrets_060``
is what 0.6.0 took for a secret. Every value here is drawn or invented. Standard library only."""

import random
import re
import string
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LIB = HERE.parent / "lib"
sys.path[:0] = [str(HERE), str(LIB)]

import secret_shapes  # noqa: E402
import secrets_060  # noqa: E402
from secret_shapes import find_secrets  # noqa: E402

WORDS = ("tigre bleu croissant marlow sunflower hunter garden kettle rose pain secret vault coffre windows office base minute annee jour heure le la au ask see "
         "bitwarden admin lyon spring summer hiver soleil monkey").split()
LINKS = "avec sans dans par pour with from the same as see voir not".split()
MAKERS = "Microsoft Windows Office Samsung Netflix Iphone Google Freebox Livebox".split()
VAULTS = "Bitwarden 1Password LastPass KeePass Dashlane Coffre Trousseau vault secrets keychain".split()
UNITS = "h min sec days jours chars mois ans bits digits".split()
METHODS = "SHA-256 AES-256 WPA3 OAuth2 Base64 UTF-8 ISO-9001 TLS-1 Argon2".split()
SYMBOLS = "!@#$%&*?.-_+=:/()[]{};,~^"
LETTERS = string.ascii_letters + string.digits

ID = "4a1f" * 8  # an id as Notion writes them, made up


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


def find_secret_shapes(text):
    """The kinds of secret found in text."""
    return [label for label, _where in find_secrets(text)]


def kept(text):
    """The secrets 0.6.0 refused in text."""
    return list(secrets_060.values(text))


class TestTheShapes(unittest.TestCase):
    """Passwords, tokens, keys, account, card, tax-reference and social-security numbers, access codes."""

    POSITIVES = {
        "password": "The router password: Hunter22!",
        "mot de passe": "Mot de passe : Tr0ub4dor&3",
        "API token": "Use ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
        "Notion token": "the token is ntn_" + "12345abcdeABCDE12345abcdeABCDE12345abcdeX",
        "JWT": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        "private key": "-----BEGIN RSA PRIVATE KEY-----\nMIIEow",
        "private key of PGP": "-----BEGIN PGP PRIVATE KEY BLOCK-----\nlQOY",
        "key assignment": "api_key = 9f8e7d6c5b4a39281706f5e4",
        "card": "Card 4111 1111 1111 1111 expires soon",
        "IBAN": "Pay to FR76 3000 6000 0112 3456 7890 189 please",
        "account number": "numéro de compte : 0012 3456 7890",
        "French social-security number": "NIR 1 85 05 78 006 084 91",
        "US social-security number": "SSN 123-45-6789",
        "tax-reference number": "numéro fiscal 1234567890123",
        "access code": "Digicode : 4821B",
    }

    NEGATIVES = {
        "Notion URL": "https://www.notion.so/Example-" + ID,
        "dashed uuid": "-".join((ID[:8], ID[8:12], ID[12:16], ID[16:20], ID[20:])),
        "card that fails Luhn": "4111 1111 1111 1112",
        "company registration number (14 digits)": "SIRET 123 456 789 00012",
        "IBAN with a bad checksum": "FR76 3000 6000 0112 3456 7890 188",
        "password kept elsewhere": "The password: stored in the vault",
        "prose about tokens": "The MCP token test is the owner's step; token: none here.",
        "date and amount": "On 2026-12-02 the quote was 12 500 EUR.",
        "pin a version": "pin the version 2.1 in the manifest",
        "a version pin, then a year": "dependency pin: 2024 is the last supported line",
        "a pin and a number": "with the new pin 1200 tests pass",
        "French social-security shape with a wrong key": "1 85 05 78 006 084 36",
    }

    # The ways a password or a key is written in a guide or a note, each with the part no refusal prints. Every value is invented, and the
    # keys are cut in two so that no scanner takes them for real ones.
    KEY = "9f8a7b6c5d4e" + "3f2a1b0c"
    WRITTEN = {
        "OPENAI_API_KEY=" + KEY: KEY, "MYSQL_PASSWORD: Hunter22!": "Hunter22", "AWS_SECRET_ACCESS_KEY=" + "wJalrXUtnFEMI/K7MDENG" + "/bPxRfiCYKEY1": "K7MDENG",
        "DB_PASS=Hunter22!": "Hunter22", "STRIPE_SECRET_KEY=" + KEY: KEY, "dbPassword: 'Hunter22!'": "Hunter22", '{"password": "Hunter22!", "user": "shop"}': "Hunter22",
        "postgres://admin:Hunter22x@db.example.com/shop": "Hunter22x", "redis://:Hunter22x@cache.example.com": "Hunter22x", "https://shop:croissant@files.example.com": "croissant",
        "Authorization: Bearer " + KEY: KEY, "npm_" + KEY + KEY: KEY, "hf_" + KEY + KEY: KEY, "sk_test_" + KEY + "9f8a": KEY, "SG." + KEY + "." + KEY + KEY: KEY,
        "The password is Hunter22!": "Hunter22", "the wifi password is Sunflower2026": "Sunflower2026", "The password for the staging site is now Hunter22, since Monday": "Hunter22",
        "Le mot de passe est Tr0ub4dor&3": "Tr0ub4dor", "le mot de passe du wifi est « Soleil2024 »": "Soleil2024", "Mot de passe du wifi : Soleil2024!": "Soleil2024",
        "Mot de passe Shopify : Soleil2024!": "Soleil2024", "**Password**: Hunter22!": "Hunter22", "**Mot de passe** du logiciel de caisse : `Soleil2024!`": "Soleil2024", "| Password | Hunter22! |": "Hunter22",
        "<td>Mot de passe</td>\n<td>Soleil2024!</td>": "Soleil2024", "wifi password Soleil2024!": "Soleil2024", "pw Hunter22!": "Hunter22", "login paul / Hunter22!": "Hunter22",
        "Identifiants : boutique@example.com / Soleil2024": "Soleil2024", "The password was changed to Hunter22!": "Hunter22", "The PIN is 4821": "4821", "The alarm code is 4821": "4821",
        "Le code de l'alarme est 4821": "4821", "Door code for the back entrance: 48B21": "48B21", "Code alarme atelier : 902 316": "902 316",
        'MDP_SMTP="Hunter22!"': "Hunter22", "MOT_DE_PASSE_BDD=c8Wn#Ry5pLq": "c8Wn", "**Admin login:** paul / Hunter22x": "Hunter22x", "Le mdp du site, c'est Soleil2024!": "Soleil2024",
        "AUTH_TOKEN = " + "7b2e9f4a1c8d3056" + "e9a2f7b4c1d8e360": "7b2e9f4a", "Clé API Mailroom : xkeysib-" + KEY: KEY, "enter the API key mk_" + KEY + "Xy in the tab": KEY,
        "Mot de passe administrateur du domaine : W!nd0ws-Cerise-2025": "Cerise", "clé WPA de la box : " + "9F3A7C21D8E4B605AA17": "9F3A7C21D8E4B605AA17",
        "sbp_" + KEY + KEY: KEY, "GOCSPX-" + KEY + "Ab1Cd2Ef": KEY, "ya29." + KEY + KEY: KEY, "pplx-" + KEY + KEY + "Ab1Cd2Ef": KEY, "xai-" + KEY * 4: KEY, "ops_eyJ" + KEY + KEY: KEY,
        "Le code de la porte est le 4512": "4512", "Code d'entrée : 48B21": "48B21", "Le code d’entrée est 4821": "4821",
        "log in as shop with the password Gravel.Meadow.1963": "Gravel", "Les accès de la boutique : shop@example.com / Figue&Romarin73": "Romarin73",
    }
    # What speaks of a password or a key and gives none: where it is, when it changed, what it must be.
    SPOKEN_OF = (
        "Password by self-service", "Password: see 1Password, entry « Shop »", "Password: see Bitwarden",
        "Mot de passe inchangé", "The password is in 1Password", "The password is 12 characters long", "The password is SHA-256 hashed",
        "Le mot de passe est dans le coffre 1Password", "Le mot de passe est valable 90 jours", "Password changed: 2026-12-24", "Mot de passe changé le : 24/12/2026",
        "DB_PASSWORD=${DB_PASSWORD}", "DB_PASSWORD=$DB_PASSWORD_2", "DB_PASSWORD=<your-password-1>", "DB_PASSWORD=\nDB_HOST=localhost:5432", "STRIPE_SECRET_KEY: STRIPE_SECRET_KEY_V2",
        "postgres://user:password@localhost:5432/shop",
        "postgres://shop:${DB_PASSWORD}@db.example.com", "postgres://postgres:postgres@localhost:5432/dev", "https://example.com:443/login?user=2",
        "Password: see SSO/Okta", "| Password | 1Password |", "| Token | 2026-12-24 |", "| Login | Password | Expires |", "The person who holds the password is Mathilde", "Password policy: 12-characters",
        "password reset for Windows11", "login page / checkout-v2", "The access code is sent by SMS", "Bearer tokens expire after 24 hours",
        "The token count is 128000", "Token budget: 200000-per-day-in-total", "The password form refuses Unicode", "Password: kept in the safe", "Password: ask IT on 4821",
        "Mot de passe : à demander à Nadia (poste 214)", "PASSWORD_MIN_LENGTH=12-characters", "API_KEY_HEADER=X-Api-Key-V2-Production", "building code: RE2020",
        "jean@marlow.example, Lyon-69003", "| jane@example.com | Devis-2026-12 |", "paul@example.com / Tel-0472-Bureau", "- sam@example.org, Room-B12-Floor-3",
        "| max@example.com | Order#Marlow12 |", "Compte client : jean@marlow.example / Lyon-69003",
        "identifiants : SSO / Google-Workspace-2", "The door code changes on 01/01/2027", "the page %s says which token to use" % ID,
    )

    def test_each_shape_is_found(self):
        for label, text in self.POSITIVES.items():
            with self.subTest(label):
                self.assertTrue(find_secret_shapes(text))

    def test_a_secret_is_found_however_it_is_usually_written_and_its_value_is_not_given(self):
        for text, value in self.WRITTEN.items():
            with self.subTest(text):
                found = find_secrets("To set it up:\n\n%s\n\nThen restart." % text)
                self.assertTrue(found)
                self.assertTrue(find_secrets(text))
                self.assertNotIn(value, str(found))

    def test_what_speaks_of_a_secret_and_gives_none_passes(self):
        for text in list(self.SPOKEN_OF) + list(self.NEGATIVES.values()):
            with self.subTest(text):
                self.assertEqual(find_secrets(text), [])
                self.assertEqual(find_secrets("Set-up notes.\n- %s\n- Restart the shop." % text), [])

    # Passwords that begin, or are cut, like something that holds none: an address, a call, a version, a date, a length, a vault, a phrase. Invented.
    LOOK_ALIKES = ("P@ssw0rd.2024", "Tigre@bleu.1987", "p@ssw0rd." + "com", "xK9(mP2$vQ7", "Kettle(52sunflower$", "4.8Tigre!bleu", "13.02.1975#Kettle", "17-10-1978-Rose", "2024.12!Marlow", "17.10.1978-Pain", "Au759?",
                   "24h!Tigre99", "12minotaure#X", "Windows11!Marlow", "Base64!Tigre", "Office365!", "Office-1547", "Vault!Tigre99", "Coffre-1845", "Vault-2026", "1Password!Tigre9", "Vault/Tigre9!", "La-Rose-2024",
                   "Au-Bon-Pain-75", "Le_Tigre_9", "secret.Tigre9!", "//Tigre9!bleu", "$(Tigre9!bleu", "TIGRE_2024", "Tig|re9!bleu", "xK9<mP2$vQ7")

    def test_a_password_that_begins_like_something_else_is_a_password(self):
        """An exception holds for a value it covers whole: the start of a strong password was read as an address, a call or a version, and it was written."""
        for value in self.LOOK_ALIKES:
            for text in ("Password: %s", "Mot de passe : %s", "- **Mot de passe** : %s", "MYSQL_PASSWORD=%s"):
                with self.subTest(text % value):
                    self.assertIn("password", find_secret_shapes(text % value))

    # What holds no secret and is refused all the same, as 0.6.0 did, each with a way to write it that passes.
    REFUSED_ALL_THE_SAME = {
        "token: see-the-1password-vault-entry": "token: see the 1Password vault entry", "token: 2026-12-24-release-notes": "token: see 2026-12-24-release-notes",
        "api_key: process.env.OPENAI_API_KEY_2": "OPENAI_API_KEY=process.env.OPENAI_API_KEY_2", "password: op://Shop/router/password2": "password: see op://Shop/router/password2",
        "secret: projects/shop/secrets/stripe-2": "secret: see projects/shop/secrets/stripe-2", "door code: 2026-12-24 update": "door code changed on 2026-12-24",
        "Password: Available in 1Password": "The password is available in 1Password", "Mot de passe : Disponible dans le coffre": "Le mot de passe est dans le coffre",
        "mdp : (demander à Nadia)": "mdp : demander à Nadia", "Password: unchanged<br>Login: shop2": "Password: unchanged\nLogin: shop2", "|Login|Password:none|2026|": "| Login | Password: none | 2026 |",
        "password: ${DB_PASSWORD:-changeme1}": "password: see ${DB_PASSWORD}", "PASSWORD=\nMAIL_HOST=smtp.example.com:587": "MAIL_PASSWORD=\nMAIL_HOST=smtp.example.com:587",
    }
    # After a plain « Password: », these too: a password may be made like any of them. Where 0.6.0 said nothing, they pass.
    AROUND = ("it-support@example.com", "nadia.roux@example.com, who holds it", "getpass.getpass()", "config.get('db.password')", "get_password(user)", "v2.14.3", "2.14.3-beta", "2026-12-24", "24/12/2026",
              "12-characters", "12-caractères-minimum", "90-days", "SHA-256", "WPA3-Personal", "Office365", "Windows11", "OAuth2", "1Password/Shop", "Bitwarden-Teams-2026", "1Password/Infra/NAS2",
              "config/secrets/db2", "secrets/stripe-2", "vault/prod/db2", "Bitwarden/Atelier-3", "coffre/NAS-2", "see-1Password-entry-12", "LastPass-shared-2026", "vault:secret/data/db#password",
              "see-the-vault", "voir-avec-Nadia", "same-as-staging", "/run/secrets/db2", "./secrets/db.txt", "${DB_PASSWORD}", "{{db_password_2}}", "$_ENV['WORKOS_PASSWORD_2']",
              "%DB_PASSWORD_2%", "DB_PASSWORD_2", "secrets.DB_PASSWORD_2", "process.env.DB_PASSWORD!,", "os.environ['DB_PASSWORD_2']", "https://vault.example.com/shop2")

    def test_what_is_refused_all_the_same_has_a_way_to_be_written(self):
        for text, passes in self.REFUSED_ALL_THE_SAME.items():
            with self.subTest(text):
                self.assertTrue(find_secrets(text))
                self.assertEqual(find_secrets(passes), [])
        for value in self.AROUND:
            with self.subTest(value):
                self.assertEqual(find_secret_shapes("Password: " + value), ["password"])
                for text in ("Password: see %s", "Mot de passe : voir %s", "DB_PASSWORD=%s", "**Password**: %s"):
                    self.assertEqual(find_secrets(text % value), [], text % value)

    def test_an_empty_password_does_not_hide_the_next_one(self):
        self.assertEqual(find_secret_shapes("DB_PASSWORD=\nMAIL_PASSWORD=Tigre9!bleu"), ["password"])

    def test_a_length_of_pine_is_no_code(self):
        """« PIN » in capitals is a wood too: a number with its unit, right after it; anything else is refused as before."""
        for text in ("Tasseaux de PIN 2400 mm", "PIN 2400 x 45 mm, raboté", "PIN 2400x45x27 mm", "PIN 2400\u00a0mm", "PIN 1200 cm"):
            with self.subTest(text):
                self.assertEqual(find_secrets(text), [])
        for text in ("PIN 2400", "PIN 4821 m'a été donné", "PIN 4821 mmm", "PIN 4821, 45 mm", "PIN: 4821 mm", "PIN 2400 mm, puis PIN 4821", "Code PIN 4821", "Le PIN est 4821", "digicode 2400 mm"):
            with self.subTest(text):
                self.assertTrue(find_secrets(text))

    def test_the_number_of_an_invoice_is_no_social_security_number(self):
        """Three digits, a month and a year, right after the word that says what it is; without that word, or with another number, it is refused as before."""
        for text in ("La facture 114-12-2026 est réglée.", "Devis 012-03-2027", "**Facture** n° 114-12-2026", "Invoice #114-12-2026, then quote 115-01-2027"):
            with self.subTest(text):
                self.assertEqual(find_secrets(text), [])
        for text in ("SSN 114-12-2026", "114-12-2026", "Facture 114-13-2026", "Facture 114-12-1826", "Facture réglée, SSN 114-12-2026", "Facture 114-12-2026, SSN 123-45-6789", "Factures : 114-12-2026", "RIB 114-12-2026",
                     "numéro de compte : facture 114-12-2026", "Mot de passe : Facture 114-12-2026", "Mot de passe : 114-12-2026"):
            with self.subTest(text):
                self.assertTrue(find_secrets(text))

    def test_a_pin_is_a_code_when_it_says_so(self):
        for text in ("PIN 4821", "PIN: 4821", "PIN=4821", "code pin : 4821", "Code PIN 4821", "pin code 4821", "PIN code: 4821",
                     "door code 4821", "digicode 48b21"):
            with self.subTest(text):
                self.assertEqual(find_secret_shapes(text), ["access code"])

    # The value of each positive above, every part of which stays out of a refusal.
    VALUES = {
        "password": "Hunter22!", "mot de passe": "Tr0ub4dor&3", "key assignment": "9f8e7d6c5b4a39281706f5e4", "card": "4111 1111 1111 1111",
        "IBAN": "FR76 3000 6000 0112 3456 7890 189", "account number": "0012 3456 7890", "French social-security number": "1 85 05 78 006 084 91",
        "US social-security number": "123-45-6789", "tax-reference number": "1234567890123", "access code": "4821B",
    }

    def test_where_it_is_said_by_the_words_beside_it_and_never_by_the_value(self):
        near = {"password": "« password: •••• »", "mot de passe": "« Mot de passe : •••• »", "API token": "« Use •••• »",
                "Notion token": "« is •••• »", "key assignment": "« api_key = •••• »", "card": "« Card •••• »",
                "IBAN": "« to •••• »", "account number": "« numéro de compte : •••• »", "French social-security number": "« NIR •••• »",
                "US social-security number": "« SSN •••• »", "tax-reference number": "« numéro fiscal •••• »", "access code": "« Digicode : •••• »"}
        for label, text in self.POSITIVES.items():
            value = self.VALUES.get(label) or text.split("\n")[0].split(" ", 0 if label == "private key" else 1)[-1]
            parts = [w for w in re.split(r"[\s-]+", value) if len(w) > 3 and any(c.isdigit() for c in w)] or [value]
            with self.subTest(label):
                said = " ".join(where for _kind, where in find_secrets(text))
                self.assertIn(near.get(label, ""), said)
                for part in parts:
                    self.assertNotIn(part, said)

    def test_a_secret_beside_another_is_not_the_word_quoted(self):
        token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
        for text, hidden in (("password: Correcthorse " + token, "Correcthorse"), ("mdp: lettersonly " + token, "lettersonly"), ("account number AB/1234 5678 9012", "AB")):
            with self.subTest(text):
                self.assertTrue(find_secrets(text))
                self.assertNotIn(hidden, str(find_secrets(text)))


class TestWhat060Refused(unittest.TestCase):
    DRAWN = 40000

    def test_the_places_hold_no_secret_of_their_own(self):
        """One would hide a drawn password that passes."""
        for place in PLACES:
            with self.subTest(place):
                self.assertEqual((find_secrets(place % "here"), kept(place % "here")), ([], []))

    def test_nothing_it_refused_passes(self):
        r = random.Random(60)
        drawn = [(named, form, draw) for named, group in forms(r).items() for form, draw in group.items()]
        refused, passed = {form: 0 for form in ((n, f) for n, f, _ in drawn)}, []
        for index in range(self.DRAWN):
            named, form, draw = drawn[index % len(drawn)]
            text = r.choice(PLACES) % ((r.choice(NAMES[named]) + r.choice(SIGNS) if named else "") + draw())
            before = kept(text)
            refused[named, form] += bool(before)
            missing = {kind for kind, _value in before} - set(find_secret_shapes(text)) if before else ()
            if missing:
                passed.append((form, text, sorted(missing)))
        self.assertEqual(passed[:20], [], "%d of %d pass" % (len(passed), self.DRAWN))
        self.assertGreater(sum(refused.values()), 20000)  # what 0.6.0 let through proves nothing
        self.assertEqual([form for form, count in refused.items() if count < 100], [])

    def test_its_patterns_are_run_as_they_were(self):
        """A shape it did not have goes to ``_SAID_PATTERNS``."""
        shape = lambda patterns: [(label, pattern.pattern, pattern.flags, kind) for label, pattern, kind in patterns]  # noqa: E731
        self.assertEqual(shape(secret_shapes._SECRET_PATTERNS), shape(secrets_060._SECRET_PATTERNS))
        self.assertEqual(secret_shapes._SCRUB.pattern, secrets_060._SCRUB.pattern)

    def test_the_forms_that_once_passed(self):
        for text in ("Password: MONKEY2024", "Password:\nxK9mP2vQ7=", "Password: 24h-Marlow", "Password: Microsoft2024", "Password: Bitwarden:xK9mP2vQ7", "Mot de passe : soleil-avec-lune-99",
                     "Password:\n\nTigre9!bleu", "Password:\u00a0Tigre9!bleu", "Mot de passe\u00a0:\u00a0Tigre9!bleu", "Password: Soleil-Maison", "Password: P@ssw0rd.2024", "Password: 4.8Tigre!bleu"):
            with self.subTest(text):
                self.assertEqual(find_secret_shapes(text), ["password"])


class TestAHarmlessWord(unittest.TestCase):
    """A vault's bare name or what a form says is refused straight after « Password: », as 0.6.0 did, since the password may follow it; every other wording says it."""

    def test_after_a_plain_name_it_is_refused_with_what_follows(self):
        for text in ("Password: Bitwarden", "Password: 1Password", "Mot de passe : Inchangé", "Password: self-service", "Password: Coffre Soleil-Maison", "Password: Bitwarden kQzWvXrTpLm",
                     "Password: Bitwarden\nxK9mP2vQ7", "Password: Bitwarden xK9mP2vQ7", "Password: Stored Tigre9!bleu", "Password: Unchanged (Hunter22!)", "Password: 1Password / Tigre!bleu"):
            with self.subTest(text):
                self.assertEqual(find_secret_shapes(text), ["password"])

    def test_said_otherwise_it_passes(self):
        for value in sorted(secret_shapes._HARMLESS):
            for text in ("The password is in %s", "Password: see %s, entry Shop", "Mot de passe : voir %s", "MYSQL_PASSWORD=%s", "**Password**: %s"):
                with self.subTest(text % value):
                    self.assertEqual(find_secrets(text % value), [])


class TestLongTexts(unittest.TestCase):
    """A hook that reads a write has a time limit. Two runs of blanks side by side in a pattern pass it on a few hundred of them. 0.6.0's access code has
    two after « PIN » and is run as it was: about 70,000 blanks take twenty seconds."""

    TEXTS = """[a + s * (20000 // len(s)) + z for a, s, z in (
        ("password:", " ", ""), ("password:", "\\n", ""), ("password:", " \\n", ""), ("password:", "* ", ""), ("password:", "\\"", ""), ("password", " ", ""), ("password is", " ", ""),
        ("password is", "\\n", ""), ("password of", " ", ""), ("password ", "of the ", ""), ("password |", " ", ""), ("token:", " ", ""), ("token is", " ", ""), ("door code:", " ", ""),
        ("door code is", " ", ""), ("login", " ", ""), ("login:", " ", ""), ("login abc", " ", ""), ("account ", "a", ""), ("account a@", "a.", ""), ("the password is Tigre-42", " ", ""),
        ("DB_PASSWORD=", "PASS", "!"), ("DB_PASSWORD=", "PASS_", "!"), ("DB_PASSWORD=", "vault/", "!"), ("DB_PASSWORD=", "a.", "!"), ("DB_PASSWORD=", "ab-", "1"), ("ab://a", ":", ""),
        ("", "password: ", ""), ("", "password:\\n", ""), ("", "account-", ""), ("", "a_b_", ""), ("", "| password | x |\\n", ""), ("", "api_key: 0123456789abcdef0123456789abcdef ", ""))]"""

    def test_none_takes_long(self):
        code = "import sys; sys.path.insert(0, %r); import secret_shapes\nfor text in %s: secret_shapes.find_secrets(text)" % (str(LIB), self.TEXTS)
        self.assertEqual(subprocess.run([sys.executable, "-B", "-c", code], timeout=60).returncode, 0)


if __name__ == "__main__":
    unittest.main()
