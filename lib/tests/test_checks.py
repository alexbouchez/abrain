"""Unit tests of lib/checks.py: one class per check of the guard (``checks.CHECKS``),
each with cases that pass and cases that fail. Standard library only:

    python3 -m unittest discover -s lib/tests
"""

import json
import re
import unittest
from pathlib import Path

from fixtures import (  # noqa: F401  (fixtures puts lib/ on the path)
    AGENT_DISABLED, AGENT_OK, AGENT_PRIVATE_ONLY, AGENT_UNKNOWN, BEFORE_THE_FIELDS, BEFORE_THE_MARK, COLLEAGUE, COMPANY, COMPANY_GROUP,
    COMPANY_PROJECT_ROW, COMPANY_SETTINGS, COMPANY_WIKI_DS, DECISION, DOSSIER, DOSSIER_2, EMPLOYEE, MEMORY, ORG,
    OWNER, PACKS, PERSON, SOURCE, PERSONAL, PERSONAL_DOSSIER_ROW, PERSONAL_SETTINGS, PROJECT, PROJECT_2, PROJECT_GROUP,
    REGISTRY_ROW, ROW, TASK, UNBOUND, as_sent, bindings, call, checks, company_binding, company_record, create, decision,
    deal, dossier, ds, fact, memory, new_id, person, personal_binding, personal_record, project, task, update,
)
from fixtures import create as _create_row
import fixtures  # noqa: E402

ALLOW, ASK, DENY = checks.ALLOW, checks.ASK, checks.DENY
IMPORT = {"run": "import"}
# What a session keeps of a page it knows to be in no wiki, such as one listed by an entity's row (``session.place_page``).
IN_NO_WIKI = [checks.normalize_id(COMPANY_WIKI_DS)]
WRITER = [checks.person_value(OWNER)]


def older_bindings():
    """A company workspace not rebuilt since a page under an entity's row was refused: its text still says who wrote it."""
    return bindings(company=company_binding(pack_version=BEFORE_THE_FIELDS["company"]))


# The name the company pack gives the old Memory database now; the
# bindings still key it "Memory", and the pack keeps that name under ``formerly``.
MEMORY_NAME = next(d["name"] for d in PACKS["company"]["databases"] if "Memory" in (d.get("formerly") or []) or d["name"] == "Memory")


def create(connection, database, properties, content="", context=None, all_bindings=None, **page_extra):
    """``fixtures.create``, except that a row of the Memory database is sent the way the script that
    imports the old rows sends it (``run: import``). A session's new row there
    is held to the write rules (``TestMemoryArchive``), while the row rules these tests exercise (required
    fields, Access, Sensitive, source, scope...) still hold for the rows the import writes."""
    if database == "Memory":
        context = dict(context or {}, **IMPORT)
    return _create_row(connection, database, properties, content, context, all_bindings, **page_extra)


class Base(unittest.TestCase):
    def assertAllowed(self, verdict):
        self.assertEqual(verdict.outcome, ALLOW, verdict.reason)

    def assertDenied(self, verdict, check):
        self.assertEqual(verdict.outcome, DENY, "expected a deny by %s, got %s" % (check, verdict.as_dict()))
        self.assertIn(check, verdict.checks, verdict.reason)


class TestBaselineRows(Base):
    """The valid rows the other tests start from pass every check."""

    def test_company_rows(self):
        self.assertAllowed(create(COMPANY, "Memory", memory()))
        self.assertAllowed(create(COMPANY, "Tasks", task()))
        self.assertAllowed(create(COMPANY, "Memory", fact()))
        self.assertAllowed(create(COMPANY, "Memory", decision()))
        self.assertAllowed(create(COMPANY, "Projects", project()))
        self.assertAllowed(create(COMPANY, "People", person()))
        self.assertAllowed(create(COMPANY, "Deals", deal()))

    def test_personal_rows(self):
        self.assertAllowed(create(PERSONAL, "Memory", memory(personal_record)))
        self.assertAllowed(create(PERSONAL, "Tasks", task(personal_record)))
        self.assertAllowed(create(PERSONAL, "Memory", fact(personal_record)))
        self.assertAllowed(create(PERSONAL, "Memory", decision(personal_record)))
        self.assertAllowed(create(PERSONAL, "Dossiers", dossier()))

    def test_not_a_write_tool(self):
        self.assertAllowed(call(COMPANY, "notion-fetch", {"id": COMPANY_SETTINGS}))
        self.assertAllowed(call(COMPANY, "notion-search", {"query": "password: Hunter22!"}))


class TestWrongConnection(Base):
    """A create into a data source that is not in the binding of the connection named in the tool: deny, naming the right connection."""

    def test_personal_database_through_the_company_connection(self):
        tool_input = {"parent": {"data_source_id": bindings()[PERSONAL]["databases"]["Memory"]["data_source_id"]},
                      "pages": [{"properties": memory(personal_record)}]}
        verdict = call(COMPANY, "notion-create-pages", tool_input)
        self.assertDenied(verdict, "wrong-connection")
        self.assertIn(PERSONAL, verdict.reason)

    def test_unknown_data_source(self):
        tool_input = {"parent": {"data_source_id": new_id("9999")}, "pages": [{"properties": {"Name": "x"}}]}
        verdict = call(COMPANY, "notion-create-pages", tool_input)
        self.assertDenied(verdict, "wrong-connection")
        self.assertIn("not in the binding", verdict.reason)

    def test_database_id_and_collection_url_are_read(self):
        db = bindings()[COMPANY]["databases"]["Memory"]
        for parent in ({"database_id": db["database_id"]}, {"data_source_id": "collection://" + db["data_source_id"]}):
            self.assertAllowed(call(COMPANY, "notion-create-pages", {"parent": parent, "pages": [{"properties": memory()}]}, context=IMPORT))

    def test_wiki_data_source_is_bound(self):
        page = {"properties": {"title": "Voice", "Written by": "Agent", "Status": "Draft", "Author": WRITER}, "content": "Our voice.\n## Sources\n- https://example.org/brand-workshop"}
        self.assertAllowed(call(COMPANY, "notion-create-pages", {"parent": {"data_source_id": COMPANY_WIKI_DS}, "pages": [page]}))


class TestNoParent(Base):
    """A create with no parent (it would make a private page): deny."""

    def test_no_parent(self):
        self.assertDenied(call(COMPANY, "notion-create-pages", {"pages": [{"properties": {"title": "Notes"}}]}), "no-parent")

    def test_draft_mode(self):
        self.assertDenied(call(PERSONAL, "notion-create-pages", {"creation_mode": "draft", "pages": [{"properties": {"title": "Notes"}}]}), "no-parent")

    def test_notion_memory_parent_is_allowed(self):
        """Parent "memory" is where abrain:remember writes (Notion's native memory,
        notion://docs/memory), in either workspace. It does not count as a create with no parent."""
        for connection in (COMPANY, PERSONAL):
            with self.subTest(connection):
                tool_input = {"parent": "memory", "pages": [{"properties": {"title": "Communication style", "Type": "Preference"}, "content": "Short sentences."}]}
                self.assertAllowed(call(connection, "notion-create-pages", tool_input))

    def test_notion_memory_parent_still_meets_the_secret_check(self):
        tool_input = {"parent": "memory", "pages": [{"properties": {"title": "Access"}, "content": "password: Hunter22!"}]}
        self.assertDenied(call(COMPANY, "notion-create-pages", tool_input), "secret-shape")

    def test_a_disabled_agent_may_not_write_native_memory_either(self):
        tool_input = {"parent": "memory", "pages": [{"properties": {"title": "Notes"}}]}
        self.assertDenied(call(COMPANY, "notion-create-pages", tool_input, context={"agent_id": AGENT_DISABLED}), "agent-scope")

    def test_page_parent_is_allowed(self):
        tool_input = {"parent": {"page_id": COMPANY_SETTINGS}, "pages": [{"properties": {"title": "Notes"}, "content": "plain page"}]}
        self.assertAllowed(call(COMPANY, "notion-create-pages", tool_input))


class TestOtherWorkspaceId(Base):
    """A Notion page id or URL recorded for the other connection, in properties or content: deny."""

    def test_personal_page_in_company_content(self):
        content = "See https://www.notion.so/Settings-%s for the rest." % PERSONAL_SETTINGS.replace("-", "")
        verdict = create(COMPANY, "Memory", memory(), content=content)
        self.assertDenied(verdict, "other-workspace-id")
        self.assertIn(PERSONAL, verdict.reason)

    def test_personal_row_in_company_relation(self):
        self.assertDenied(create(COMPANY, "Memory", memory(People=[PERSONAL_DOSSIER_ROW])), "other-workspace-id")

    def test_company_row_in_personal_content(self):
        verdict = create(PERSONAL, "Memory", memory(personal_record), content="Linked: %s" % COMPANY_PROJECT_ROW)
        self.assertDenied(verdict, "other-workspace-id")

    def test_company_addresses_in_personal_write_in_every_form_the_mcp_returns(self):
        """No address the hosted MCP returned on 02-12-2026 carried a workspace name:
        the forms below are the ones it returned, and each is caught by the id
        inside it, the binding's ids being the only mark of a workspace."""
        company = company_binding()
        view = new_id("c7c7")
        company["databases"]["Projects"]["view_ids"] = [view.replace("-", "")]
        db = company["databases"]["Projects"]
        forms = ["https://app.notion.com/p/%s" % COMPANY_PROJECT_ROW.replace("-", ""),            # fetch, rows, view, search
                 "https://app.notion.com/%s" % COMPANY_PROJECT_ROW.replace("-", ""),              # SQL
                 "https://app.notion.com/p/%s?pvs=204" % db["database_id"].replace("-", ""),      # a fetch envelope's url
                 "collection://%s" % db["data_source_id"],                                         # a data source
                 "view://%s" % view,                                                                # a view of a pack database
                 "{{view://%s}}" % view]                                                            # as a database fetch prints it
        for form in forms:
            verdict = create(PERSONAL, "Memory", memory(personal_record), content="Read %s for context." % form,
                             all_bindings=bindings(company))
            self.assertDenied(verdict, "other-workspace-id")
        reason = create(PERSONAL, "Memory", memory(personal_record), content="view://%s" % view, all_bindings=bindings(company)).reason
        self.assertIn("a view of the Projects database", reason)
        self.assertNotIn("notion_url_prefixes", company)
        self.assertNotIn("notion_url_prefixes", checks.__doc__)

    def test_own_ids_are_allowed(self):
        self.assertAllowed(create(COMPANY, "Memory", memory(), content="See %s" % COMPANY_PROJECT_ROW))

    def test_unbound_connection_writing_into_a_bound_workspace(self):
        tool_input = {"parent": {"data_source_id": bindings()[COMPANY]["databases"]["Memory"]["data_source_id"]},
                      "pages": [{"properties": {"Title": "x"}}]}
        verdict = call(UNBOUND, "notion-create-pages", tool_input)
        self.assertDenied(verdict, "other-workspace-id")
        self.assertIn(COMPANY, verdict.reason)

    def test_unbound_connection_elsewhere_is_allowed(self):
        tool_input = {"parent": {"page_id": new_id("7777")}, "pages": [{"properties": {"title": "x"}, "content": "password: Hunter22!"}]}
        self.assertAllowed(call(UNBOUND, "notion-create-pages", tool_input))


class TestRequired(Base):
    """Required fields of the resolved pack: at least one linked entity; Tasks with exactly one project
    (company) or exactly one dossier (personal); a dossier of a Kind other than Standing or Mission with
    exactly one Parent dossier; Facts with one entity and a source; Access on company records."""

    def test_missing_field(self):
        self.assertDenied(create(COMPANY, "Memory", memory(Type=None)), "required")
        self.assertDenied(create(COMPANY, "Memory", memory(**{"date:Date:start": None})), "required")
        self.assertDenied(create(COMPANY, "Memory", memory(Status=None)), "required")
        self.assertDenied(create(COMPANY, "Memory", memory(Confidence=None)), "required")

    def test_at_least_one_linked_entity(self):
        self.assertDenied(create(COMPANY, "Memory", memory(Projects=None)), "required")
        self.assertDenied(create(PERSONAL, "Memory", memory(personal_record, Dossiers=None)), "required")
        self.assertAllowed(create(COMPANY, "Memory", memory(Projects=None, Organizations=[ORG])))

    def test_task_exactly_one_project(self):
        self.assertDenied(create(COMPANY, "Tasks", task(Projects=None, People=[PERSON])), "required")
        self.assertDenied(create(COMPANY, "Tasks", task(Projects=[PROJECT, PROJECT_2])), "required")

    def test_a_dossier_takes_no_list_of_tasks_meetings_or_sources(self):
        """The link is written on the task, the meeting or the source; a dossier's own properties are written as before."""
        for name in ("Tasks", "Meetings", "Sources"):
            with self.subTest(name):
                self.assertDenied(update(PERSONAL, {name: [TASK]}, database="Dossiers"), "undeclared-property")
        self.assertAllowed(update(PERSONAL, {"Summary": "what lives here"}, database="Dossiers"))

    def test_personal_task_exactly_one_dossier(self):
        self.assertDenied(create(PERSONAL, "Tasks", task(personal_record, Dossiers=[DOSSIER, DOSSIER_2])), "required")
        self.assertDenied(create(PERSONAL, "Tasks", task(personal_record, Dossiers=None, People=[PERSON])), "required")
        self.assertAllowed(create(PERSONAL, "Tasks", task(personal_record, Dossiers=[DOSSIER_2])))

    def test_sub_dossier_exactly_one_parent(self):
        self.assertDenied(create(PERSONAL, "Dossiers", dossier(**{"Parent dossier": None})), "required")
        self.assertDenied(create(PERSONAL, "Dossiers", dossier(**{"Parent dossier": [DOSSIER, DOSSIER_2]})), "required")
        top = dossier(Kind="Standing", Name="Taxes", **{"Parent dossier": None, "date:Last reviewed:start": "2026-12-01"})
        self.assertAllowed(create(PERSONAL, "Dossiers", top))
        self.assertDenied(create(PERSONAL, "Dossiers", dict(top, **{"Parent dossier": [DOSSIER]})), "pack-rule")

    def test_a_fact_has_one_entity_and_the_other_types_may_have_several(self):
        """A group rule with a condition: one database, a rule for one Type."""
        self.assertDenied(create(COMPANY, "Memory", fact(People=[PERSON])), "required")
        self.assertAllowed(create(COMPANY, "Memory", memory(People=[PERSON])))
        self.assertAllowed(create(COMPANY, "Memory", decision(People=[PERSON])))
        self.assertDenied(update(COMPANY, {"People": [PERSON]}, database="Memory", state=fact()), "required")

    def test_a_decision_names_its_owner_and_scope(self):
        self.assertDenied(create(COMPANY, "Memory", decision(Owner=None)), "required")
        self.assertDenied(create(COMPANY, "Memory", decision(Scope=None)), "required")
        self.assertDenied(create(COMPANY, "Memory", memory(Scope="This question")), "pack-rule")
        self.assertDenied(create(COMPANY, "Memory", fact(Owner=[OWNER])), "pack-rule")
        self.assertAllowed(create(PERSONAL, "Memory", decision(personal_record)))

    def test_access_on_company_records(self):
        self.assertDenied(create(COMPANY, "Memory", memory(Access=None)), "required")
        self.assertAllowed(create(PERSONAL, "Memory", memory(personal_record)))

    def test_conditional_requirements(self):
        self.assertDenied(create(COMPANY, "Projects", project(Kind="Workstream")), "required")
        self.assertAllowed(create(COMPANY, "Projects", project(Kind="Workstream", Parent=[PROJECT_2])))
        self.assertDenied(create(COMPANY, "Projects", project(Kind="Client project")), "required")
        self.assertDenied(create(COMPANY, "Deals", deal(Stage="Won")), "required")
        self.assertDenied(create(COMPANY, "Tasks", task(Status="Done")), "required")
        self.assertAllowed(create(COMPANY, "Tasks", task(Status="Done", **{"date:Done on:start": "2026-12-01"})))

    def test_owner_and_lead_are_optional(self):
        """A Deal's Owner and a Project's Lead may stay empty."""
        self.assertAllowed(create(COMPANY, "Deals", deal(Owner=None)))
        self.assertAllowed(create(COMPANY, "Projects", project(Lead=None)))

    def test_update_cannot_empty_a_required_field(self):
        self.assertDenied(update(COMPANY, {"Kind": None}, database="Meetings"), "required")
        self.assertDenied(update(COMPANY, {"Projects": []}, database="Tasks", state=task()), "required")
        self.assertAllowed(update(COMPANY, {"Kind": "Call"}, database="Meetings"))

    def test_template_rows_are_not_held_to_required(self):
        self.assertAllowed(create(COMPANY, "Tasks", {"Kind": "Deadline"}, as_template=True))


class TestClosedSelect(Base):
    """A value outside a closed select: deny."""

    def test_select_status_multi_select(self):
        # Packs 3.0.0 declare the values the archive's rows hold, Report and Draft included: others stay refused.
        self.assertDenied(create(COMPANY, "Memory", memory(Type="Note")), "closed-select")
        self.assertDenied(create(COMPANY, "Memory", memory(Status="Pending")), "closed-select")
        self.assertDenied(create(COMPANY, "Memory", memory(Confidence="0.8")), "closed-select")
        self.assertDenied(create(COMPANY, "Memory", decision(Scope="Everywhere")), "closed-select")
        self.assertDenied(create(COMPANY, "Tasks", task(Status="Doing")), "closed-select")
        self.assertDenied(create(COMPANY, "Organizations", {"Name": "Example Corp", "Relationship": ["Customer", "Friend"],
                                                             "Status": "Active", "Sensitive": "None"}), "closed-select")

    def test_json_list_strings_are_read(self):
        org = {"Name": "Example Corp", "Relationship": '["Customer", "Partner"]', "Status": "Active", "Sensitive": "None", "Written by": "Agent"}
        self.assertAllowed(create(COMPANY, "Organizations", org))

    def test_open_select(self):
        org = {"Name": "Example Corp", "Relationship": ["Supplier"], "Status": "Active", "Sector": "Any sector", "Sensitive": "None", "Written by": "Agent"}
        self.assertAllowed(create(COMPANY, "Organizations", org))

    def test_values_from_databases(self):
        row = {"Name": "repo", "Agent id": "abr-00001111", "Kind": "Repository agent", "Repository": "https://example.com/r",
               "Person": [OWNER], "Workspaces": ["any-connection"], "May write": [MEMORY_NAME, "Nonexistent"],
               "Highest level": "internal"}
        self.assertDenied(create(COMPANY, "Agents registry", row), "closed-select")
        self.assertAllowed(create(COMPANY, "Agents registry", dict(row, **{"May write": [MEMORY_NAME, "Deals"]})))

    def test_personal_values_differ(self):
        self.assertDenied(create(PERSONAL, "People", {"Name": "A. Example", "Relationship": "Client contact", "Status": "Active"}), "closed-select")
        self.assertAllowed(create(PERSONAL, "People", {"Name": "A. Example", "Relationship": "Mission contact", "Status": "Active", "Written by": "Agent"}))

    def test_update_of_an_unknown_row(self):
        self.assertDenied(update(COMPANY, {"Status": "Won"}), "closed-select")
        self.assertAllowed(update(COMPANY, {"Status": "Backlog"}))
        # Status Active could be a Timeline / Evidence row's or a fact's, kept as written: read it first.
        self.assertDenied(update(COMPANY, {"Status": "Active"}), "unseen-row")
        self.assertAllowed(update(COMPANY, {"Some drifted property": "anything"}))


class TestSecretShapes(Base):
    """Secret and identifier shapes (passwords, tokens, keys, account, card, tax-reference and
    social-security numbers, access codes): deny."""

    POSITIVES = {
        "password": "The router password: Hunter22!",
        "mot de passe": "Mot de passe : Tr0ub4dor&3",
        "API token": "Use ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8",
        "Notion token": "the token is ntn_" + "12345abcdeABCDE12345abcdeABCDE12345abcdeX",
        "JWT": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U",
        "private key": "-----BEGIN RSA PRIVATE KEY-----\nMIIEow",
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
        "Notion URL": "https://www.notion.so/Example-26ab1f9f4c5f80b18d3bd10a6b1d2f4e",
        "dashed uuid": "26ab1f9f-4c5f-80b1-8d3b-d10a6b1d2f4e",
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

    def test_each_shape_is_found(self):
        for label, text in self.POSITIVES.items():
            with self.subTest(label):
                self.assertTrue(checks.find_secret_shapes(text), label)
                self.assertDenied(create(COMPANY, "Memory", memory(), content=text), "secret-shape")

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
        "identifiants : SSO / Google-Workspace-2", "The door code changes on 01/01/2027", "the page 26ab1f9f4c5f80b18d3bd10a6b1d2f4e says which token to use",
    )

    def test_a_secret_is_found_however_it_is_usually_written(self):
        for text, value in self.WRITTEN.items():
            with self.subTest(text):
                self.assertTrue(checks.find_secret_shapes(text), text)
                for field, verdict in (("text", create(COMPANY, "Memory", memory(), content="To set it up:\n\n%s\n\nThen restart." % text)), ("Title", create(COMPANY, "Memory", memory(Title=text)))):
                    self.assertDenied(verdict, "secret-shape")
                    self.assertIn("is in the write: %s" % field, verdict.reason)
                    self.assertNotIn(value, verdict.reason)

    def test_what_speaks_of_a_secret_and_gives_none_passes(self):
        for text in self.SPOKEN_OF:
            with self.subTest(text):
                self.assertEqual(checks.find_secrets(text), [])
                self.assertEqual(checks.find_secrets("Set-up notes.\n- %s\n- Restart the shop." % text), [])

    # Passwords that begin, or are cut, like something that holds none: an address, a call, a version, a date, a length, a vault, a phrase. Invented.
    LOOK_ALIKES = ("P@ssw0rd.2024", "Tigre@bleu.1987", "p@ssw0rd." + "com", "xK9(mP2$vQ7", "Kettle(52sunflower$", "4.8Tigre!bleu", "13.02.1975#Kettle", "17-10-1978-Rose", "2024.12!Marlow", "17.10.1978-Pain", "Au759?",
                   "24h!Tigre99", "12minotaure#X", "Windows11!Marlow", "Base64!Tigre", "Office365!", "Office-1547", "Vault!Tigre99", "Coffre-1845", "Vault-2026", "1Password!Tigre9", "Vault/Tigre9!", "La-Rose-2024",
                   "Au-Bon-Pain-75", "Le_Tigre_9", "secret.Tigre9!", "//Tigre9!bleu", "$(Tigre9!bleu", "TIGRE_2024", "Tig|re9!bleu", "xK9<mP2$vQ7")

    def test_a_password_that_begins_like_something_else_is_a_password(self):
        """An exception holds for a value it covers whole: the start of a strong password was read as an address, a call or a version, and it was written."""
        for value in self.LOOK_ALIKES:
            for text in ("Password: %s", "Mot de passe : %s", "- **Mot de passe** : %s", "MYSQL_PASSWORD=%s"):
                with self.subTest(text % value):
                    self.assertIn("password", checks.find_secret_shapes(text % value))
        verdict = create(COMPANY, "Memory", memory(), content="Password: P@ssw0rd.2024\nMot de passe : 4.8Tigre!bleu")
        self.assertDenied(verdict, "secret-shape")
        self.assertNotIn("P@ssw0rd", verdict.reason)
        self.assertNotIn("Tigre", verdict.reason)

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
        for refused, passes in self.REFUSED_ALL_THE_SAME.items():
            with self.subTest(refused):
                self.assertTrue(checks.find_secrets(refused))
                self.assertEqual(checks.find_secrets(passes), [])
        for value in self.AROUND:
            with self.subTest(value):
                self.assertEqual(checks.find_secret_shapes("Password: " + value), ["password"])
                for text in ("Password: see %s", "Mot de passe : voir %s", "DB_PASSWORD=%s", "**Password**: %s"):
                    self.assertEqual(checks.find_secrets(text % value), [], text % value)
        reason = create(COMPANY, "Memory", memory(), content="Password: 1Password/Shop").reason
        for said in ("the password is in 1Password", "Password: see 1Password, entry Shop"):
            self.assertIn("« %s »" % said, reason)
            self.assertEqual(checks.find_secrets(said), [])

    def test_an_empty_password_does_not_hide_the_next_one(self):
        self.assertEqual(checks.find_secret_shapes("DB_PASSWORD=\nMAIL_PASSWORD=Tigre9!bleu"), ["password"])

    def test_a_pin_is_a_code_when_it_says_so(self):
        for text in ("PIN 4821", "PIN: 4821", "PIN=4821", "code pin : 4821", "Code PIN 4821", "pin code 4821", "PIN code: 4821",
                     "door code 4821", "digicode 48b21"):
            with self.subTest(text):
                self.assertEqual(checks.find_secret_shapes(text), ["access code"])

    # The value of each positive above, every part of which stays out of a refusal.
    VALUES = {
        "password": "Hunter22!", "mot de passe": "Tr0ub4dor&3", "key assignment": "9f8e7d6c5b4a39281706f5e4", "card": "4111 1111 1111 1111",
        "IBAN": "FR76 3000 6000 0112 3456 7890 189", "account number": "0012 3456 7890", "French social-security number": "1 85 05 78 006 084 91",
        "US social-security number": "123-45-6789", "tax-reference number": "1234567890123", "access code": "4821B",
    }

    def test_the_refusal_names_the_field_and_the_words_and_never_the_value(self):
        near = {"password": "« password: •••• »", "mot de passe": "« Mot de passe : •••• »", "API token": "« Use •••• »",
                "Notion token": "« is •••• »", "private key": "text: ", "key assignment": "« api_key = •••• »", "card": "« Card •••• »",
                "IBAN": "« to •••• »", "account number": "« numéro de compte : •••• »", "French social-security number": "« NIR •••• »",
                "US social-security number": "« SSN •••• »", "tax-reference number": "« numéro fiscal •••• »", "access code": "« Digicode : •••• »"}
        for label, text in self.POSITIVES.items():
            value = self.VALUES.get(label) or text.split("\n")[0].split(" ", 0 if label == "private key" else 1)[-1]
            parts = [w for w in re.split(r"[\s-]+", value) if len(w) > 3 and any(c.isdigit() for c in w)] or [value]
            for field, verdict in (("text", create(COMPANY, "Memory", memory(), content=text)),
                                   ("Title", create(COMPANY, "Memory", memory(Title=text)))):
                with self.subTest(label, field=field):
                    self.assertDenied(verdict, "secret-shape")
                    self.assertIn("is in the write: %s" % field, verdict.reason)
                    self.assertIn(near.get(label, "").replace("text: ", ""), verdict.reason)
                    for part in parts:
                        self.assertNotIn(part, verdict.reason)

    def test_another_refusal_of_the_same_call_does_not_print_it_either(self):
        """A row is named by its title in the other refusals."""
        row = {"Title": "Shop door code 4821", "Action": "Decision", "date:Date:start": "2026-12-02", "Evidence sources": [SOURCE],
               "Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None", "Author": [OWNER], "Written by": "Agent"}
        verdict = create(COMPANY, "Timeline / Evidence", row)
        self.assertDenied(verdict, "write-rule")
        self.assertIn("Title, near « door code •••• »", verdict.reason)
        self.assertNotIn("4821", verdict.reason)

    def test_a_secret_beside_another_is_not_the_word_quoted(self):
        verdict = create(COMPANY, "Memory", memory(), content="password: Correcthorse ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8")
        self.assertNotIn("Correcthorse", verdict.reason)
        verdict = create(COMPANY, "Memory", memory(), content="mdp: lettersonly ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8")
        self.assertNotIn("lettersonly", verdict.reason)
        verdict = create(COMPANY, "Memory", memory(), content="account number AB/1234 5678 9012")
        self.assertNotIn("AB", verdict.reason)

    def test_negatives_pass(self):
        for label, text in self.NEGATIVES.items():
            with self.subTest(label):
                self.assertEqual(checks.find_secret_shapes(text), [], label)

    def test_in_a_property_and_on_the_personal_side(self):
        self.assertDenied(create(COMPANY, "Memory", memory(Title="Wi-Fi password: Hunter22!")), "secret-shape")
        self.assertDenied(create(PERSONAL, "Memory", memory(personal_record), content="IBAN FR76 3000 6000 0112 3456 7890 189"), "secret-shape")
        self.assertDenied(update(PERSONAL, content="card 4111-1111-1111-1111"), "secret-shape")

    def test_relation_ids_are_not_secrets(self):
        self.assertAllowed(create(COMPANY, "Memory", memory(People=[PERSON, "https://www.notion.so/%s" % PERSON.replace("-", "")])))


class TestPhoneShape(Base):
    """A phone-shaped string in the body of a company record above the private level: deny; the contact
    fields of a People or Organizations row are not concerned."""

    BODY = "Call her back on +33 6 12 34 56 78 after the meeting."

    def test_record_above_private(self):
        self.assertDenied(create(COMPANY, "Memory", memory(Access=[COMPANY_GROUP]), content=self.BODY), "phone-shape")
        self.assertDenied(create(COMPANY, "Memory", memory(Access=[OWNER, COLLEAGUE]), content=self.BODY), "phone-shape")
        self.assertDenied(create(COMPANY, "Memory", memory(Access=[PROJECT_GROUP], Title="Call 06 12 34 56 78")), "phone-shape")

    def test_private_record_is_allowed(self):
        self.assertAllowed(create(COMPANY, "Memory", memory(Access=[OWNER]), content=self.BODY))

    def test_contact_field_is_allowed(self):
        """Company People carry a Phone property, a contact field."""
        self.assertAllowed(create(COMPANY, "People", person(Phone="+33 6 12 34 56 78")))

    def test_people_body_above_private(self):
        """No phone-shaped string on a row above the private level, contact fields excepted."""
        self.assertDenied(create(COMPANY, "People", person(), content=self.BODY), "phone-shape")

    def test_sources_never_hold_a_phone(self):
        source = company_record(Title="WhatsApp, 2026-11-30, +33 6 12 34 56 78", Channel="WhatsApp", **{"date:Date:start": "2026-11-30"})
        self.assertDenied(create(COMPANY, "Sources", source), "phone-shape")
        personal_source = personal_record(Title="Mail", Channel="Mail", **{"date:Date:start": "2026-11-30"})
        self.assertDenied(create(PERSONAL, "Sources", personal_source, content="from 33612345678@s.whatsapp.net"), "phone-shape")

    def test_a_source_says_where_its_original_is(self):
        """Its link, or a line of its text (a file's path, a message id); a conversation with Claude is its own original."""
        dated = {"date:Date:start": "2026-11-30"}
        for connection, record in ((COMPANY, company_record), (PERSONAL, personal_record)):
            mail = record(Title="Mail, 2026-11-30, quote", Channel="Mail", **dated)
            for props, content, wanted in ((mail, "The text.", False), (mail, "Original: ", False), (mail, "Original: none", False),
                                           (dict(mail, **{"Original link": "https://mail.example.com/m/1"}), "", True),
                                           (mail, "The text.\n\nOriginal: message id <abc@example.com>", True), (mail, "**Original:** Quotes/2026/shop.pdf", True),
                                           (dict(mail, Channel="Chat"), "", True)):
                with self.subTest((connection, props.get("Channel"), content)):
                    verdict = create(connection, "Sources", props, content=content)
                    self.assertAllowed(verdict) if wanted else self.assertDenied(verdict, "original-missing")

    def test_personal_records_have_no_level(self):
        self.assertAllowed(create(PERSONAL, "Memory", memory(personal_record), content=self.BODY))

    def test_update_needs_the_level(self):
        self.assertAllowed(update(COMPANY, content=self.BODY))
        self.assertDenied(update(COMPANY, content=self.BODY, database="Meetings", state=memory(Access=[COMPANY_GROUP])), "phone-shape")
        self.assertAllowed(update(COMPANY, content=self.BODY, database="Meetings", state=memory(Access=[OWNER])))

    def test_shapes(self):
        for text in ("+1 (555) 123-4567", "06.12.34.56.78", "0612345678", "555-123-4567", "0033 6 12 34 56 78"):
            with self.subTest(text):
                self.assertTrue(checks.find_phone_shapes(text))
        for text in ("2026-12-02", "01.12.2026 10:30", "12 500 EUR", PERSON, "version 1.2.3", "+15%"):
            with self.subTest(text):
                self.assertEqual(checks.find_phone_shapes(text), [])

    def test_french_code_without_plus_in_groups(self):
        """33 and nine digits in the usual groups is a phone; the contiguous
        form is not taken, since run, message and session ids look the same."""
        for text in ("call 33 6 11 22 33 44 tonight", "(33 6 11 22 33 44)", "33.6.11.22.33.44",
                     "33-6-11-22-33-44", "33 (0)6 11 22 33 44"):
            with self.subTest(text):
                self.assertEqual(len(checks.find_phone_shapes(text)), 1)
        for text in ("session 33611223344", "run 33611223344", "33611223344",
                     "message <CAH33611223344@mail.example.com>", "msg-33-6-11-22-33-44x",
                     "id 3f33a6b1-1122-3344-9a0b-33c6d1122334", "2033-06-11", "11.06.2033",
                     "33 611,22 EUR", "33 611 223 344 EUR", "33.61 €", "1 233 611 223 344",
                     "SIREN 833 611 223", "SIRET 833 611 223 00044", "RCS Paris 833 611 223"):
            with self.subTest(text):
                self.assertEqual(checks.find_phone_shapes(text), [])


class TestSensitiveCompanyGroup(Base):
    """A Sensitive record whose Access holds the company group: deny."""

    def test_create(self):
        self.assertDenied(create(COMPANY, "Memory", memory(Sensitive="Health", Access=[COMPANY_GROUP])), "sensitive-company-group")
        self.assertDenied(create(COMPANY, "Memory", memory(Sensitive="Health", Access=["space_permission_group-" + COMPANY_GROUP])), "sensitive-company-group")
        self.assertAllowed(create(COMPANY, "Memory", memory(Sensitive="Health", Access=[OWNER])))
        self.assertAllowed(create(COMPANY, "Memory", memory(Sensitive="None", Access=[COMPANY_GROUP])))

    def test_people_and_organizations_carry_the_mark(self):
        self.assertDenied(create(COMPANY, "People", person(Sensitive="Personal data")), "sensitive-company-group")

    def test_update_in_one_write_or_with_known_state(self):
        self.assertDenied(update(COMPANY, {"Sensitive": "Health", "Access": [COMPANY_GROUP]}), "sensitive-company-group")
        verdict = update(COMPANY, {"Access": [OWNER, COMPANY_GROUP]}, database="Memory", state=memory(Sensitive="Health"))
        self.assertDenied(verdict, "sensitive-company-group")

    def test_binding_without_a_company_group(self):
        all_bindings = bindings(company=company_binding(company_group_id=None))
        verdict = create(COMPANY, "Memory", memory(Sensitive="Health", Access=[OWNER, COLLEAGUE]), all_bindings=all_bindings)
        self.assertDenied(verdict, "sensitive-company-group")


class TestSensitiveWidening(Base):
    """An update that adds people or a group to the Access of a Sensitive record: ask, with a warning
    naming the row, its mark and who would gain access. Clearing or lowering the mark asks too: the
    row is judged as it was, not only as it will be."""

    def test_adding_a_person_asks(self):
        state = memory(Sensitive="Money and legal", Access=[OWNER])
        verdict = update(COMPANY, {"Access": [OWNER, COLLEAGUE]}, database="Memory", state=state)
        self.assertEqual(verdict.outcome, ASK, verdict.reason)
        self.assertEqual(verdict.checks, {"sensitive-widening"})
        self.assertIn("Kick-off held", verdict.reason)
        self.assertIn("Money and legal", verdict.reason)
        self.assertIn(COLLEAGUE, verdict.reason)

    def test_adding_a_group_asks(self):
        state = memory(Sensitive="Health", Access=[OWNER])
        verdict = update(COMPANY, {"Access": [OWNER, PROJECT_GROUP]}, database="Memory", state=state)
        self.assertEqual(verdict.outcome, ASK)
        self.assertIn("group", verdict.reason)

    def test_narrowing_and_unmarked_rows_are_allowed(self):
        state = memory(Sensitive="Health", Access=[OWNER, COLLEAGUE])
        self.assertAllowed(update(COMPANY, {"Access": [OWNER]}, database="Memory", state=state))
        self.assertAllowed(update(COMPANY, {"Access": [OWNER, COLLEAGUE]}, database="Memory", state=memory(Access=[OWNER])))

    def test_clearing_or_lowering_the_mark_asks(self):
        for was, now in (("Health", "None"), ("Money and legal", "Client confidence"), ("Client confidence", "None"), ("HR and pay", "Health")):
            with self.subTest(was=was, now=now):
                verdict = update(COMPANY, {"Sensitive": now}, database="Memory", state=memory(Sensitive=was, Access=[OWNER], Title="Pay talk"))
                self.assertEqual(verdict.outcome, ASK, verdict.reason)
                self.assertEqual(verdict.checks, {"sensitive-lowering"})
                for word in ("Pay talk", was, now):
                    self.assertIn(word, verdict.reason)

    def test_clearing_the_mark_and_widening_in_one_write_asks_for_both(self):
        for access in ([OWNER, COLLEAGUE], [COMPANY_GROUP]):
            with self.subTest(access):
                verdict = update(COMPANY, {"Sensitive": "None", "Access": access}, database="Memory", state=memory(Sensitive="Health", Access=[OWNER]))
                self.assertEqual(verdict.outcome, ASK, verdict.reason)
                self.assertEqual(verdict.checks, {"sensitive-lowering", "sensitive-widening"})

    def test_marking_a_row_or_keeping_its_level_asks_nothing(self):
        for was, now in (("None", "Health"), ("Client confidence", "Health"), ("Health", "Personal data"), ("Health", "Health")):
            with self.subTest(was=was, now=now):
                self.assertAllowed(update(COMPANY, {"Sensitive": now}, database="Memory", state=memory(Sensitive=was, Access=[OWNER])))

    def test_the_mark_of_a_row_never_read_is_not_changed(self):
        unmarked = {"pages": {ROW: {"database": "Tasks", "complete": False, "properties": {"Name": "Call back"}}}}
        for verdict in (update(COMPANY, {"Sensitive": "None"}),
                        call(COMPANY, "notion-update-page", _props(Sensitive="None"), unmarked)):
            self.assertDenied(verdict, "unseen-row")
            self.assertIn("Sensitive", verdict.reason)

    def test_never_asks_on_unknown_state(self):
        """With the row's state unknown the guard does not
        ask; it refuses, and the reason tells the agent to fetch the page first."""
        for write in ({"Access": [OWNER, COLLEAGUE]}, {"Access": [OWNER, COLLEAGUE], "Sensitive": "Health"}):
            with self.subTest(write):
                verdict = update(COMPANY, write)
                self.assertDenied(verdict, "unseen-row")
                self.assertNotIn(ASK, {f.outcome for f in verdict.findings})
                self.assertIn("notion-fetch", verdict.reason)

    def test_a_create_is_not_a_widening(self):
        self.assertAllowed(create(COMPANY, "Memory", memory(Sensitive="Health", Access=[OWNER, COLLEAGUE])))


class TestUnseenRow(Base):
    """An update of Access, Review or a decision's Status on a row whose present state the session has
    not read: deny, telling the agent to fetch the page, then retry."""

    def test_access_widened_on_a_sensitive_row_with_no_state_supplied_does_not_pass(self):
        widen = {"Access": [OWNER, COLLEAGUE]}
        sensitive_not_read = {"pages": {ROW: {"database": "Memory", "complete": False, "properties": {"Access": [OWNER]}}}}
        tool_input = {"page_id": ROW, "command": "update_properties", "properties": widen}
        for verdict in (update(COMPANY, widen),                       # nothing known of the row
                        update(COMPANY, widen, database="Memory"),  # its database only
                        checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS,
                                               sensitive_not_read)):  # a read that left out Sensitive
            with self.subTest(verdict.reason):
                self.assertNotEqual(verdict.outcome, ALLOW)
                self.assertDenied(verdict, "unseen-row")
                self.assertIn("Sensitive", verdict.reason)

    def test_state_known_from_a_partial_read(self):
        partial = {"pages": {ROW: {"database": "Memory", "complete": False,
                                   "properties": {"Access": [OWNER], "Sensitive": "Health", "Title": "Pay talk"}}}}
        tool_input = {"page_id": ROW, "command": "update_properties", "properties": as_sent({"Access": [OWNER, COLLEAGUE]})}
        verdict = checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, partial)
        self.assertEqual(verdict.outcome, ASK, verdict.reason)
        self.assertIn("Pay talk", verdict.reason)

    def test_a_timeline_row_keeps_its_status(self):
        """The old Memory database is Timeline / Evidence, appended and never edited; its Status is the earlier
        system's value, history and not current, so no session moves it, read or not."""
        self.assertDenied(update(COMPANY, {"Status": "Superseded"}, database="Memory"), "write-rule")
        self.assertDenied(update(PERSONAL, {"Status": "Archived"}, database="Memory", state=fact(personal_record)), "write-rule")

    def test_a_status_no_decision_takes_needs_no_read(self):
        self.assertAllowed(update(COMPANY, {"Status": "Done", "date:Done on:start": "2026-12-02"}))
        self.assertAllowed(update(COMPANY, {"Status": "Done", "date:Done on:start": "2026-12-02"}, database="Tasks", state=task()))
        self.assertAllowed(update(COMPANY, {"Kind": "Work"}))
        self.assertAllowed(update(COMPANY, content="A body edit needs no read."))

    def test_partial_state_is_not_read_as_complete(self):
        """A query that read some columns gives complete False: a missing field is unknown, not empty."""
        partial = {"pages": {ROW: {"database": "Decisions", "complete": False, "properties": {"Status": "Proposed"}}}}
        tool_input = {"page_id": ROW, "command": "update_properties", "properties": {"Status": "Rejected"}}
        self.assertAllowed(checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, partial))

    def test_a_row_read_and_outside_the_pack(self):
        """Three states: a row read in this session that is no pack row is not sent back to fetch."""
        context = {"pages": {ROW: {"pack_row": False, "outside": IN_NO_WIKI, "properties": {"Status": "In force"}}}}
        tool_input = {"page_id": ROW, "command": "update_properties", "properties": {"Status": "Superseded", "Access": [COLLEAGUE]}}
        self.assertAllowed(checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, context))
        secret = {"page_id": ROW, "command": "replace_content", "new_str": "password: Hunter22!"}
        self.assertDenied(checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, secret, bindings(), PACKS, context), "secret-shape")

    def test_import_passes_the_state_from_its_ledger(self):
        all_bindings = bindings()
        verdict = checks.check_page_write(COMPANY, "Memory", as_sent({"Access": [OWNER, COLLEAGUE]}), "", all_bindings, PACKS,
                                          op="update", page_id=ROW, context={"run": "import"})
        self.assertDenied(verdict, "unseen-row")
        ledger = {"run": "import", "pages": {ROW: {"properties": memory(Sensitive="Health", Access=[OWNER])}}}
        verdict = checks.check_page_write(COMPANY, "Memory", as_sent({"Access": [OWNER, COLLEAGUE]}), "", all_bindings, PACKS,
                                          op="update", page_id=ROW, context=ledger)
        self.assertEqual(verdict.outcome, ASK, verdict.reason)

    def test_group_references_read_back(self):
        binding = company_binding()
        self.assertEqual(checks.level_of(["space_permission_group://" + new_id("dede")], binding), "shared")
        self.assertEqual(checks.level_of(["user://" + OWNER], binding), "private")
        self.assertEqual(checks.level_of(["space_permission_group://" + COMPANY_GROUP], binding), "internal")


class TestHeadDate(Base):
    """"Last reviewed" binds every write of a top-level dossier and of a project, the import's included."""

    def top(self, **over):
        row = dossier(Kind="Standing", Name="Taxes", **{"Parent dossier": None})
        row.update(over)
        return {k: v for k, v in row.items() if v is not None}

    def test_a_create_without_it_is_refused(self):
        self.assertDenied(create(PERSONAL, "Dossiers", self.top()), "required")
        self.assertDenied(create(COMPANY, "Projects", project(**{"date:Last reviewed:start": None})), "required")
        self.assertDenied(checks.check_page_write(PERSONAL, "Dossiers", self.top(), "", bindings(), PACKS, context={"run": "import"}), "required")


class TestUndeclaredProperty(Base):
    """A property the row's database does not declare is refused, named."""

    def test_create(self):
        verdict = create(COMPANY, "Memory", memory(**{"Evidence: reports": [new_id("abab")]}))
        self.assertDenied(verdict, "undeclared-property")
        self.assertIn("Evidence: reports", verdict.reason)
        self.assertDenied(create(PERSONAL, "Memory", memory(personal_record, Access=[OWNER])), "undeclared-property")

    def test_import_and_known_update(self):
        verdict = checks.check_page_write(PERSONAL, "Memory", memory(personal_record, Access=[OWNER]), "", bindings(), PACKS)
        self.assertDenied(verdict, "undeclared-property")
        self.assertDenied(update(COMPANY, {"Acess": [OWNER]}, database="Memory", state=memory()), "undeclared-property")

    def test_unknown_database_is_judged_by_its_candidates(self):
        self.assertNotIn("undeclared-property", update(COMPANY, {"Some drifted property": "anything"}).checks)


class TestHrAndPayOnKnownRows(Base):
    """Any write, body included, to a row whose known state carries "HR and pay"
    is refused unless the session's bound user is the workspace owner; from such a session, an update of
    a row whose Sensitive is not known is refused until the page is read, so not reading cannot skip it."""

    def employee(self):
        return bindings(company=company_binding(bound_user_id=EMPLOYEE))

    def test_body_and_other_properties_of_a_marked_row(self):
        state = memory(Sensitive="HR and pay", Access=[OWNER])
        for write in ({"content": "A new paragraph."}, {"properties": {"Kind": "Call"}}):
            with self.subTest(write):
                verdict = update(COMPANY, database="Meetings", state=state, all_bindings=self.employee(), **write)
                self.assertDenied(verdict, "hr-and-pay")
                self.assertAllowed(update(COMPANY, database="Meetings", state=state, **write))

    def test_unread_rows_from_a_session_not_bound_to_the_owner(self):
        self.assertDenied(update(COMPANY, content="A new paragraph.", all_bindings=self.employee()), "unseen-row")
        self.assertDenied(update(COMPANY, {"Confidence": "Probable"}, all_bindings=self.employee()), "unseen-row")
        self.assertAllowed(update(COMPANY, content="A new paragraph."))
        self.assertAllowed(update(COMPANY, content="A new paragraph.", database="Meetings", state=memory(),
                                  all_bindings=self.employee()))
        self.assertAllowed(update(PERSONAL, content="A new paragraph.", all_bindings=bindings(personal=personal_binding(bound_user_id=EMPLOYEE))))


class TestPagesOfThePack(Base):
    """check_page_write writes a page the pack declares (the wiki)."""
    MENTION = '- <mention-page url="https://app.notion.com/p/abc"/>'

    def write(self, content, binding=None, values=None, **kw):
        return checks.check_page_write(COMPANY, "wiki", dict({"title": "Voice"}, **(values or {})), content, bindings(company=binding or company_binding()), PACKS, **kw)

    def test_wiki_page(self):
        page, by = "Our voice is plain.\n## Sources\n%s" % self.MENTION, {"Written by": "Agent", "Status": "To validate", "Author": WRITER}
        self.assertAllowed(self.write(page, values=by))
        self.assertDenied(self.write(page + "\nWritten by: Agent", values=by), "written-by")
        self.assertDenied(self.write("Our voice is plain.", values=by), "wiki-sources")
        self.assertDenied(self.write("password: Hunter22!\n## Sources\n%s" % self.MENTION, values=by), "secret-shape")
        wiki_off = company_binding(modules=["crm", "content", "agent-memory", "routines"])
        self.assertDenied(self.write(page, wiki_off, by), "module-off")
        self.assertDenied(self.write("Our voice, revised.", op="update", page_id=ROW), "unknown-author")  # a script knows no more than a session
        self.assertDenied(checks.check_page_write(COMPANY, "no-such-page", {"title": "x"}, "", bindings(), PACKS), "wrong-connection")

    def test_wiki_page_in_a_workspace_not_rebuilt_yet(self):
        """Its wikis have no property Written by: the text says it, and a script's rewrite goes through as before."""
        older = company_binding(pack_version=BEFORE_THE_MARK["company"])
        self.assertAllowed(self.write("Our voice is plain.\n## Sources\n%s\nWritten by: Agent" % self.MENTION, older))
        self.assertDenied(self.write("Our voice is plain.", older), "wiki-sources")
        self.assertAllowed(self.write("Our voice, revised.", older, op="update", page_id=ROW))
        wiki_off = company_binding(modules=["crm", "content", "agent-memory", "routines"], pack_version=BEFORE_THE_MARK["company"])
        self.assertDenied(self.write("Our voice, revised.", wiki_off, op="update", page_id=ROW), "module-off")


class TestParentNamesNothing(Base):
    """A parent that names none of the parent forms Notion reads is no parent."""

    def test_unreadable_parents(self):
        page = {"properties": memory(), "content": ""}
        source = ds(COMPANY, "Memory")
        for parent in ({"data_source_url": "collection://" + source}, {"type": "data_source_id"}, source, ["x"]):
            with self.subTest(parent):
                verdict = call(COMPANY, "notion-create-pages", {"parent": parent, "pages": [page]})
                self.assertDenied(verdict, "no-parent")
                self.assertIn("data_source_id", verdict.reason)
        self.assertAllowed(call(COMPANY, "notion-create-pages", {"parent": {"type": "data_source_id", "data_source_id": source}, "pages": [page]}, context=IMPORT))
        self.assertAllowed(call(COMPANY, "notion-create-pages", {"parent": {"type": "page_id", "page_id": PROJECT}, "pages": [{"properties": {"title": "x"}}]}))


class TestHrAndPay(Base):
    """Sensitive "HR and pay" written from a session whose bound Notion user is not the workspace owner: deny."""

    def employee_bindings(self):
        return bindings(company=company_binding(bound_user_id=EMPLOYEE))

    def test_employee_session(self):
        row = memory(Sensitive="HR and pay", Access=[OWNER])
        self.assertDenied(create(COMPANY, "Memory", row, all_bindings=self.employee_bindings()), "hr-and-pay")
        self.assertDenied(update(COMPANY, {"Sensitive": "HR and pay"}, all_bindings=self.employee_bindings()), "hr-and-pay")

    def test_owner_session(self):
        self.assertAllowed(create(COMPANY, "Memory", memory(Sensitive="HR and pay", Access=[OWNER])))

    def test_other_marks_from_an_employee(self):
        row = memory(Sensitive="Health", Access=[EMPLOYEE])
        self.assertAllowed(create(COMPANY, "Memory", row, all_bindings=self.employee_bindings()))

    def test_incomplete_binding(self):
        all_bindings = bindings(company=company_binding(owner_user_id=None))
        self.assertDenied(create(COMPANY, "Memory", memory(Sensitive="HR and pay", Access=[OWNER]), all_bindings=all_bindings), "hr-and-pay")


class TestAgentScope(Base):
    """A write by an agent whose registry row is not Enabled, or to a database outside its May write: deny."""

    def test_disabled_agent(self):
        self.assertDenied(create(COMPANY, "Memory", memory(), context={"agent_id": AGENT_DISABLED}), "agent-scope")
        page = {"parent": {"page_id": COMPANY_SETTINGS}, "pages": [{"properties": {"title": "Notes"}}]}
        self.assertDenied(call(COMPANY, "notion-create-pages", page, context={"agent_id": AGENT_DISABLED}), "agent-scope")
        self.assertDenied(update(COMPANY, {"Confidence": "Probable"}, database="Memory", context={"agent_id": AGENT_DISABLED}), "agent-scope")

    def test_outside_may_write(self):
        self.assertDenied(create(COMPANY, "Projects", project(), context={"agent_id": AGENT_OK}), "agent-scope")
        self.assertAllowed(create(COMPANY, "Memory", memory(), context={"agent_id": AGENT_OK}))

    def test_unregistered_agent(self):
        """An agent with no registry row is not refused; it
        writes at the private level only, Access holding the session's own Notion user alone, in any
        database of the pack."""
        context = {"agent_id": AGENT_UNKNOWN}
        self.assertAllowed(create(COMPANY, "Memory", memory(Access=[OWNER]), context=context))
        self.assertAllowed(create(COMPANY, "Projects", project(Access=[OWNER]), context=context))
        for access in ([COMPANY_GROUP], [PROJECT_GROUP], [OWNER, COLLEAGUE], [COLLEAGUE], ["space_permission_group-" + new_id("dede")]):
            with self.subTest(access):
                verdict = create(COMPANY, "Memory", memory(Access=access), context=context)
                self.assertDenied(verdict, "agent-scope")
                self.assertIn("/abrain:setup", verdict.reason)
                self.assertIn("with Agent left empty", verdict.reason)
        unregistered = memory(Access=[OWNER], Agent=None)
        self.assertAllowed(create(COMPANY, "Memory", unregistered, context=context))
        self.assertDenied(create(COMPANY, "Memory", fact(Access=[COMPANY_GROUP]), context=context), "agent-scope")
        registration = {"Name": "repo", "Agent id": AGENT_UNKNOWN, "Kind": "Repository agent", "Repository": "https://example.com/r",
                        "Person": [OWNER], "Workspaces": ["x"], "May write": [MEMORY_NAME], "Highest level": "internal"}
        self.assertAllowed(create(COMPANY, "Agents registry", registration, context=context))
        self.assertAllowed(create(COMPANY, "Memory", memory(Access=[COMPANY_GROUP]), context={"agent_id": AGENT_UNKNOWN, "markers": ["schema"]}))

    def test_unregistered_agent_updates_and_sides(self):
        context = {"agent_id": AGENT_UNKNOWN}
        state = memory(Access=[OWNER])
        self.assertDenied(update(COMPANY, {"Access": [COMPANY_GROUP]}, database="Memory", state=state, context=context), "agent-scope")
        self.assertAllowed(update(COMPANY, {"Compiled?": True}, database="Memory", state=state, context=context))
        self.assertDenied(update(COMPANY, {"Compiled?": True}, database="Memory", state=memory(Access=[COMPANY_GROUP]), context=context), "agent-scope")
        self.assertAllowed(create(PERSONAL, "Dossiers", dossier(), context=context))
        employee = bindings(company=company_binding(bound_user_id=EMPLOYEE))
        self.assertAllowed(create(COMPANY, "Memory", memory(Access=[EMPLOYEE]), context=context, all_bindings=employee))
        self.assertDenied(create(COMPANY, "Memory", memory(Access=[OWNER]), context=context, all_bindings=employee), "agent-scope")
        verdict = create(COMPANY, "Memory", memory(Access=[OWNER]), context=context, all_bindings=bindings(company=company_binding(bound_user_id=None)))
        self.assertDenied(verdict, "agent-scope")
        self.assertIn("/abrain:connect", verdict.reason)

    def test_highest_level(self):
        context = {"agent_id": AGENT_PRIVATE_ONLY}
        verdict = create(COMPANY, "Memory", memory(Access=[COMPANY_GROUP]), context=context)
        self.assertDenied(verdict, "agent-scope")
        # The access default is the company group (reference/access.md); an agent whose registry row stops lower, or that has no row,
        # is refused it with these words, and the reference says to write at the agent's level instead.
        self.assertIn("writes at most at the private level; this row would be internal", verdict.reason)
        self.assertAllowed(create(COMPANY, "Memory", memory(Access=[OWNER]), context=context))
        self.assertDenied(create(COMPANY, "Memory", fact(Access=[COMPANY_GROUP]), context=context), "agent-scope")

    def test_no_agent_and_personal_side(self):
        self.assertAllowed(create(COMPANY, "Projects", project()))
        self.assertAllowed(create(PERSONAL, "Memory", memory(personal_record), context={"agent_id": AGENT_OK}))
        self.assertDenied(create(PERSONAL, "Dossiers", dossier(), context={"agent_id": AGENT_OK}), "agent-scope")


class TestModuleOff(Base):
    """A write to a database of a module that is off: deny."""

    def no_crm(self):
        return bindings(company=company_binding(modules=["content", "wiki", "agent-memory"]))

    def test_database_of_an_off_module(self):
        self.assertDenied(create(COMPANY, "Deals", deal(), all_bindings=self.no_crm()), "module-off")
        self.assertAllowed(create(COMPANY, "Deals", deal()))

    def test_property_and_value_of_an_off_module(self):
        self.assertDenied(create(COMPANY, "Memory", memory(Deals=[new_id("abab")]), all_bindings=self.no_crm()), "module-off")
        # Packs 2.4.0 retired the routines module: its Routine kind is no value of the registry, module on or not.
        registry = {"Name": "nightly", "Agent id": "abr-00002222", "Kind": "Routine", "Person": [OWNER], "Workspaces": ["x"],
                    "May write": [MEMORY_NAME], "Highest level": "private"}
        self.assertDenied(create(COMPANY, "Agents registry", registry, all_bindings=self.no_crm()), "closed-select")
        self.assertDenied(create(COMPANY, "Agents registry", registry), "closed-select")
        agent = dict(registry, Kind="Repository agent", Repository="https://github.com/example-org/repo")
        self.assertAllowed(create(COMPANY, "Agents registry", agent))
        content_off = bindings(personal=personal_binding(modules=["wiki"]))
        self.assertDenied(create(PERSONAL, "Tasks", task(personal_record, Content=[new_id("acac")]), all_bindings=content_off), "module-off")

    def test_update_and_move(self):
        self.assertDenied(update(COMPANY, {"Stage": "Won"}, all_bindings=self.no_crm()), "module-off")
        self.assertDenied(update(COMPANY, {"Lost reason": "x"}, database="Deals", all_bindings=self.no_crm()), "module-off")
        all_bindings = self.no_crm()
        move = {"page_or_database_ids": [ROW], "new_parent": {"data_source_id": all_bindings[COMPANY]["databases"]["Deals"]["data_source_id"]}}
        self.assertDenied(call(COMPANY, "notion-move-pages", move, all_bindings=all_bindings), "module-off")

    def test_wiki_page_of_an_off_module(self):
        all_bindings = bindings(company=company_binding(modules=["crm", "content"]))
        tool_input = {"parent": {"data_source_id": COMPANY_WIKI_DS}, "pages": [{"properties": {"title": "Voice"}}]}
        self.assertDenied(call(COMPANY, "notion-create-pages", tool_input, all_bindings=all_bindings), "module-off")

    def test_personal_pack_offers_no_crm(self):
        with self.assertRaises(checks.PackError):
            checks.resolve_pack(PACKS["personal"], ["crm"])


class TestSchemaTool(Base):
    """Schema tools on the pack's databases outside build-workspace, add-entity-type and module (a marker
    those commands write): deny; view tools allowed; deletes have no abrain rule."""

    def test_update_data_source(self):
        ds = bindings()[COMPANY]["databases"]["Memory"]["data_source_id"]
        self.assertDenied(call(COMPANY, "notion-update-data-source", {"data_source_id": ds, "statements": 'DROP COLUMN "Kind"'}), "schema-tool")
        self.assertAllowed(call(COMPANY, "notion-update-data-source", {"data_source_id": ds, "statements": "x"}, context={"markers": ["schema"]}))
        self.assertAllowed(call(COMPANY, "notion-update-data-source", {"data_source_id": new_id("5555"), "statements": "x"}))

    def test_create_database(self):
        self.assertDenied(call(PERSONAL, "notion-create-database", {"title": MEMORY_NAME, "schema": 'CREATE TABLE ("Name" TITLE)'}), "schema-tool")
        self.assertAllowed(call(PERSONAL, "notion-create-database", {"title": MEMORY_NAME}, context={"markers": ["schema"]}))
        self.assertAllowed(call(PERSONAL, "notion-create-database", {"title": "Reading list"}))
        for old in ("Memory", "Memories"):  # a name the pack gave the archive before is still one of its own
            with self.subTest(old):
                self.assertDenied(call(COMPANY, "notion-create-database", {"title": old, "schema": 'CREATE TABLE ("Name" TITLE)'}), "schema-tool")

    def test_views_and_deletes(self):
        ds = bindings()[COMPANY]["databases"]["Memory"]["data_source_id"]
        self.assertAllowed(call(COMPANY, "notion-create-view", {"data_source_id": ds, "name": "Mine", "type": "table"}))
        # A page the session read and that is neither an entity's page nor a history page may go to the Trash.
        self.assertAllowed(call(COMPANY, "notion-delete-pages", {"page_ids": [ROW]}, context={"targets": {ROW: {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True}}}))


class TestPackRules(Base):
    """The rules a database declares in its pack, beyond required fields."""

    def test_rules(self):
        self.assertDenied(create(COMPANY, "Deals", deal(Probability=120)), "pack-rule")
        self.assertAllowed(create(COMPANY, "Deals", deal(Probability=40)))
        self.assertDenied(create(COMPANY, "Deals", deal(Stage="Qualified", **{"Lost reason": "budget"})), "pack-rule")
        self.assertDenied(create(COMPANY, "Memory", decision(Title="First line\nsecond line")), "pack-rule")
        self.assertDenied(create(COMPANY, "Tasks", task(**{"Delegated to": [REGISTRY_ROW]})), "pack-rule")
        self.assertAllowed(create(COMPANY, "Tasks", task(Status="In progress", **{"Delegated to": [REGISTRY_ROW]})))
        self.assertAllowed(create(COMPANY, "Memory", memory(Agent=None)))
        # Packs 3.0.0 declare the archive's carried Written by (the governance cockpit reads it); an undeclared name is still refused.
        self.assertDenied(create(COMPANY, "Memory", memory(**{"Assignee": [OWNER]})), "undeclared-property")


class TestWhoWroteIt(Base):
    """A page a session creates says an AI wrote it: « Written by » Agent on a row, a line in the text of a wiki page. GBrain keeps
    what an agent writes agent_written, also when it reports the person's words
    (https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/memory-trust.md)."""
    ENTITY = [("Projects", project), ("People", person), ("Deals", deal)]
    WIKI = {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "properties": {}}
    LINE = "Written by: Agent"

    def test_a_session_writes_agent_registered_or_not(self):
        for context in ({}, {"agent_id": AGENT_OK}):
            for value in ("Person", "Import", None):
                with self.subTest(value=value, context=context):
                    self.assertDenied(create(COMPANY, "Tasks", task(**{"Written by": value}), context=context), "written-by")
        self.assertAllowed(create(COMPANY, "Tasks", task(Agent=None)))  # no registry row to name: Agent stays empty
        self.assertAllowed(create(COMPANY, "Tasks", task(**{"Written by": "Import"}), context={"run": "import"}))
        self.assertIn("also when it reports a person's words", create(COMPANY, "Tasks", task(**{"Written by": "Person"})).reason)

    def test_the_timeline_is_marked_too(self):
        self.assertAllowed(_create_row(COMPANY, "Timeline / Evidence", _timeline_row()))
        self.assertDenied(_create_row(COMPANY, "Timeline / Evidence", _timeline_row(**{"Written by": None})), "written-by")

    def test_a_registered_agent_is_named(self):
        agents = {AGENT_OK: {"enabled": True, "may_write": ["Tasks"], "highest_level": "internal", "page_id": REGISTRY_ROW}}
        known = bindings(company=company_binding(agents=agents))
        self.assertAllowed(create(COMPANY, "Tasks", task(), context={"agent_id": AGENT_OK}, all_bindings=known))
        verdict = create(COMPANY, "Tasks", task(Agent=None), context={"agent_id": AGENT_OK}, all_bindings=known)
        self.assertDenied(verdict, "written-by")
        self.assertIn(REGISTRY_ROW, verdict.reason)

    def test_an_entity_page_is_marked_even_from_a_template(self):
        for database, row in self.ENTITY:
            with self.subTest(database):
                self.assertAllowed(create(COMPANY, database, row()))
                self.assertDenied(create(COMPANY, database, row(**{"Written by": None})), "written-by")
                self.assertEqual(create(COMPANY, database, row(**{"Written by": "Person"})).checks, {"written-by"})  # a value of the pack, a person's to set
        self.assertAllowed(create(PERSONAL, "Dossiers", dossier()))
        self.assertDenied(create(PERSONAL, "Dossiers", dossier(**{"Written by": None})), "written-by")
        ds = bindings()[COMPANY]["databases"]["Projects"]["data_source_id"]
        page = {"properties": project(**{"Written by": None}), "template_id": ROW}
        made = lambda page: call(COMPANY, "notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [page]})  # noqa: E731
        self.assertDenied(made(page), "written-by")
        self.assertAllowed(made({"properties": project(**{"Written by": None}), "as_template": True}))  # a template is no page of the brain

    def test_a_workspace_not_rebuilt_yet_has_no_mark_on_its_entity_pages(self):
        for version, check in (("3.0.7", None), ("3.0.8", "written-by")):
            built = bindings(company=company_binding(pack_version=version))
            verdict = create(COMPANY, "Projects", project(**{"Written by": None}), all_bindings=built)
            self.assertDenied(verdict, check) if check else self.assertAllowed(verdict)
            self.assertDenied(create(COMPANY, "Tasks", task(**{"Written by": None}), all_bindings=built), "written-by")  # there since 3.0.0
        unmarked = dossier(**{"Written by": None})  # the personal pack's own version
        self.assertAllowed(create(PERSONAL, "Dossiers", unmarked, all_bindings=bindings(personal=personal_binding(pack_version="3.0.8"))))
        self.assertDenied(create(PERSONAL, "Dossiers", unmarked, all_bindings=bindings(personal=personal_binding(pack_version="3.0.9"))), "written-by")

    def test_the_mark_does_not_change_after_the_create(self):
        made = {"pages": {ROW: {"database": "Projects", "properties": project(**{"Written by": None}), "complete": True, "created": True}}}
        mark = {"page_id": ROW, "command": "update_properties", "properties": {"Written by": "Agent"}}
        self.assertAllowed(call(COMPANY, "notion-update-page", mark, made))                                       # its own page, left unmarked
        self.assertAllowed(update(COMPANY, {"Written by": "Agent"}, database="Projects", state=project()))        # the same value again
        for before in (None, "Import", "Person"):  # nobody said, or a person marked it theirs: no session changes it
            for after in ("Agent", "Person", None):
                with self.subTest(before=before, after=after):
                    verdict = update(COMPANY, {"Written by": after}, database="Projects", state=project(**{"Written by": before}))
                    self.assertDenied(verdict, "written-by")
                    self.assertIn("Person is a person's own mark", verdict.reason)
        self.assertDenied(update(COMPANY, {"Written by": None}, database="Projects", state=project()), "written-by")
        self.assertDenied(update(COMPANY, {"Written by": "Person"}, database="Tasks", state=task()), "written-by")
        self.assertDenied(update(COMPANY, {"Name": "Harbor Studio", "Written by": "Agent"}), "written-by")        # a row it never read
        for mark in (None, "Person"):
            self.assertAllowed(update(COMPANY, {"Status": "On hold"}, database="Projects", state=project(**{"Written by": mark})))

    def under(self, content):
        return call(COMPANY, "notion-create-pages", {"parent": {"data_source_id": COMPANY_WIKI_DS}, "pages": [{"properties": {"title": "Invoicing"}, "content": content}]},
                    all_bindings=bindings(company=company_binding(pack_version=BEFORE_THE_MARK["company"])))

    def test_a_wiki_page_says_it_in_its_text(self):
        """In a workspace not rebuilt yet; ``test_wiki_mark`` holds the property that took its place."""
        text = "Invoices go out on the first working day.\n## Sources\n- https://example.org/contract.pdf"
        self.assertDenied(self.under(text), "written-by")
        for line in ("Written by: Person", self.LINE + "\nWritten by: Person"):
            self.assertDenied(self.under(text + "\n" + line), "written-by")
        for line in (self.LINE, "- " + self.LINE, "**Written by:** Agent", "**Written by**: Agent", "*Written by: Agent*"):
            with self.subTest(line):
                self.assertAllowed(self.under(text + "\n" + line))
        self.assertAllowed(self.under("The pages beneath.\n## Sources\nNone: this page lists the pages beneath it.\n" + self.LINE))

    def edit(self, **tool_input):
        return call(COMPANY, "notion-update-page", dict(tool_input, page_id=ROW), {"pages": {ROW: self.WIKI}}, all_bindings=older_bindings())

    def test_an_edit_neither_drops_nor_adds_the_line(self):
        text = "Invoices go out on the first working day.\n## Sources\n- https://example.org/contract.pdf"
        self.assertDenied(self.edit(command="replace_content", new_str=text), "written-by")  # the whole text is the session's now
        self.assertAllowed(self.edit(command="replace_content", new_str=text + "\n" + self.LINE))
        swap = lambda old, new: self.edit(command="update_content", content_updates=[{"old_str": old, "new_str": new}])  # noqa: E731
        self.assertDenied(swap("- the contract\n" + self.LINE, "- the contract"), "written-by")
        self.assertAllowed(swap("- the contract\n" + self.LINE, "- the contract\n- the call\n" + self.LINE))
        self.assertDenied(swap("- the contract", "- the contract\n" + self.LINE), "written-by")  # a page without it may be a person's
        self.assertDenied(self.edit(command="insert_content", content=self.LINE), "written-by")
        for before, after in ((self.LINE, "Written by: Person"), ("Written by: Person", self.LINE), ("Written by: Person", ""), ("- the call", "Written by: Person")):
            with self.subTest(before=before, after=after):  # the line a person wrote on their page is theirs
                self.assertDenied(swap(before, after), "written-by")
        self.assertAllowed(swap("- the contract\nWritten by: Person", "- the contract\n- the call\nWritten by: Person"))
        self.assertDenied(self.edit(command="insert_content", content="Written by: Person"), "written-by")


class TestInputShapes(Base):
    """The MCP's own input forms: prefixed and split property keys, several pages, typed databases."""

    def test_user_defined_and_date_keys(self):
        self.assertEqual(checks._normalize_properties({"userDefined:URL": "https://example.com", "userDefined:ID": 3,
                                                        "date:Due:start": "2026-12-01", "date:Due:is_datetime": 0}),
                         {"URL": "https://example.com", "ID": 3, "Due": "2026-12-01"})
        # Packs 3.0.0: Tools is emptied into Concepts, which carries its URL; 3.0.6: as « Imported URL » once the contract is applied.
        tool = {"Term": "Repo host", "Kind": "Tool", "Status": "In use", "Imported URL": "https://example.com", "Access": [COMPANY_GROUP], "Written by": "Agent"}
        self.assertAllowed(create(COMPANY, "Concepts", tool))
        self.assertDenied(create(COMPANY, "Concepts", dict(tool, Kind="Spreadsheet")), "closed-select")

    def test_every_page_of_a_create_is_judged(self):
        tool_input = {"parent": {"data_source_id": bindings()[COMPANY]["databases"]["Memory"]["data_source_id"]},
                      "pages": [{"properties": memory()}, {"properties": memory(Type="Diary")}]}
        self.assertDenied(call(COMPANY, "notion-create-pages", tool_input), "closed-select")

    def test_typed_database_without_a_title(self):
        self.assertDenied(call(COMPANY, "notion-create-database", {"database_type": "tasks"}), "schema-tool")
        self.assertAllowed(call(PERSONAL, "notion-create-database", {"database_type": "projects"}))

    def test_unreadable_binding_fails_closed(self):
        for change in ({"pack": "unknown-pack"}, {"modules": ["crm", "no-such-module"]}):
            with self.subTest(change):
                verdict = create(COMPANY, "Memory", memory(), all_bindings=bindings(company=company_binding(**change)))
                self.assertDenied(verdict, "binding")
                self.assertIn("/abrain:connect", verdict.reason)
        verdict = create(PERSONAL, "Memory", memory(personal_record), all_bindings=bindings(personal=personal_binding(modules=["crm"])))
        self.assertDenied(verdict, "binding")


class TestHelpers(Base):
    def test_parse_tool_name(self):
        self.assertEqual(checks.parse_tool_name("mcp__notion-x__notion-create-pages"), ("notion-x", "notion-create-pages"))
        self.assertEqual(checks.parse_tool_name("mcp__claude_ai_Notion__notion-fetch"), ("claude_ai_Notion", "notion-fetch"))
        self.assertEqual(checks.parse_tool_name("Bash"), (None, "Bash"))

    def test_normalize_id(self):
        raw = "26ab1f9f4c5f80b18d3bd10a6b1d2f4e"
        for form in (raw, "26ab1f9f-4c5f-80b1-8d3b-d10a6b1d2f4e", "collection://26ab1f9f-4c5f-80b1-8d3b-d10a6b1d2f4e",
                     "https://www.notion.so/Title-26ab1f9f4c5f80b18d3bd10a6b1d2f4e?v=1", "space_permission_group-" + raw, raw.upper()):
            self.assertEqual(checks.normalize_id(form), raw)
        self.assertIsNone(checks.normalize_id("no id here"))

    def test_level_of(self):
        binding = company_binding()
        self.assertEqual(checks.level_of([OWNER], binding), "private")
        self.assertEqual(checks.level_of([OWNER, COLLEAGUE], binding), "shared")
        self.assertEqual(checks.level_of([PROJECT_GROUP], binding), "shared")
        self.assertEqual(checks.level_of(["space_permission_group-" + new_id("dede")], binding), "shared")
        self.assertEqual(checks.level_of([COMPANY_GROUP, OWNER], binding), "internal")
        self.assertIsNone(checks.level_of([], binding))

    def test_import_entry_point(self):
        all_bindings = bindings()
        verdict = checks.check_page_write(COMPANY, "Memory", as_sent(memory()), "body", all_bindings, PACKS, context=IMPORT)
        self.assertAllowed(verdict)
        verdict = checks.check_page_write(COMPANY, "Memory", memory(Type="Diary"), "", all_bindings, PACKS)
        self.assertDenied(verdict, "closed-select")

    def test_verdict_precedence(self):
        state = memory(Sensitive="Health", Access=[OWNER])
        verdict = update(COMPANY, {"Access": [OWNER, COLLEAGUE], "Kind": "Diary"}, database="Memory", state=state)
        self.assertEqual(verdict.outcome, DENY)
        self.assertIn("sensitive-widening", {f.check for f in verdict.findings})

    def test_titles_need_no_english(self):
        """A title stays in its author's language."""
        self.assertAllowed(create(COMPANY, "Memory", memory(Title="Réunion de lancement avec l'équipe du client")))


class TestTrashedRow(Base):
    """A page the session's last fetch showed in the trash (``<page url=...
    deleted>``) takes no update, whatever its database, with one reason."""

    def known(self, **entry):
        return {"pages": {checks.normalize_id(ROW): entry}}

    def test_a_trashed_pack_row_is_refused_with_one_reason(self):
        context = self.known(database="Memory", properties=memory(), complete=True, deleted=True)
        verdict = call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_properties", "properties": {"Kind": "Note"}}, context)
        self.assertDenied(verdict, "trashed-row")
        self.assertEqual(verdict.reason, "abrain guard refused this write: " + checks.TRASHED_REASON)
        self.assertTrue(checks.TRASHED_REASON.startswith("the page is in the trash: restore it in Notion, then retry"))

    def test_a_trashed_plain_page_and_a_body_edit_are_refused_too(self):
        context = self.known(pack_row=False, properties={}, deleted=True)
        verdict = call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "replace_content", "new_str": "x"}, context)
        self.assertDenied(verdict, "trashed-row")

    def test_a_live_row_is_judged_as_before(self):
        context = self.known(database="Memory", properties=memory(), complete=True, deleted=False)
        self.assertAllowed(call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_properties",
                                                                "properties": {"Compiled?": True}}, context))


class TestValuesReadBack(Base):
    """One property read in two modes is stored in one form, and a typed value
    read in a form not yet observed never loosens the guard (UNVERIFIED forms)."""

    def test_a_created_time_in_its_fetch_and_sql_spellings_is_one_value(self):
        fetch, sql = "2025-03-04T05:06:07.890Z", "2025-03-04 05:06:07Z"
        self.assertEqual(checks.canonical_datetime(fetch), checks.canonical_datetime(sql))
        self.assertEqual(checks.canonical_datetime(sql), "2025-03-04T05:06:07Z")
        self.assertEqual(checks.canonical_datetime("2025-03-04T07:06:07.000+02:00"), "2025-03-04T05:06:07Z")
        self.assertEqual(checks.canonical_datetime("2025-03-04"), "2025-03-04")  # a date alone is left as it is
        self.assertEqual(checks.canonical_datetime("Kick-off"), "Kick-off")
        self.assertEqual(checks.canonical_datetime(["2025-03-04 05:06:07Z"]), ["2025-03-04 05:06:07Z"])

    def test_a_fetched_title_loses_its_markup(self):
        fetched = 'Weekly sync <b><date start="2025-03-04" start-time="10:00" time-zone="America/Chicago" /></b>'
        self.assertEqual(checks.plain_text(fetched), "Weekly sync 2025-03-04 10:00")
        self.assertEqual(checks.plain_text("Weekly sync"), "Weekly sync")
        stored = checks.stored_properties({"Title": fetched, "Access": ['<mention-user url="user://%s"/>' % OWNER]}, "Title")
        self.assertEqual(stored["Title"], "Weekly sync 2025-03-04 10:00")
        self.assertIn(OWNER, stored["Access"][0])  # only the title is stripped: an id in another value is kept

    def test_an_access_naming_several_people_in_one_string_is_never_private(self):
        binding = company_binding()
        self.assertEqual(checks.level_of(["user://%s, user://%s" % (OWNER, COLLEAGUE)], binding), "shared")
        self.assertEqual(checks.level_of('<mention-user url="user://%s"/>' % OWNER, binding), "private")
        self.assertEqual(checks.level_of(['<mention-group url="space_permission_group://%s"/>' % new_id("dede")], binding), "shared")
        self.assertEqual(checks._refs(["user://%s" % OWNER, "Example Person"]), [checks.normalize_id(OWNER), "Example Person"])

    def test_a_widening_hidden_in_one_string_never_passes(self):
        state = memory(Sensitive="Health", Access="user://%s" % OWNER)
        verdict = update(COMPANY, {"Access": ["user://%s, user://%s" % (OWNER, COLLEAGUE)]}, database="Memory", state=state)
        self.assertNotEqual(verdict.outcome, ALLOW, verdict.reason)
        self.assertIn(COLLEAGUE, verdict.reason)

    def test_an_unregistered_agent_cannot_pass_a_second_reader_in_one_string(self):
        ds = bindings()[COMPANY]["databases"]["Memory"]["data_source_id"]
        verdict = call(COMPANY, "notion-create-pages", {"parent": {"data_source_id": ds}, "pages": [
            {"properties": memory(Access=["%s %s" % (OWNER, COLLEAGUE)])}]}, {"agent_id": AGENT_UNKNOWN})
        self.assertDenied(verdict, "agent-scope")

    def test_the_company_group_hidden_in_one_string_is_still_found_on_a_sensitive_row(self):
        verdict = create(COMPANY, "Memory", memory(Sensitive="Health", Access=["%s %s" % (OWNER, COMPANY_GROUP)]))
        self.assertDenied(verdict, "sensitive-company-group")
        state = memory(Sensitive="Health", Access="user://%s, %s" % (OWNER, COMPANY_GROUP))
        verdict = update(COMPANY, {"Sensitive": "Health"}, database="Memory", state=state)
        self.assertDenied(verdict, "sensitive-company-group")

    def test_a_sensitive_row_of_the_author_alone_passes_where_no_company_group_is_named(self):
        """A workspace with no company group (a personal Notion workspace) still takes a Sensitive
        row: the narrowest Access, the person writing and no one else, is safe whatever the group
        would have been."""
        alone = {COMPANY: company_binding(company_group_id=None)}
        row = memory(Sensitive="Money and legal", Access=[OWNER])
        self.assertEqual(create(COMPANY, "Memory", row, all_bindings=alone).outcome, checks.ALLOW)
        self.assertEqual(create(COMPANY, "Memory", dict(row, Access=["user://" + OWNER]), all_bindings=alone).outcome, checks.ALLOW)
        self.assertDenied(create(COMPANY, "Memory", dict(row, Access=[OWNER, COLLEAGUE]), all_bindings=alone), "sensitive-company-group")
        self.assertDenied(create(COMPANY, "Memory", dict(row, Access=[COLLEAGUE]), all_bindings=alone), "sensitive-company-group")
        self.assertEqual(create(COMPANY, "Memory", dict(row, Sensitive="None", Access=[COLLEAGUE]), all_bindings=alone).outcome, checks.ALLOW)

    def test_a_page_under_a_parent_the_session_never_read_is_refused(self):
        """An entity's row the session only found by a search says nothing of what a page under it
        would be part of. The guard is told what was not read, and refuses."""
        page = {"parent": {"type": "page_id", "page_id": ROW}, "pages": [{"properties": {"title": "Audit"}, "content": "Text."}]}
        self.assertDenied(call(COMPANY, "notion-create-pages", page, {"parent_seen": False}), "unseen-parent")
        self.assertEqual(call(COMPANY, "notion-create-pages", page, {"parent_seen": True}).outcome, checks.ALLOW)  # read, and no part of a wiki
        row = {"parent_seen": True, "parent_page": {"database": "Projects", "properties": {}}}
        self.assertDenied(call(COMPANY, "notion-create-pages", page, row), "plain-page")  # read, and an entity's row
        self.assertDenied(call(COMPANY, "notion-create-pages", page, row, all_bindings=older_bindings()), "wiki-sources")
        for command in checks.CONTENT_COMMANDS:
            edit = {"page_id": ROW, "command": command, "new_str": "x", "content": "x", "content_updates": [{"old_str": "a", "new_str": "b"}]}
            self.assertDenied(call(COMPANY, "notion-update-page", edit, {"page_seen": False}), "unseen-page")
        icon = {"page_id": ROW, "command": "update_properties", "icon": "📌"}
        self.assertEqual(call(COMPANY, "notion-update-page", icon, {"page_seen": False}).outcome, checks.ALLOW)

    def test_an_unknown_checkbox_form_is_unchecked(self):
        self.assertIsNone(checks._checkbox("✔"))
        self.assertIsNone(checks._checkbox({"checked": True}))


if __name__ == "__main__":
    unittest.main()


class TestMemorySource(Base):
    """A memory names where it comes from, by an evidence relation or by a
    line of its text beginning "Source:". The guard refuses an absent or an empty one, at the
    create and when the text is rewritten; it cannot tell a true source from a false one."""

    BARE = {"Evidence sources": None}
    TEXT = "On 30-11-2026 the kick-off was held.\nSource: conversation of 30-11-2026 with the owner"

    def test_a_relation_or_a_line(self):
        bare = memory(**self.BARE)
        self.assertDenied(create(COMPANY, "Memory", bare), "source-missing")
        for empty in ("Source:", "Source: n/a", "Source: none.", "source: TBD", "Source: -"):
            with self.subTest(empty):
                self.assertDenied(create(COMPANY, "Memory", bare, content="On 30-11-2026 the kick-off was held.\n" + empty), "source-missing")
        self.assertAllowed(create(COMPANY, "Memory", bare, content=self.TEXT))
        self.assertAllowed(create(COMPANY, "Memory", memory(**{"Evidence sources": None, "Evidence meeting": [SOURCE]})))
        self.assertAllowed(create(PERSONAL, "Memory", memory(personal_record)))
        self.assertDenied(create(PERSONAL, "Memory", memory(personal_record, **self.BARE)), "source-missing")

    def test_a_row_made_from_a_template_is_held_to_it_too(self):
        self.assertDenied(create(COMPANY, "Memory", memory(**self.BARE), template_id=ROW), "source-missing")
        self.assertDenied(create(COMPANY, "Memory", {"Title": "x"}, template_id=ROW), "required")
        self.assertAllowed(create(COMPANY, "Tasks", {"Kind": "Deadline", "Written by": "Agent"}, template_id=ROW))  # another database: its template fills the row

    def rewrite(self, state, **tool_input):
        context = {"pages": {ROW: {"database": "Memory", "properties": state, "complete": True}}}
        return call(COMPANY, "notion-update-page", dict(tool_input, page_id=ROW), context)

    def test_a_timeline_row_is_not_rewritten(self):
        """A Timeline / Evidence row is appended and never edited, its source kept with it; a wrong row is
        corrected by a new row (GBrain compiled-truth L108-L110)."""
        for state in (memory(**self.BARE), memory()):
            verdict = self.rewrite(state, command="replace_content", new_str=self.TEXT)
            self.assertDenied(verdict, "write-rule")
            self.assertIn("a new row corrects it", verdict.reason)
        bare = memory(**self.BARE)
        drop = [{"old_str": "Source: conversation of 30-11-2026 with the owner", "new_str": ""}]
        self.assertDenied(self.rewrite(bare, command="update_content", content_updates=drop), "write-rule")
        self.assertDenied(self.rewrite(bare, command="update_content", content_updates=[{"old_str": "kick-off", "new_str": "kickoff"}]), "write-rule")
        self.assertAllowed(update(COMPANY, {"Compiled?": True}, database="Memory", state=bare))
        self.assertAllowed(create(COMPANY, "Tasks", task()))


class TestWideScope(Base):
    """A decision holds for the question it answered unless
    the person said wider; the widest scope is confirmed by the person present."""

    def test_the_widest_scope_asks(self):
        verdict = create(COMPANY, "Memory", decision(Scope="The whole company"))
        self.assertEqual(verdict.outcome, ASK, verdict.reason)
        self.assertIn("wide-scope", verdict.checks)
        self.assertAllowed(create(COMPANY, "Memory", decision(Scope="This entity")))
        self.assertAllowed(create(COMPANY, "Memory", decision()))
        verdict = create(PERSONAL, "Memory", decision(personal_record, Scope="The whole workspace"))
        self.assertEqual(verdict.outcome, ASK, verdict.reason)

    def test_widening_an_existing_decision_asks_and_another_update_does_not(self):
        # A decision row of the archive is a Timeline / Evidence row, kept as written; the mover takes it to Decisions.
        self.assertDenied(update(COMPANY, {"Scope": "The whole company"}, database="Memory", state=decision()), "write-rule")
        self.assertAllowed(update(COMPANY, {"Compiled?": True}, database="Memory", state=decision(Scope="The whole company")))


class TestWikiSources(Base):
    """A page created under the wiki root, under an entity's row the session has
    read, or under a page the session knows as a wiki page, ends with its sources section, which
    mentions at least one page or address; an edit of a known wiki page keeps it."""

    IN_A_WIKI = "## How we invoice\nInvoices go out on the first working day.\n## Sources\n- <mention-page url=\"https://app.notion.com/p/abc\"/>"  # its property says who wrote it

    LEAF = "## How we invoice\nInvoices go out on the first working day.\n## Sources\n- <mention-page url=\"https://app.notion.com/p/abc\"/>\nWritten by: Agent"

    def under(self, parent, content, context=None):
        """In a workspace whose pack takes a page under an entity's row (``BEFORE_THE_FIELDS``)."""
        tool_input = {"parent": {"type": "page_id", "page_id": parent}, "pages": [{"properties": {"title": "Invoicing"}, "content": content}]}
        return call(COMPANY, "notion-create-pages", tool_input, context or {}, all_bindings=older_bindings())

    def test_under_the_wiki_root(self):
        all_bindings = bindings()
        root = all_bindings[COMPANY]["pages"]["wiki"]["page_id"]
        tool = lambda content: checks.check_tool_call(  # noqa: E731
            "mcp__%s__notion-create-pages" % COMPANY,
            {"parent": {"page_id": root}, "pages": [{"properties": {"title": "Invoicing"}, "content": content}]}, all_bindings, PACKS, {})
        self.assertAllowed(tool(self.IN_A_WIKI))
        self.assertDenied(tool("## How we invoice\nInvoices go out on the first working day."), "wiki-sources")
        self.assertDenied(tool("## How we invoice\nText.\n## Sources\n"), "wiki-sources")
        self.assertDenied(tool("## How we invoice\nText.\n## Sources\nn/a"), "wiki-sources")          # a word is no mention
        self.assertDenied(tool("## How we invoice\nText.\n## Sources\n- the signature"), "wiki-sources")
        self.assertAllowed(tool("## How we invoice\nText.\n## Sources\n- https://example.org/contract.pdf"))
        self.assertAllowed(tool("The pages beneath this one.\n## Sources\nNone: this page lists the pages beneath it."))

    def test_under_a_wiki_root_that_is_a_notion_wiki(self):
        """A root turned into a wiki in the app: its pages are created in its one data source."""
        all_bindings = bindings()
        source = all_bindings[COMPANY]["pages"]["wiki"]["data_source_id"]
        tool = lambda content: checks.check_tool_call(  # noqa: E731
            "mcp__%s__notion-create-pages" % COMPANY,
            {"parent": {"type": "data_source_id", "data_source_id": source}, "pages": [
                {"properties": {"title": "Invoicing", "Written by": "Agent", "Status": "Draft", "Author": WRITER}, "content": content}]},
            all_bindings, PACKS, {})
        self.assertDenied(tool("Invoices go out on the first working day."), "wiki-sources")
        self.assertAllowed(tool(self.IN_A_WIKI))

    def test_in_a_wiki_the_binding_records(self):
        """/abrain:connect records the wikis (Delivery & Clients, Direction, HR & Legal, the personal main wiki)
        in the binding, so ingest writes a wiki page there by the wiki's data source (rows created by data source).
        Such a page is a wiki page, held to its sources section; a wiki the binding does not record stays outside the binding,
        and another workspace's wiki is named as that workspace's."""
        delivery, page = new_id("d1d1"), new_id("d1d2")
        company = company_binding(wikis={"Delivery & Clients": {"page_id": page, "data_source_id": delivery}})
        all_bindings = bindings(company=company)

        def tool(content, connection=COMPANY, where=None):
            return checks.check_tool_call(
                "mcp__%s__notion-create-pages" % connection,
                {"parent": {"type": "data_source_id", "data_source_id": where or delivery},
                 "pages": [{"properties": {"title": "How the shop works", "Written by": "Agent", "Status": "Draft", "Author": WRITER}, "content": content}]}, all_bindings, PACKS, {})
        self.assertAllowed(tool(self.IN_A_WIKI))
        self.assertDenied(tool("Orders are paid at the counter."), "wiki-sources")
        self.assertDenied(tool(self.LEAF, connection=PERSONAL), "wrong-connection")
        self.assertIn("the wiki Delivery & Clients", tool(self.LEAF, connection=PERSONAL).reason)
        self.assertDenied(tool(self.LEAF, where=new_id("d1d3")), "wrong-connection")  # a wiki the binding does not record
        self.assertDenied(checks.check_tool_call(
            "mcp__%s__notion-create-pages" % COMPANY, {"parent": {"type": "data_source_id", "data_source_id": delivery}, "pages": [
                {"properties": {"title": "x"}, "content": self.LEAF}]}, bindings(), PACKS, {}), "wrong-connection")
        # A page under the wiki's own page (a wiki made from a page keeps its id) is held the same.
        self.assertDenied(checks.check_tool_call(
            "mcp__%s__notion-create-pages" % COMPANY, {"parent": {"page_id": page}, "pages": [{"properties": {"title": "x"}, "content": "No sources."}]},
            all_bindings, PACKS, {}), "wiki-sources")

    def test_under_an_entity_row_or_a_wiki_page_the_session_knows(self):
        row = {"parent_page": {"database": "Organizations", "properties": {}}}
        self.assertDenied(self.under(ORG, "No sources here.", row), "wiki-sources")
        self.assertAllowed(self.under(ORG, self.LEAF, row))
        deeper = {"parent_page": {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "properties": {}}}
        self.assertDenied(self.under(ROW, "A page two steps below the row.", deeper), "wiki-sources")
        self.assertAllowed(self.under(ROW, self.LEAF, deeper))
        self.assertAllowed(self.under(ORG, "A page under a parent the session has not read is not judged."))
        self.assertAllowed(self.under(TASK, "A page under a task is no wiki page.", {"parent_page": {"database": "Tasks", "properties": {}}}))

    def edit(self, known, **tool_input):
        return call(COMPANY, "notion-update-page", dict(tool_input, page_id=ROW), {"pages": {ROW: known}}, all_bindings=older_bindings())

    def test_an_edit_of_a_known_wiki_page_keeps_its_sources(self):
        wiki = {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "properties": {}}
        self.assertDenied(self.edit(wiki, command="replace_content", new_str="Invoices go out on the first working day."), "wiki-sources")
        self.assertAllowed(self.edit(wiki, command="replace_content", new_str=self.LEAF))
        gone = [{"old_str": "## Sources\n- the memory", "new_str": ""}]
        self.assertDenied(self.edit(wiki, command="update_content", content_updates=gone), "wiki-sources")
        self.assertAllowed(self.edit(wiki, command="update_content", content_updates=[{"old_str": "first", "new_str": "second"}]))
        plain = {"pack_row": False, "outside": IN_NO_WIKI, "properties": {}}
        self.assertAllowed(self.edit(plain, command="replace_content", new_str="A page that is no wiki page."))


class TestPersonForm(Base):
    """Notion takes a person in a people property as ``user://`` and
    the id with its dashes, and refuses the rest ("is not a user id"); the guard names that form
    before Notion refuses, with the person writing."""

    def sent(self, **over):
        """A Memory create as the model sends it, the people values untouched."""
        props = dict(as_sent(decision()), **fixtures.contracted_row(over))  # 3.0.6: the archive's names once the contract is applied
        return checks.check_tool_call("mcp__%s__notion-create-pages" % COMPANY, {
            "parent": {"data_source_id": ds(COMPANY, "Memory")}, "pages": [{"properties": props}]}, bindings(), PACKS, dict(IMPORT))

    def test_the_accepted_forms_pass(self):
        self.assertAllowed(self.sent(Access=[checks.person_value(OWNER)], Owner=[checks.person_value(OWNER)]))
        self.assertAllowed(self.sent(Access=[checks.group_value(PROJECT_GROUP)]))
        self.assertAllowed(self.sent(Access=json.dumps([checks.person_value(OWNER)])))  # a JSON list in a string, as the rows mode gives it

    def test_every_other_form_of_a_person_is_refused_and_the_accepted_one_named(self):
        bare = checks.normalize_id(OWNER)
        for wrong in ("internal", OWNER, [OWNER], [bare], json.dumps([bare]), ["user://" + bare], ["group://" + checks.normalize_id(PROJECT_GROUP)]):
            for prop in ("Access", "Owner"):
                with self.subTest(prop=prop, value=wrong):
                    verdict = self.sent(**{prop: wrong})
                    self.assertDenied(verdict, "person-form")
                    self.assertIn("%s.%s" % (MEMORY_NAME, fixtures.CONTRACT.get(prop, prop)), verdict.reason)
                    self.assertIn(checks.person_value(OWNER), verdict.reason)  # the person writing, in the accepted form

    def test_a_missing_access_names_the_form_too(self):
        verdict = self.sent(Access=None)
        self.assertDenied(verdict, "required")
        self.assertIn("%s needs Access (each person as user:// and the id with its dashes (the person writing: %s)" % (MEMORY_NAME, checks.person_value(OWNER)), verdict.reason)

    def test_an_update_is_judged_on_what_it_writes_not_on_the_state_read_back(self):
        state = memory(Access=[OWNER])  # a state may hold any form read back
        tool_input = {"page_id": ROW, "command": "update_properties", "properties": {"Compiled?": True}}
        context = {"pages": {ROW: {"database": "Memory", "properties": state, "complete": True}}}
        self.assertAllowed(checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, context))
        tool_input["properties"] = {"Access": [OWNER]}
        self.assertDenied(checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, context), "person-form")

    def test_the_values_are_built_from_any_form_of_the_id(self):
        bare = checks.normalize_id(OWNER)
        for given in (OWNER, bare, "user://" + bare, "https://app.notion.com/p/" + bare):
            self.assertEqual(checks.person_value(given), "user://" + OWNER)
        self.assertEqual(checks.group_value(checks.normalize_id(PROJECT_GROUP)), "space_permission_group-" + PROJECT_GROUP)
        self.assertIsNone(checks.person_value(""))




class TestMemoryArchive(Base):
    """The old Memory database is Timeline / Evidence, renamed in place, and a session appends its rows
    there, each with its source; a decision is the register's, so no new row takes the archive's Type
    Decision. The script that imports the old rows says so with ``run: import`` and is not held."""

    def test_a_session_appends_a_row(self):
        for connection, record in ((COMPANY, company_record), (PERSONAL, personal_record)):
            with self.subTest(connection):
                self.assertAllowed(_create_row(connection, "Memory", memory(record)))

    def test_no_new_row_takes_type_decision(self):
        self.assertAllowed(_create_row(COMPANY, "Memory", fact()))
        verdict = _create_row(COMPANY, "Memory", decision())
        self.assertDenied(verdict, "write-rule")
        self.assertIn("a row of Decisions, the register", verdict.reason)

    def test_the_import_still_writes_it(self):
        self.assertAllowed(_create_row(COMPANY, "Memory", memory(), context=IMPORT))

    def test_the_other_record_databases_are_not_the_archive(self):
        self.assertAllowed(_create_row(COMPANY, "Tasks", task()))
        self.assertAllowed(_create_row(COMPANY, "Projects", project()))

    def test_an_update_of_an_archive_row_is_held_by_the_write_rule(self):
        """Only Compiled?, Access and Sensitive change on a Timeline row."""
        self.assertDenied(update(COMPANY, {"Confidence": "Probable"}, database="Memory", state=memory(Access=[OWNER])), "write-rule")
        self.assertAllowed(update(COMPANY, {"Compiled?": True}, database="Memory", state=memory(Access=[OWNER])))

    def test_the_archive_is_found_by_its_former_name_too(self):
        """Whatever name a pack gives the database, the one it had as Memory is the archive."""
        self.assertTrue(checks.is_memory_archive({"name": "Renamed again", "formerly": ["Memories", "Memory"]}))
        self.assertTrue(checks.is_memory_archive({"name": "Memory", "formerly": None}))
        self.assertTrue(checks.is_memory_archive({"name": "Memory archive (old OS)"}))
        self.assertFalse(checks.is_memory_archive({"name": "Meetings", "formerly": ["Calls"]}))


class TestSubjectPage(Base):
    """An entity's row page keeps ① Current state and ④ History. It is edited
    by targeted commands only; a history line is never edited."""

    HISTORY = "- 12-12-2026 · Status: Proposed → Signed · source: https://app.notion.com/p/%s · by: abr-0123abcd" % ("a" * 32)

    def edit(self, tool_input, database="Projects", state=None):
        state = project() if state is None else state
        tool_input = dict({"page_id": ROW}, **tool_input)
        context = {"pages": {ROW: {"database": database, "properties": state, "complete": True}}}
        return checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, context)

    def updates(self, old, new="x"):
        return {"command": "update_content", "content_updates": [{"old_str": old, "new_str": new}]}

    def test_a_whole_rewrite_is_refused_on_every_entity_database(self):
        for database, state in (("Projects", project()), ("People", person()), ("Deals", deal())):
            with self.subTest(database):
                verdict = self.edit({"command": "replace_content", "new_str": "# Current state\nSigned."}, database, state)
                self.assertDenied(verdict, "subject-page-rewrite")
                self.assertIn("update_content", verdict.reason)
                self.assertIn("Timeline / Evidence row", verdict.reason)  # what happened is a timeline row

    def test_the_personal_entity_databases_too(self):
        tool_input = {"page_id": ROW, "command": "replace_content", "new_str": "text"}
        context = {"pages": {ROW: {"database": "Dossiers", "properties": dossier(), "complete": True}}}
        verdict = checks.check_tool_call("mcp__%s__notion-update-page" % PERSONAL, tool_input, bindings(), PACKS, context)
        self.assertDenied(verdict, "subject-page-rewrite")

    def test_a_record_row_may_still_be_rewritten(self):
        """The rule is for entities: a Task or a Meeting is not an entity page."""
        verdict = self.edit({"command": "replace_content", "new_str": "Done.\n\nNotes."}, "Tasks", task())
        self.assertNotIn("subject-page-rewrite", verdict.checks)

    def test_a_page_that_is_no_row_of_the_pack_may_be_rewritten(self):
        tool_input = {"page_id": ROW, "command": "replace_content", "new_str": "Plain page."}
        context = {"pages": {ROW: {"pack_row": False, "outside": IN_NO_WIKI, "properties": {}}}}
        self.assertAllowed(checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, context))

    def test_the_import_may_rewrite_a_row(self):
        tool_input = {"page_id": ROW, "command": "replace_content", "new_str": "Body."}
        context = {"run": "import", "pages": {ROW: {"database": "Projects", "properties": project(), "complete": True}}}
        self.assertNotIn("subject-page-rewrite", checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, context).checks)

    def test_a_history_line_is_not_edited(self):
        verdict = self.edit(self.updates(self.HISTORY, "- 12-12-2026 · corrected"))
        self.assertDenied(verdict, "history-line-edit")
        self.assertIn("never edited", verdict.reason)
        self.assertIn("a correction is a new row, Action Correction", verdict.reason)

    def test_the_forms_a_line_may_take(self):
        mention = '<mention-date start="2026-12-12"/> · Status: Proposed → Signed'
        for old in (self.HISTORY[2:],                                        # no bullet
                    "* " + self.HISTORY[2:],
                    "1. " + self.HISTORY[2:],
                    "**12-12-2026** · Status: Proposed → Signed",
                    "2026-12-12 · Status: Proposed → Signed",
                    "- " + mention,
                    "- " + mention.replace("mention-date", "date"),
                    "## ④ History\n\n" + self.HISTORY + "\n",                   # with its heading
                    "Intro\n" + self.HISTORY):                                 # in the middle of a longer old text
            with self.subTest(old[:40]):
                self.assertDenied(self.edit(self.updates(old)), "history-line-edit")

    def test_a_part_of_a_line_that_holds_its_fixed_words(self):
        """An old text that leaves the date out is still seen when it holds the
        line's fixed words; a value fragment alone is not (best effort, the cache holds no text)."""
        for old in ("Status: Proposed → Signed · source: https://app.notion.com/p/%s" % ("a" * 32), "Signed · by: abr-0123abcd",
                    '- <mention-date start="2026-12-12"></mention-date> · Status: Proposed → Signed'):
            with self.subTest(old[:30]):
                self.assertDenied(self.edit(self.updates(old)), "history-line-edit")
        self.assertNotIn("history-line-edit", self.edit(self.updates("Proposed → Signed")).checks)

    def test_the_fixed_words_are_english_in_one_form(self):
        """A ④ line's labels are « source: » and « by: », one form only. An
        undated fragment is known by them; the French labels « source : » and « par : » are not
        fixed words. A dated line is known by its date whatever its labels (``HISTORY_LINE``)."""
        self.assertEqual(checks.HISTORY_MARKS, (" · source: ", " · by: "))
        url = "https://app.notion.com/p/%s" % ("a" * 32)
        for old in ("Proposed → Signed · source: %s" % url, "Signed · by: abr-0123abcd"):
            with self.subTest(old):
                self.assertDenied(self.edit(self.updates(old)), "history-line-edit")
                self.assertDenied(self.edit({"command": "insert_content", "content": old}), "history-on-subject-page")
        for old in ("Proposed → Signed · source : %s" % url, "Signed · par : abr-0123abcd"):
            with self.subTest(old):
                self.assertNotIn("history-line-edit", self.edit(self.updates(old)).checks)
                self.assertNotIn("history-on-subject-page", self.edit({"command": "insert_content", "content": old}).checks)
        self.assertEqual(checks.history_line_count("12-12-2026 · Status: Proposed → Signed · source: %s · by: abr-0123abcd" % url), 1)

    def test_the_catch_all_row_is_a_entity_even_unread(self):
        """The binding names the catch-all row, so the guard lets a session edit
        it unread; its ① and ④ are held all the same."""
        catch = new_id("c4c4")
        bound = {COMPANY: company_binding(catch_all={"database": "Projects", "page_id": catch, "row": "General"})}
        context = {"pages": {}, "page_seen": True}
        for tool_input, check in (({"command": "replace_content", "new_str": "wiped"}, "subject-page-rewrite"),
                                  (self.updates(self.HISTORY[2:]), "history-line-edit")):
            with self.subTest(check):
                verdict = checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, dict({"page_id": catch}, **tool_input), bound, PACKS, context)
                self.assertDenied(verdict, check)
        self.assertIn("General", checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, {"page_id": catch, "command": "replace_content",
                                                                                              "new_str": "x"}, bound, PACKS, context).reason)
        insert = {"page_id": catch, "command": "insert_content", "content": self.HISTORY}
        verdict = checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, insert, bound, PACKS, context)
        self.assertNotIn("subject-page-rewrite", verdict.checks)
        self.assertDenied(verdict, "history-on-subject-page")  # its lines go on its history pages too

    def test_one_line_among_several_updates_is_enough(self):
        tool_input = {"command": "update_content", "content_updates": [
            {"old_str": "# Current state\nProposed.", "new_str": "# Current state\nSigned."},
            {"old_str": self.HISTORY, "new_str": "gone"}]}
        self.assertDenied(self.edit(tool_input), "history-line-edit")

    def test_the_first_section_is_rewritten_with_a_targeted_edit(self):
        """① is rewritten whole, but by an old_str inside ① alone: allowed. So is a text with a date that is no history line."""
        for old in ("## ① Current state\nProposed, awaiting the client's signature on <date start=\"2026-12-15\" />.\n\n",
                    "Proposed, awaiting the client's signature.", "Signed on 12-12-2026, kickoff 15-12-2026.",
                    "12-12-2026 is the date of the kickoff", "- 12-12-2026"):
            with self.subTest(old):
                self.assertAllowed(self.edit(self.updates(old, "Signed.")))

    def test_a_new_line_goes_on_a_history_page_not_on_the_entity_page(self):
        """The bound on an entity page: ④'s lines go on history pages
        under the entity; a new one is refused on the entity page itself, wherever it is placed.
        The lines already there stay: they are not touched (``test_a_history_line_is_not_edited``)."""
        for position in ({"type": "end"}, {"type": "after_content", "anchor": "## ④ History"}, None):
            with self.subTest(position):
                tool_input = {"command": "insert_content", "content": self.HISTORY}
                if position:
                    tool_input["position"] = position
                verdict = self.edit(tool_input)
                self.assertDenied(verdict, "history-on-subject-page")
                self.assertIn("Timeline / Evidence row", verdict.reason)  # no history line is written any more
        added = {"command": "update_content", "content_updates": [{"old_str": "## ④ History", "new_str": "## ④ History\n" + self.HISTORY[2:]}]}
        self.assertDenied(self.edit(added), "history-on-subject-page")
        # A line without its date is seen by its fixed words, as an edit of one is (history-line-edit).
        undated = {"command": "insert_content", "content": "Status: Proposed → Signed · source: https://app.notion.com/p/%s · by: abr-0123abcd" % ("a" * 32)}
        self.assertDenied(self.edit(undated), "history-on-subject-page")

    def test_the_headings_and_the_knowledge_lines_still_go_on_the_entity_page(self):
        """A session may add the ① and ④ headings, and a knowledge page's line goes at the end of ②."""
        for content in ("## ① Current state\n\n## ② Knowledge", "## ④ History",
                        "<page url=\"https://app.notion.com/p/%s\">Billing</page>\nHow the client is invoiced." % ("b" * 32)):
            with self.subTest(content[:20]):
                self.assertAllowed(self.edit({"command": "insert_content", "content": content, "position": {"type": "end"}}))

    def test_the_import_still_writes_lines_on_the_entity_page(self):
        tool_input = {"page_id": ROW, "command": "insert_content", "content": self.HISTORY, "position": {"type": "end"}}
        context = {"run": "import", "pages": {ROW: {"database": "Projects", "properties": project(), "complete": True}}}
        verdict = checks.check_tool_call("mcp__%s__notion-update-page" % COMPANY, tool_input, bindings(), PACKS, context)
        self.assertNotIn("history-on-subject-page", verdict.checks)

    def test_the_reasons_send_what_happened_to_the_timeline(self):
        rewrite = self.edit({"command": "replace_content", "new_str": "text"})
        self.assertIn("Timeline / Evidence row", rewrite.reason)
        edited = self.edit(self.updates(self.HISTORY))
        self.assertIn("Timeline / Evidence row", edited.reason)

    def test_properties_and_icon_still_update(self):
        self.assertAllowed(self.edit({"command": "update_properties", "properties": {"Status": "Done"}}))

    def test_a_history_line_in_a_page_that_is_no_entity_may_be_edited(self):
        verdict = self.edit(self.updates(self.HISTORY), "Tasks", task())
        self.assertNotIn("history-line-edit", verdict.checks)


class TestHistoryPages(Base):
    """The bound on an entity page: ④'s lines go on history pages, plain child pages of the entity titled
    by the pack (« History — {entity} ({n}) »), at most ``max_lines`` lines each, appended at the
    end and never edited; the ④ heading of the entity page lists them."""

    # A line in the dated ④ line form (its labels English; its values in the person's language);
    # ``by`` a People mention (it stays a mention).
    LINE = ('12-12-2026 · Statut: Proposition → Signé · source: <mention-page url="https://app.notion.com/p/%s"/> · by: '
            '<mention-page url="https://app.notion.com/p/%s"/>' % ("a" * 32, "b" * 32))
    TITLE = "History — Website redesign (2)"
    SUBJECT = {"database": "Projects", "properties": project(), "complete": True}
    LEAF = "## How we invoice\nInvoices go out on the first working day.\n## Sources\n- <mention-page url=\"https://app.notion.com/p/abc\"/>\nWritten by: Agent"

    def lines(self, n):
        return "\n".join([self.LINE] * n)

    def history(self, count=10, title=None):
        """A history page as the session's cache gives it: read in a fetch, ``count`` ④ lines seen."""
        return {"pack_row": False, "outside": IN_NO_WIKI, "history": True, "history_lines": count, "properties": {"title": title or self.TITLE}}

    def create(self, title, content, parent_entry=None, connection=COMPANY, parent=ROW, all_bindings=None):
        tool_input = {"parent": {"type": "page_id", "page_id": parent}, "pages": [{"properties": {"title": title}, "content": content}]}
        return call(connection, "notion-create-pages", tool_input, {} if parent_entry is None else {"parent_page": parent_entry}, all_bindings)

    def edit(self, known, **tool_input):
        return call(COMPANY, "notion-update-page", dict(tool_input, page_id=ROW), {"pages": {ROW: known}})

    def append(self, known, content=None, position=None):
        return self.edit(known, command="insert_content", content=self.LINE if content is None else content,
                         position={"type": "end"} if position is None else position)

    def test_the_pack_names_the_title_and_the_cap(self):
        for name in ("company", "personal"):
            with self.subTest(name):
                pack = checks.resolve_pack(PACKS[name], None, PACKS)
                self.assertEqual(checks.history_page(pack), {"title": "History — {entity} ({n})", "max_lines": 50})
                self.assertTrue(checks.is_history_title("History — Website redesign (3)", pack))
                self.assertTrue(checks.is_history_title("history — Website redesign (3)", pack))  # case and spaces read leniently: the stricter side
                for other in ("History of prices", "Historique — Website redesign (3)", "Billing", "", None):
                    self.assertFalse(checks.is_history_title(other, pack), other)
        self.assertEqual(checks.history_line_count(self.LINE + "<br />" + self.LINE + "\n\n" + self.LINE + "\nNot a line."), 3)

    def test_a_french_title_is_no_history_title(self):
        """The history title is « History — {entity} ({n}) », one form only. A page
        titled in the French form is not held as a history page: under an entity it is judged as
        a knowledge page, and the guard names the English title when it refuses a history page's form."""
        for name in ("company", "personal"):
            pack = checks.resolve_pack(PACKS[name], None, PACKS)
            for title in ("Historique — Website redesign (2)", "historique - Website redesign (2)"):
                with self.subTest((name, title)):
                    self.assertFalse(checks.is_history_title(title, pack))
        french = self.create("Historique — Website redesign (2)", self.LINE, self.SUBJECT, all_bindings=older_bindings())
        self.assertNotIn("history-page", french.checks)
        self.assertNotIn("history-title", french.checks)
        self.assertDenied(french, "wiki-sources")  # a knowledge page under the entity ends with its Sources
        renamed = self.edit({"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "properties": {}}, command="update_properties",
                            properties={"title": "Historique — Pricing (1)"})
        self.assertNotIn("history-title", renamed.checks)
        self.assertIn("Timeline / Evidence row", self.create("history — Website redesign (2)", self.LINE, self.SUBJECT).reason)

    def test_the_whole_title_shape_is_required(self):
        """A page is held as a history page only when its
        title has the whole shape « History — <entity> (<n>) », the em dash and the trailing number in parentheses
        both required; case and spaces are read leniently. « History — early days » and « History - early days »
        are a knowledge or wiki page's titles, which the guard does not hold as history pages, either way."""
        for name in ("company", "personal"):
            pack = checks.resolve_pack(PACKS[name], None, PACKS)
            for title in ("History — Website redesign (3)", "history — website redesign (3)", "HISTORY — Website redesign (12)",
                          "History—Website redesign (3)", "History  —  Website  redesign  (3)"):
                with self.subTest((name, title)):
                    self.assertTrue(checks.is_history_title(title, pack))
            for title in ("History — early days", "History - early days", "History – early days", "History - Website redesign (3)",
                          "History – Website redesign (3)", "History — Website redesign", "History — (2)", "History — Website redesign (3) notes",
                          "History — Website redesign(3)", "History — Website redesign (0)", "History of the studio (2)"):
                with self.subTest((name, title)):
                    self.assertFalse(checks.is_history_title(title, pack))
        for title in ("History — early days", "History - early days"):
            with self.subTest(title):
                knowledge = self.create(title, self.LEAF, self.SUBJECT, all_bindings=older_bindings())  # a knowledge page under the entity
                self.assertAllowed(knowledge)
                wiki = {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "properties": {}}
                self.assertAllowed(self.create(title, self.LEAF, wiki, all_bindings=older_bindings()))  # under a knowledge or wiki page
                self.assertAllowed(self.edit(wiki, command="update_properties", properties={"title": title}))  # a rename
                self.assertNotIn("history-page", self.create(title, self.LINE, self.SUBJECT).checks)
        for title in ("History — Website redesign (2)", "History—Website redesign (2)"):
            with self.subTest(title):
                wiki = {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "properties": {}}
                self.assertDenied(self.create(title, self.LEAF, wiki), "history-title")
                self.assertDenied(self.edit(wiki, command="update_properties", properties={"title": title}), "history-title")

    def test_a_history_page_is_created_under_the_entity_with_its_lines_only(self):
        """No Sources section, ④ lines only, at most the cap."""
        self.assertAllowed(self.create(self.TITLE, self.LINE, self.SUBJECT))
        self.assertAllowed(self.create(self.TITLE, self.lines(50), self.SUBJECT))
        self.assertAllowed(self.create("History — Tax return (1)", self.LINE, {"database": "Dossiers", "properties": dossier()}, connection=PERSONAL))
        for content in ("## History\n" + self.LINE, "Prose about the project.", self.LINE + "\n## Sources\n- https://example.org/x", self.LEAF):
            with self.subTest(content[:24]):
                verdict = self.create(self.TITLE, content, self.SUBJECT)
                self.assertDenied(verdict, "history-page")
                self.assertNotIn("wiki-sources", verdict.checks)
        full = self.create(self.TITLE, self.lines(51), self.SUBJECT)
        self.assertDenied(full, "history-page-full")
        joined = "<br />".join([self.LINE] * 26) + "\n" + self.lines(25)  # lines joined in one paragraph count one by one
        self.assertDenied(self.create(self.TITLE, joined, self.SUBJECT), "history-page-full")

    def test_its_title_has_the_pack_s_form(self):
        """A title of the history shape not written as the pack gives it (another case, no space around the em
        dash) is held as a history page and refused, the reason sending what happened to a Timeline / Evidence row
        (no new history page is taught); a title of another shape (no number, another dash, no entity) is a
        knowledge page's, judged as one (its Sources section)."""
        for title in ("history — Website redesign (2)", "History—Website redesign (2)", "HISTORY — Website redesign (2)"):
            with self.subTest(title):
                verdict = self.create(title, self.LINE, self.SUBJECT)
                self.assertDenied(verdict, "history-page")
                self.assertIn("Timeline / Evidence row", verdict.reason)
                self.assertNotIn("[the entity's name]", verdict.reason)
        for title in ("History — Website redesign", "History - Website redesign (2)", "History — (2)"):
            with self.subTest(title):
                verdict = self.create(title, self.LINE, self.SUBJECT, all_bindings=older_bindings())
                self.assertNotIn("history-page", verdict.checks)
                self.assertDenied(verdict, "wiki-sources")

    def test_the_catch_all_row_takes_history_pages_unread(self):
        catch = new_id("c4c4")
        bound = {COMPANY: company_binding(catch_all={"database": "Projects", "page_id": catch, "row": "General"})}
        self.assertAllowed(self.create("History — General (1)", self.LINE, parent=catch, all_bindings=bound))
        self.assertDenied(self.create("History — General (1)", "Prose.", parent=catch, all_bindings=bound), "history-page")

    def test_a_knowledge_page_may_not_take_the_history_title(self):
        """Under a knowledge page, under the wiki root, and by a rename."""
        wiki = {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "properties": {}}
        self.assertDenied(self.create(self.TITLE, self.LEAF, wiki), "history-title")
        self.assertDenied(self.create(self.TITLE, self.LINE, wiki), "history-title")
        all_bindings = bindings()  # the wiki root's id is made with each binding
        root = all_bindings[COMPANY]["pages"]["wiki"]["page_id"]
        self.assertDenied(self.create("History — Pricing (1)", self.LEAF, parent=root, all_bindings=all_bindings), "history-title")
        renamed = self.edit(wiki, command="update_properties", properties={"title": self.TITLE})
        self.assertDenied(renamed, "history-title")
        self.assertAllowed(self.edit(wiki, command="update_properties", properties={"title": "Billing"}))
        self.assertAllowed(self.create("Billing", self.LEAF, self.SUBJECT, all_bindings=older_bindings()))  # a knowledge page under the entity, in a workspace not rebuilt yet

    def test_nothing_goes_under_a_history_page(self):
        verdict = self.create("Notes", self.LEAF, self.history())
        self.assertDenied(verdict, "history-page")
        self.assertDenied(self.create(self.TITLE, self.LINE, self.history()), "history-page")

    def test_only_an_insert_at_its_end(self):
        """insert_content at its end; every other command refused, an edit of its text as
        an edit of a ④ line (``history-line-edit`` widened)."""
        self.assertAllowed(self.append(self.history(10)))
        self.assertAllowed(self.append(self.history(10), self.LINE + "<br />" + self.LINE))
        self.assertDenied(self.append(dict(self.history(10), outside=None)), "unknown-author")  # a wiki page may have the same title
        for position in ({"type": "start"}, {"type": "after_content", "anchor": self.LINE}, {"type": "before_content", "anchor": self.LINE}):
            with self.subTest(position):
                self.assertDenied(self.append(self.history(10), position=position), "history-page")
        no_position = self.edit(self.history(10), command="insert_content", content=self.LINE)
        self.assertDenied(no_position, "history-page")
        self.assertIn("Timeline / Evidence row", no_position.reason)  # the reason teaches no position
        self.assertDenied(self.edit(self.history(), command="replace_content", new_str=self.LINE), "history-line-edit")
        any_edit = self.edit(self.history(), command="update_content", content_updates=[{"old_str": "Signé", "new_str": "Perdu"}])
        self.assertDenied(any_edit, "history-line-edit")
        self.assertIn("Action Correction", any_edit.reason)
        for tool_input in ({"command": "update_properties", "properties": {"title": "Old lines"}}, {"command": "update_verification"}):
            with self.subTest(tool_input["command"]):
                self.assertDenied(self.edit(self.history(), **tool_input), "history-page")
        for content in ("A note under the lines.", "## Heading\n" + self.LINE, ""):
            with self.subTest(content[:20]):
                self.assertDenied(self.append(self.history(10), content), "history-page")

    def test_an_undated_line_is_refused_on_a_history_page(self):
        """On a history page a line without its leading date is not a ④ line: the insert is refused
        before it lands, so the line is sent again whole and the page keeps one line, not a wrong
        one and its correction."""
        undated = self.LINE[len("12-12-2026 · "):]
        self.assertIn(" · source: ", undated)
        self.assertDenied(self.append(self.history(10), undated), "history-page")
        self.assertDenied(self.create(self.TITLE, undated, self.SUBJECT), "history-page")
        self.assertAllowed(self.append(self.history(10), self.LINE))

    def test_an_insert_past_the_cap_goes_to_the_timeline(self):
        """The session counts the lines a fetch of the page showed; past the cap, or unread, the reason sends what
        happened to a Timeline / Evidence row (no next history page is taught)."""
        self.assertAllowed(self.append(self.history(49)))
        full = self.append(self.history(50))
        self.assertDenied(full, "history-page-full")
        self.assertIn("Timeline / Evidence row", full.reason)
        for taught in ("open the next history page", "notion-create-pages", "(3)"):
            self.assertNotIn(taught, full.reason)
        self.assertDenied(self.append(self.history(48), self.lines(3)), "history-page-full")
        unread = self.append(self.history(None))  # listed under its entity, its own lines never read
        self.assertDenied(unread, "history-page-full")
        self.assertIn("Timeline / Evidence row", unread.reason)

    def test_a_secret_is_still_refused_on_it(self):
        self.assertDenied(self.append(self.history(1), "12-12-2026 · Accès: — → password: Hunter22! · source: x · by: y"), "secret-shape")


class TestAPageSeenOnlyAsAStub(Base):
    """A page whose latest notion-fetch came back saved to a file can be read there: its text takes any edit but a
    whole rewrite, which would erase what was not read. One given back short by /abrain:doctor's hook
    was not shown: it takes no edit until it is fetched again (``context["stubs"]``)."""

    STUB = {"wording": "token-limit", "size": "57,182 characters"}
    SUBJECT = {"database": "Projects", "properties": project(), "complete": True}
    EDITS = ({"command": "update_content", "content_updates": [{"old_str": "Signed.", "new_str": "Delivered."}]},
             {"command": "insert_content", "content": "Delivered.", "position": {"type": "end"}},
             {"command": "replace_content", "new_str": "## ① Current state\nDelivered."})

    def edit(self, known, stub=STUB, extra=None, **tool_input):
        context = dict({"pages": {ROW: known} if known else {}}, **(extra or {}))
        if stub:
            context["stubs"] = {checks.normalize_id(ROW): stub}
        return call(COMPANY, "notion-update-page", dict(tool_input, page_id=ROW), context)

    def test_a_long_page_is_edited_like_any_other(self):
        for tool_input in self.EDITS[:2]:
            for stub in (None, self.STUB, {"wording": "too-large", "size": "57.8KB", "read": True}):
                with self.subTest(tool_input["command"], stub=stub):
                    self.assertAllowed(self.edit(self.SUBJECT, stub=stub, **tool_input))
        history = {"pack_row": False, "outside": IN_NO_WIKI, "history": True, "history_lines": 12, "properties": {"title": "History — Website redesign (1)"}}
        self.assertAllowed(self.edit(history, command="insert_content", content=TestHistoryPages.LINE, position={"type": "end"}))

    def test_a_long_page_is_not_replaced_whole(self):
        verdict = self.edit(self.SUBJECT, **self.EDITS[2])
        self.assertDenied(verdict, "stub-page")
        self.assertEqual(set(verdict.checks), {"stub-page"})
        for said in ("57,182 characters", "Website redesign", "update_content", "the file the fetch names"):
            self.assertIn(said, verdict.reason)

    def test_a_long_page_keeps_every_other_rule(self):
        unread = self.edit(None, extra={"page_seen": False}, **self.EDITS[0])      # its file was not read back: nothing is known of it
        self.assertDenied(unread, "unseen-page")
        history = {"pack_row": False, "outside": IN_NO_WIKI, "history": True, "history_lines": 50, "properties": {"title": "History — Website redesign (1)"}}
        self.assertDenied(self.edit(history, command="insert_content", content=TestHistoryPages.LINE, position={"type": "end"}), "history-page-full")

    def test_a_page_given_back_short_takes_no_edit(self):
        short = {"wording": "shortened", "size": "12,000 characters"}
        for tool_input in self.EDITS:
            with self.subTest(tool_input["command"]):
                verdict = self.edit(self.SUBJECT, stub=short, **tool_input)
                self.assertDenied(verdict, "stub-page")
                self.assertIn("Fetch it again", verdict.reason)

    def test_a_page_is_created_under_it_as_under_any_other(self):
        for title, content in (("History — Website redesign (1)", TestHistoryPages.LINE), ("Billing", TestHistoryPages.LEAF)):
            with self.subTest(title):
                tool_input = {"parent": {"type": "page_id", "page_id": ROW}, "pages": [{"properties": {"title": title}, "content": content}]}
                known = {"parent_page": self.SUBJECT, "parent_seen": True}
                self.assertAllowed(call(COMPANY, "notion-create-pages", tool_input, dict(known, stubs={checks.normalize_id(ROW): self.STUB}), all_bindings=older_bindings()))
                short = dict(known, stubs={checks.normalize_id(ROW): {"wording": "shortened", "size": "12,000 characters"}})
                self.assertDenied(call(COMPANY, "notion-create-pages", tool_input, short), "stub-page")

    def test_its_properties_are_judged_as_before(self):
        """Only its text is held: a property update goes to the row checks, on what the file showed."""
        self.assertAllowed(self.edit(self.SUBJECT, command="update_properties", properties={"Status": "Done"}))
        self.assertDenied(self.edit(self.SUBJECT, command="update_properties", properties={"Status": "Finished"}), "closed-select")

    def test_the_check_is_listed(self):
        self.assertIn("stub-page", checks.CHECKS)


class TestWriteSkills(Base):
    """abrain:ingest and abrain:remember are the write skills."""

    def test_ingest_and_remember_are_the_write_skills(self):
        self.assertEqual(checks.WRITE_SKILLS, {"abrain:ingest", "abrain:remember"})

    def test_the_refusal_names_the_skill_for_native_memory(self):
        tool_input = {"parent": "memory", "pages": [{"properties": {"title": "Notes"}}]}
        verdict = checks.write_skill_refusal([], "notion-create-pages", tool_input, bindings()[COMPANY])
        self.assertDenied(verdict, "no-write-skill")
        self.assertIn("abrain:remember", verdict.reason)
        self.assertNotIn("abrain:ingest", verdict.reason)

    def test_the_refusal_for_a_new_row_of_the_archive_points_to_ingest_and_remember(self):
        parent = {"data_source_id": bindings()[COMPANY]["databases"]["Memory"]["data_source_id"]}
        verdict = checks.write_skill_refusal([], "notion-create-pages", {"parent": parent, "pages": []}, bindings()[COMPANY])
        self.assertIn("abrain:ingest", verdict.reason)
        self.assertIn("abrain:remember", verdict.reason)

    def test_a_session_that_loaded_a_write_skill_is_not_refused(self):
        self.assertIsNone(checks.write_skill_refusal([checks.WRITE_MARKER], "notion-update-page", {}, bindings()[COMPANY]))


class TestHostedTools(Base):
    """Every hosted write tool that can remove or falsify an entity's ① or ④
    without a trace is ruled on that one criterion (``checks.HOSTED_TOOLS``), by the page or database its input names."""

    HISTORY = new_id("a7a7")
    KNOWLEDGE = new_id("a8a8")
    UNREAD = new_id("a9a9")
    ENTITY_ROW = {"database": "Projects", "properties": project(), "complete": True}
    HISTORY_PAGE = {"pack_row": False, "outside": IN_NO_WIKI, "history": True, "history_lines": 3, "properties": {"title": "History — Website redesign (1)"}}
    KNOWN = {ROW: ENTITY_ROW, HISTORY: HISTORY_PAGE, KNOWLEDGE: {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "properties": {"title": "Billing"}}}

    def judge(self, tool, tool_input, known=None, binding=None):
        return call(COMPANY, tool, tool_input, context={"markers": [checks.WRITE_MARKER], "targets": dict(self.KNOWN if known is None else known)},
                    all_bindings=bindings(company=binding) if binding else None)

    def url(self, ident):
        return "https://app.notion.com/p/%s" % ident.replace("-", "")

    def test_the_table_covers_the_hosted_list(self):
        """Notion's 68 tools (tools-faqs, read 16-12-2026) and the 10 more a hosted connection exposed that day."""
        docs = set("""ai-search calendar-cancel-events calendar-create-events calendar-list-calendar-resources calendar-list-calendars
            calendar-list-contacts calendar-list-coworkers-events calendar-list-events calendar-update-events connector-search
            convert-page-to-skill create-attachment create-comment create-database create-file-upload create-folder create-pages
            create-suggested-edit create-view delete-comment delete-databases delete-pages download-attachment download-skill
            duplicate-page fetch get-async-task get-comments get-enabled-skills get-file-content get-file-download-urls get-groups
            get-self get-session-status get-suggested-edit get-teams get-tool-access get-users get-version-changes
            list-page-backlinks list-pages list-session-events memory-search move-pages query-data-sources query-meeting-notes
            query-sessions read-session-event resolve-suggested-edit restore-pages restore-version search search-agents
            search-sessions send-message-to-session set-comment-reaction set-discussion-resolved spawn-session stop-session
            update-comment update-data-source update-enabled-skills update-folder update-page update-view upload-skill
            view-version wait-session""".split())
        live = (docs - {"ai-search", "get-file-content", "update-enabled-skills"}) | {
            "convert-to-meetings-database", "create-meeting-note", "link-meeting-note-to-calendar-event", "update-page-favorites",
            "update-sidebar-tabs", "get-sidebar-tabs", "update-skill-settings", "complete-mcp-setup", "get-setup-guide", "get-context"}
        self.assertEqual((len(docs), len(live), len(docs | live)), (68, 75, 78))
        self.assertEqual(set(checks.HOSTED_TOOLS), {"notion-" + n for n in docs | live})
        self.assertEqual({s for s, _r in checks.HOSTED_TOOLS.values()}, {"checked", "target", "rights", "unguarded", "read"})
        for tool, (status, rule) in checks.HOSTED_TOOLS.items():
            self.assertTrue(rule or status == "read", tool)
        self.assertEqual(checks.WRITE_TOOLS, {"notion-create-pages", "notion-update-page", "notion-move-pages", "notion-duplicate-page",
                                              "notion-create-database", "notion-update-data-source", "notion-create-view",
                                              "notion-update-view", "notion-delete-pages", "notion-delete-databases",
                                              "notion-create-suggested-edit"})
        # The tools that rewrite a page out of the guard's sight, and none that leaves ① and ④ alone.
        for tool in ("notion-restore-version", "notion-resolve-suggested-edit", "notion-convert-page-to-skill", "notion-convert-to-meetings-database"):
            self.assertIn(tool, checks.GUARDED_TOOLS)
        for tool, status in (("notion-create-comment", "rights"), ("notion-update-comment", "rights"), ("notion-delete-comment", "rights"),
                             ("notion-create-attachment", "unguarded"), ("notion-create-file-upload", "unguarded"), ("notion-update-page-favorites", "unguarded")):
            self.assertEqual(checks.HOSTED_TOOLS[tool][0], status, tool)
            self.assertAllowed(call(COMPANY, tool, {"page_id": ROW, "page_urls": [self.url(ROW)]}))

    def test_restore_version(self):
        dbs = bindings()[COMPANY]["databases"]
        for target in (ROW, self.HISTORY, self.url(ROW), dbs["Projects"]["database_id"], dbs["Meetings"]["data_source_id"]):
            with self.subTest(target):
                self.assertDenied(self.judge("notion-restore-version", {"page": target, "time": "2026-12-01T10:00:00Z"}), "entity-target")
        verdict = self.judge("notion-restore-version", {"page": self.HISTORY, "time": "2026-12-01T10:00:00Z"})
        self.assertIn("is an older history page, kept as it is", verdict.reason)
        self.assertIn("undoing what was written since", verdict.reason)
        parent, catch_row = new_id("aaa0"), new_id("aaa1")
        holder = company_binding(parent_page_id=parent)
        self.assertDenied(self.judge("notion-restore-version", {"page": parent, "time": "2026-12-01T10:00:00Z"}, binding=holder), "entity-target")
        self.assertDenied(self.judge("notion-restore-version", {"page": self.UNREAD, "time": "2026-12-01T10:00:00Z"}), "unseen-target")
        self.assertAllowed(self.judge("notion-restore-version", {"page": self.KNOWLEDGE, "time": "2026-12-01T10:00:00Z"}))  # a knowledge page
        catch = company_binding(catch_all={"database": "Projects", "row": "General", "page_id": catch_row})
        self.assertDenied(self.judge("notion-restore-version", {"page": catch_row, "time": "2026-12-01T10:00:00Z"}, known={}, binding=catch),
                          "entity-target")  # the catch-all row, read or not

    def test_resolve_suggested_edit(self):
        """A person accepts, on any page: the guard sees the call, not who chose it. A session may take its own suggestion back."""
        def edit(page):
            return "discussion://%s/%s/%s" % (page.replace("-", ""), new_id("b1b1").replace("-", ""), new_id("b2b2").replace("-", ""))
        for url in [edit(page) for page in (ROW, self.HISTORY, self.UNREAD, self.KNOWLEDGE)] + ["discussion://x"]:
            with self.subTest(url):
                verdict = self.judge("notion-resolve-suggested-edit", {"suggested_edit_url": url, "action": "accept"})
                self.assertDenied(verdict, "suggestion-accept")
                self.assertIn("a person accepts a suggested edit, in Notion", verdict.reason)
                self.assertAllowed(self.judge("notion-resolve-suggested-edit", {"suggested_edit_url": url, "action": "reject"}))

    def test_a_persons_own_page_is_not_rewritten_by_another_tool(self):
        """What would restore, replace, append to or trash the page is refused as its direct edit is; moving it leaves its text."""
        own = {self.KNOWLEDGE: {"pack_row": False, "outside": IN_NO_WIKI, "wiki": True, "marks": ["Person"], "properties": {"title": "Billing"}}}
        page = self.KNOWLEDGE
        for tool, tool_input in (("notion-restore-version", {"page": page, "time": "2026-12-01T10:00:00Z"}),
                                 ("notion-upload-skill", {"page_id": page, "action": "complete"}), ("notion-convert-page-to-skill", {"page_url": self.url(page)}),
                                 ("notion-create-meeting-note", {"parent": {"type": "page", "url": self.url(page)}}), ("notion-delete-pages", {"page_ids": [page]})):
            with self.subTest(tool):
                self.assertDenied(self.judge(tool, tool_input, known=own), "own-page")
        for tool, tool_input in (("notion-move-pages", {"page_or_database_ids": [page], "new_parent": {"page_id": page}}), ("notion-duplicate-page", {"page_id": page})):
            self.assertAllowed(self.judge(tool, tool_input, known=own))

    def test_the_two_skill_tools(self):
        for tool, key, value in (("notion-convert-page-to-skill", "page_url", self.url), ("notion-upload-skill", "page_id", lambda i: i)):
            with self.subTest(tool):
                for page in (ROW, self.HISTORY):
                    self.assertDenied(self.judge(tool, {key: value(page), "action": "complete"}), "entity-target")
                self.assertDenied(self.judge(tool, {key: value(self.UNREAD), "action": "complete"}), "unseen-target")
                self.assertAllowed(self.judge(tool, {key: value(self.KNOWLEDGE), "action": "complete"}))

    def test_convert_to_meetings_database(self):
        dbs = bindings()[COMPANY]["databases"]
        for name in ("Projects", "Meetings", "Organizations"):
            with self.subTest(name):
                self.assertDenied(self.judge("notion-convert-to-meetings-database", {"databaseUrl": "collection://%s" % dbs[name]["data_source_id"]}), "entity-target")
        self.assertIn("the workspace's owner to decide", self.judge("notion-convert-to-meetings-database", {"databaseUrl": self.url(dbs["Meetings"]["database_id"])}).reason)
        self.assertAllowed(self.judge("notion-convert-to-meetings-database", {"databaseUrl": self.url(new_id("abc0"))}))  # not the brain's
        listed = company_binding()
        view = new_id("abc6")
        listed["databases"]["Projects"]["view_ids"] = [view]
        self.assertDenied(self.judge("notion-convert-to-meetings-database", {"databaseUrl": "view://%s" % view}, binding=listed), "entity-target")
        self.assertDenied(self.judge("notion-convert-to-meetings-database", {"databaseUrl": "view://%s" % new_id("abc7")}), "unseen-target")

    def test_create_meeting_note(self):
        for page in (ROW, self.HISTORY):
            with self.subTest(page):
                self.assertDenied(self.judge("notion-create-meeting-note", {"parent": {"type": "page", "url": self.url(page)}, "title": "Call"}), "entity-target")
        self.assertDenied(self.judge("notion-create-meeting-note", {"parent": {"type": "page", "url": self.url(self.UNREAD)}}), "unseen-target")
        for tool_input in ({"title": "Call"}, {"parent": {"type": "dataSource", "url": "collection://%s" % new_id("abc1")}},
                           {"parent": {"type": "page", "url": self.url(self.KNOWLEDGE)}}):
            self.assertAllowed(self.judge("notion-create-meeting-note", tool_input))

    def test_custom_agent_sessions_are_not_refused(self):
        """Refusing them would block a whole Notion feature; reference/access.md says a Custom Agent's writes do not pass the guard."""
        for tool, tool_input in (("notion-spawn-session", {"agent_url": "agent://x/y", "initial_message": "Update the project page"}),
                                 ("notion-send-message-to-session", {"session_url": "session://x", "message": "go on"}),
                                 ("notion-stop-session", {"session_url": "session://x"})):
            with self.subTest(tool):
                self.assertEqual(checks.HOSTED_TOOLS[tool][0], "unguarded" if tool == "notion-stop-session" else "rights")
                self.assertNotIn(tool, checks.GUARDED_TOOLS)
                self.assertAllowed(self.judge(tool, tool_input))
        self.assertNotIn("custom-agent", checks.CHECKS)
        access = (Path(__file__).resolve().parents[2] / "reference" / "access.md").read_text(encoding="utf-8")
        self.assertIn("its writes do not pass the guard", access)

    def test_move_duplicate_and_delete(self):
        dbs = bindings()[COMPANY]["databases"]
        for page in (ROW, self.HISTORY):
            with self.subTest(page):
                self.assertDenied(self.judge("notion-move-pages", {"page_or_database_ids": [page], "new_parent": {"page_id": self.KNOWLEDGE}}), "entity-target")
                self.assertDenied(self.judge("notion-delete-pages", {"page_ids": [self.KNOWLEDGE, page]}), "entity-target")
        self.assertDenied(self.judge("notion-move-pages", {"page_or_database_ids": [self.KNOWLEDGE], "new_parent": {"page_id": self.HISTORY}}), "entity-target")
        self.assertDenied(self.judge("notion-delete-pages", {"page_ids": [self.UNREAD]}), "unseen-target")
        self.assertAllowed(self.judge("notion-move-pages", {"page_or_database_ids": [self.KNOWLEDGE], "new_parent": {"page_id": ROW}}))
        self.assertAllowed(self.judge("notion-move-pages", {"page_or_database_ids": [dbs["Tasks"]["database_id"]], "new_parent": {"page_id": self.KNOWLEDGE}}))
        self.assertDenied(self.judge("notion-duplicate-page", {"page_id": self.HISTORY}), "entity-target")
        self.assertDenied(self.judge("notion-duplicate-page", {"page_id": self.UNREAD}), "unseen-target")
        self.assertAllowed(self.judge("notion-duplicate-page", {"page_id": ROW}))  # an entity page's copy: the original's ① and ④ untouched
        self.assertAllowed(self.judge("notion-duplicate-page", {"page_id": self.KNOWLEDGE}))
        self.assertAllowed(self.judge("notion-delete-pages", {"page_ids": [self.KNOWLEDGE]}))
        self.assertDenied(self.judge("notion-delete-databases", {"database_ids": [dbs["Projects"]["database_id"]]}), "entity-target")
        self.assertAllowed(self.judge("notion-delete-databases", {"database_ids": [new_id("abc2")]}))

    def test_update_page_commands_that_bypass_the_lines(self):
        """apply_template appends another page's text, is_skill makes the page a Skill, allow_deleting_content deletes child pages:
        on an entity's page each could change ① or ④ out of the guard's sight."""
        context = {"markers": [checks.WRITE_MARKER], "pages": {ROW: self.ENTITY_ROW}}
        for tool_input in ({"command": "apply_template", "template_id": new_id("abc3")},
                           {"command": "update_properties", "is_skill": True},
                           {"command": "update_content", "allow_deleting_content": True, "content_updates": [{"old_str": "a", "new_str": "b"}]}):
            with self.subTest(tool_input):
                self.assertDenied(call(COMPANY, "notion-update-page", dict(tool_input, page_id=ROW), context=context), "entity-target")
        self.assertAllowed(call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_properties", "properties": {"Status": "Done"}}, context=context))
        history = {"markers": [checks.WRITE_MARKER], "pages": {self.HISTORY: self.HISTORY_PAGE}}
        self.assertDenied(call(COMPANY, "notion-update-page", {"page_id": self.HISTORY, "command": "insert_content", "is_skill": True,
                                                                "content": "01-12-2026 · x: a → b · source: s · by: p", "position": {"type": "end"}}, context=history), "entity-target")
        self.assertDenied(call(COMPANY, "notion-update-page", {"page_id": self.HISTORY, "command": "apply_template", "template_id": new_id("abc4")}, context=history),
                          "history-page")
        unseen = {"markers": [checks.WRITE_MARKER], "page_seen": False}
        self.assertDenied(call(COMPANY, "notion-update-page", {"page_id": self.UNREAD, "command": "apply_template", "template_id": new_id("abc5")}, context=unseen), "unseen-page")
        self.assertDenied(call(COMPANY, "notion-update-page", {"page_id": self.UNREAD, "command": "update_properties", "is_skill": True}, context=unseen), "unseen-target")
        knowledge = {"markers": [checks.WRITE_MARKER], "pages": {self.KNOWLEDGE: self.KNOWN[self.KNOWLEDGE]}}
        self.assertAllowed(call(COMPANY, "notion-update-page", {"page_id": self.KNOWLEDGE, "command": "update_properties", "is_skill": True}, context=knowledge))



# ---------------------------------------------------------------------------------------------
# The guard's write rules (checks.WRITE_RULES), each with its offline cases.

def _v3_record(**over):
    """A back-office row written from a repository with no registry row: Written by Agent, its Agent relation empty."""
    row = {"Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None", "Author": [OWNER], "Written by": "Agent"}
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}


def _timeline_row(**over):
    row = {"Projects": [PROJECT], "Access": [OWNER], "Sensitive": "None", "Title": "The client signed the renewal",
           "date:Date:start": "2026-12-14", "Action": "Fact", "Evidence sources": [SOURCE], "Written by": "Agent"}
    row.update(over)
    return {k: v for k, v in row.items() if v is not None}


def _fact_row(**over):
    return _v3_record(**dict({"Statement": "The day rate is 640 EUR.", "Kind": "Fact", "Status": "Active", "date:Valid from:start": "2026-12-14",
                              "Evidence sources": [SOURCE]}, **over))


def _decision_row(**over):
    return _v3_record(**dict({"Title": "Invoices go out on the first working day.", "date:Date:start": "2026-12-14", "Status": "Accepted",
                              "Scope": "This entity", "Why": "Asked by the client on 14-12-2026; it holds for this client alone.",
                              "Decided by": [new_id("de01")], "Owner": [OWNER], "Evidence sources": [SOURCE]}, **over))


def _known(database, properties, complete=True, **extra):
    return {"pages": {ROW: dict({"database": database, "properties": properties, "complete": complete}, **extra)}}


def _props(page_id=ROW, **properties):
    return {"page_id": page_id, "command": "update_properties", "properties": as_sent(properties)}


class TestV3TimelineAppended(Base):
    """Append-only (GBrain compiled-truth L108-L110): a session appends a Timeline / Evidence row with its
    source; a row is never edited, a wrong one corrected by a new row; Compiled?, Access and Sensitive still change."""

    def test_a_new_row_with_its_source(self):
        self.assertAllowed(_create_row(COMPANY, "Memory", _timeline_row()))
        self.assertAllowed(_create_row(COMPANY, "Memory", _timeline_row(**{"Evidence sources": None, "Source URL": "https://example.org/mail/1"})))
        self.assertAllowed(_create_row(COMPANY, "Memory", _timeline_row(**{"Evidence sources": None}), content="Source: call of 14-12-2026 with the client"))
        self.assertDenied(_create_row(COMPANY, "Memory", _timeline_row(**{"Evidence sources": None})), "source-missing")

    def test_the_archives_carried_fields_are_not_asked_of_a_session(self):
        verdict = _create_row(COMPANY, "Memory", _timeline_row())
        self.assertNotIn("required", verdict.checks)  # Type, Status and Confidence are carried for the import
        self.assertDenied(_create_row(COMPANY, "Memory", {k: v for k, v in _timeline_row().items() if k != "Title"}), "required")

    def test_no_row_of_type_decision(self):
        verdict = _create_row(COMPANY, "Memory", _timeline_row(Type="Decision"))
        self.assertDenied(verdict, "write-rule")
        self.assertIn("Decisions", verdict.reason)

    def test_a_decision_is_written_once(self):
        """A Timeline row repeated each decision, so that nobody knew which of the two counts."""
        for connection, row in ((COMPANY, _timeline_row(Action="Decision")), (PERSONAL, dict(
                {k: v for k, v in _timeline_row(Action="Decision").items() if k not in ("Access", "Sensitive", "Projects")}, Dossiers=[PROJECT]))):
            verdict = _create_row(connection, "Memory", row)
            self.assertDenied(verdict, "write-rule")
            for words in ("a decision is written once", "Evidence sources", "The fix: no timeline row for it", "keeps its row, Action Fact"):
                self.assertIn(words, verdict.reason)
        older = bindings(company=company_binding(pack_version="3.0.12"))  # its decisions have no relation to a source yet
        self.assertAllowed(_create_row(COMPANY, "Memory", _timeline_row(Action="Decision"), all_bindings=older))
        self.assertNotIn("write-rule", _create_row(COMPANY, "Memory", _timeline_row(Action="Decision"), context=dict(IMPORT)).checks)

    CHOICE = {"Title": "The day rate is 700 EUR.", "Status": "Accepted", "Projects": [PROJECT]}

    def told(self, title, decision=None, connection=COMPANY, **over):
        """A new timeline row, in a session that wrote or read that decision."""
        known = {"decisions": [{"page_id": new_id("dd01"), "database": "Decisions", "properties": decision or self.CHOICE}]}
        return _create_row(connection, "Memory", _timeline_row(**dict({"Title": title, "Action": "Fact"}, **over)), context=known)

    def test_a_decision_is_not_told_again_under_another_action(self):
        """Action Fact, the same sentence: the second row that hid which of the two counts."""
        for title in ("The day rate is 700 EUR", "Nadia decided that the day rate is 700 EUR", "Decision of 12 December: the day rate is 700 EUR."):
            for action in ("Fact", "Supersedes"):
                with self.subTest(title=title, action=action):
                    verdict = self.told(title, Action=action)
                    self.assertDenied(verdict, "write-rule")
                    for words in ("repeats the decision « The day rate is 700 EUR. »", "https://app.notion.com/p/" + new_id("dd01").replace("-", "")[:4],
                                  "a decision is written once", "The fix: no timeline row for it", "its title says what happened"):
                        self.assertIn(words, verdict.reason)
        french = dict(self.CHOICE, Title="On répond aux mails sous un jour ouvré")
        self.assertDenied(self.told("Nadia a décidé qu’on répond aux mails sous un jour ouvré.", french), "write-rule")

    def test_what_else_happened_that_day_keeps_its_row(self):
        for title in ("The client sent the shop photos", "The new day rate was announced to Marlow Bakery", "Launch plan v2 sent to Marlow Bakery",
                      "The day rate was 640 EUR until today", "Nadia decided to visit the shop on Friday"):
            with self.subTest(title):
                self.assertAllowed(self.told(title))
        quote = dict(self.CHOICE, Title="Nothing starts before the quote is signed")
        self.assertAllowed(self.told("The quote was signed", quote))
        # The vote a decision rests on, though it names what was voted; a correction, which quotes what it corrects.
        self.assertAllowed(self.told("The board voted 4 to 1: the day rate is 700 EUR"))
        self.assertAllowed(self.told("Nadia had not decided that the day rate is 700 EUR", Action="Correction"))
        # What happens to a decision, or who took it elsewhere, is an event that names it: refused, it was lost.
        kiosk = dict(self.CHOICE, Title="Open the station kiosk")
        for title in ("The council postponed its decision to open the station kiosk", "Ines refused our decision to open the station kiosk", "Nobody has decided to open the station kiosk",
                      "The council heard why we decided to open the station kiosk"):
            with self.subTest(title):
                self.assertAllowed(self.told(title, kiosk))
        self.assertAllowed(self.told("Vote : le tarif passe à 20 EUR, décidé par le syndicat", dict(self.CHOICE, Title="Le tarif passe à 20 EUR")))
        for title in ("Decided: open the station kiosk", "The council decided to open the station kiosk", "Decision to open the station kiosk"):
            with self.subTest(title):
                self.assertDenied(self.told(title, kiosk), "write-rule")
        self.assertDenied(self.told("Il a été décidé d’ouvrir le kiosque", dict(self.CHOICE, Title="Ouvrir le kiosque")), "write-rule")

    def test_the_same_words_elsewhere_are_not_a_repetition(self):
        """Another entity's decision, one no longer in force, one whose entity the session does not know, a workspace not rebuilt, an import."""
        same = "The day rate is 700 EUR"
        self.assertAllowed(self.told(same, dict(self.CHOICE, Projects=[PROJECT_2])))
        self.assertAllowed(self.told(same, {k: v for k, v in self.CHOICE.items() if k != "Projects"}))
        for status in ("Superseded", "Rejected"):
            self.assertAllowed(self.told(same, dict(self.CHOICE, Status=status)))
        self.assertDenied(self.told(same, dict(self.CHOICE, Status="Proposed")), "write-rule")
        self.assertAllowed(self.told("Nadia decided: yes", dict(self.CHOICE, Title="Yes")))  # a word is no sentence
        known = {"decisions": [{"page_id": new_id("dd01"), "database": "Decisions", "properties": self.CHOICE}]}
        older = bindings(company=company_binding(pack_version="3.0.12"))
        self.assertAllowed(_create_row(COMPANY, "Memory", _timeline_row(Title=same, Action="Fact"), context=known, all_bindings=older))
        self.assertNotIn("write-rule", _create_row(COMPANY, "Memory", _timeline_row(Title=same, Action="Fact"), context=dict(IMPORT, **known)).checks)

    def test_a_row_is_never_edited(self):
        state = memory()
        for write in ({"Title": "Another title"}, {"date:Date:start": "2026-12-01"}, {"Projects": [PROJECT_2]}):
            with self.subTest(write):
                self.assertDenied(call(COMPANY, "notion-update-page", _props(**write), _known("Memory", state)), "write-rule")
        for command in ({"command": "replace_content", "new_str": "x"}, {"command": "insert_content", "content": "more", "position": {"type": "end"}},
                        {"command": "update_content", "content_updates": [{"old_str": "a", "new_str": "b"}]}):
            with self.subTest(command["command"]):
                verdict = call(COMPANY, "notion-update-page", dict(command, page_id=ROW), _known("Memory", state))
                self.assertDenied(verdict, "write-rule")
                self.assertIn("Action Correction", verdict.reason)

    def test_what_still_changes(self):
        state = memory()
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(**{"Compiled?": True}), _known("Memory", state)))
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Access=[OWNER, COLLEAGUE]), _known("Memory", state)))
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Title="x"), dict(_known("Memory", state), **IMPORT)))  # the import

    def test_hosted_tools_that_rewrite_or_remove_a_row(self):
        context = {"targets": {checks.normalize_id(ROW): {"database": "Memory", "properties": memory(), "complete": True}}}
        for tool, tool_input in (("notion-delete-pages", {"page_ids": [ROW]}), ("notion-restore-version", {"page": ROW, "version": "v"}),
                                 ("notion-move-pages", {"page_or_database_ids": [ROW], "new_parent": {"page_id": PROJECT}}),
                                 ("notion-upload-skill", {"page_id": ROW}), ("notion-convert-page-to-skill", {"page_url": ROW})):
            with self.subTest(tool):
                verdict = call(COMPANY, tool, tool_input, dict(context, markers=["write"]))
                self.assertDenied(verdict, "entity-target")
                self.assertIn("kept as written", verdict.reason)


class TestV3FactsAndTakes(Base):
    """Active → Superseded, GBrain's takes kinds: a claim is kept as written; a value that changes is a new row
    and the old one Superseded with its pair; Active → Retracted for a claim found wrong."""

    def test_a_new_fact(self):
        self.assertAllowed(_create_row(COMPANY, "Facts & Beliefs", _fact_row()))
        self.assertAllowed(_create_row(COMPANY, "Facts & Beliefs", _fact_row(Kind="Hunch")))
        self.assertDenied(_create_row(COMPANY, "Facts & Beliefs", _fact_row(Kind="Guess")), "closed-select")

    def test_a_new_one_says_where_it_comes_from(self):
        """« Hosting costs 52 EUR a month » with no source is a value nobody can check. Its source, its meeting, an event, or a line of its text."""
        for kind in ("Fact", "Take", "Bet", "Hunch"):
            with self.subTest(kind):
                verdict = _create_row(COMPANY, "Facts & Beliefs", _fact_row(Kind=kind, **{"Evidence sources": None}))
                self.assertDenied(verdict, "source-missing")
                self.assertIn("set Evidence sources or Evidence meeting or Evidence, or end its text with a line \"Source:", verdict.reason)
        for held in ("Evidence sources", "Evidence meeting", "Evidence"):
            self.assertAllowed(_create_row(COMPANY, "Facts & Beliefs", _fact_row(**dict({"Evidence sources": None}, **{held: [new_id("de02")]}))))
        bare = _fact_row(**{"Evidence sources": None})
        self.assertAllowed(_create_row(COMPANY, "Facts & Beliefs", bare, content="Source: the invoice of 02-12-2026, given here"))
        self.assertAllowed(_create_row(COMPANY, "Facts & Beliefs", bare, content="Vu sur place.\n\nSource : la facture du 02-12-2026, donnée ici"))  # as French sets a colon
        self.assertAllowed(_create_row(COMPANY, "Memory", _timeline_row(**{"Evidence sources": None}), content="Source\u00a0: l'appel du 14-12-2026"))
        self.assertDenied(_create_row(COMPANY, "Facts & Beliefs", bare, content="Source: unknown"), "source-missing")
        personal = dict({k: v for k, v in bare.items() if k not in ("Access", "Sensitive", "Projects")}, Dossiers=[DOSSIER])
        self.assertDenied(_create_row(PERSONAL, "Facts & Beliefs", personal), "source-missing")
        self.assertAllowed(_create_row(PERSONAL, "Facts & Beliefs", dict(personal, **{"Evidence sources": [SOURCE]})))
        self.assertNotIn("source-missing", _create_row(COMPANY, "Facts & Beliefs", bare, context=dict(IMPORT)).checks)

    def test_a_workspace_not_rebuilt_is_asked_for_what_it_has(self):
        """Before packs 3.1.0 a fact cites the timeline row that follows it, and has no other relation to its source."""
        older = bindings(company=company_binding(pack_version="3.0.12"))
        verdict = _create_row(COMPANY, "Facts & Beliefs", _fact_row(**{"Evidence sources": None}), all_bindings=older)
        self.assertDenied(verdict, "source-missing")
        self.assertIn("set Evidence, or end its text", verdict.reason)
        self.assertAllowed(_create_row(COMPANY, "Facts & Beliefs", _fact_row(Evidence=[new_id("de02")], **{"Evidence sources": None}), all_bindings=older))

    def test_superseded_only_with_its_pair(self):
        state = _fact_row()
        verdict = call(COMPANY, "notion-update-page", _props(Status="Superseded"), _known("Facts & Beliefs", state))
        self.assertDenied(verdict, "write-rule")
        self.assertIn("superseding pair", verdict.reason)
        newer = new_id("fa11")
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(**{"Status": "Superseded", "Superseded by": [newer],
                                                                         "date:Valid to:start": "2026-12-16"}), _known("Facts & Beliefs", state)))
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Status="Superseded"),
                                _known("Facts & Beliefs", dict(state, **{"Superseded by": [newer]}))))
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Status="Superseded"),
                                dict(_known("Facts & Beliefs", state), superseded_by={ROW: [newer]})))  # a row this session wrote

    def test_retracted_and_nothing_else(self):
        state = _fact_row()
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Status="Retracted"), _known("Facts & Beliefs", state)))
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Status="Active"), _known("Facts & Beliefs", _fact_row(Status="Superseded"))), "write-rule")
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Statement="The day rate is 700 EUR."), _known("Facts & Beliefs", state)), "write-rule")
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Kind="Bet"), _known("Facts & Beliefs", state)), "write-rule")
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(**{"Compiled?": True}), _known("Facts & Beliefs", state)))

    def test_a_status_change_needs_the_row_read(self):
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Status="Superseded"), _known("Facts & Beliefs", {}, complete=False)), "unseen-row")
        self.assertDenied(update(COMPANY, {"Status": "Superseded"}), "unseen-row")  # unread: it could be a fact or a decision


class TestV3DecisionsRegister(Base):
    """An Accepted decision is not rewritten; a new decision supersedes it."""

    def test_a_new_one_is_accepted_or_waits(self):
        """With no Status it reads as an imported row nobody reviewed, and no view asks anyone to settle it."""
        for connection, row in ((COMPANY, _decision_row()), (PERSONAL, dict({k: v for k, v in _decision_row().items() if k not in ("Access", "Sensitive", "Projects")},
                                                                            Dossiers=[PROJECT]))):
            for status in (None, "Superseded", "Rejected"):
                with self.subTest(connection, status=status):
                    verdict = _create_row(connection, "Decisions", {k: v for k, v in dict(row, Status=status).items() if v is not None})
                    self.assertDenied(verdict, "write-rule")
                    for words in ("Status Accepted or Proposed", "a refusal is itself a decision", "created first"):
                        self.assertIn(words, verdict.reason)
            for status in ("Accepted", "Proposed"):
                self.assertAllowed(_create_row(connection, "Decisions", dict(row, Status=status)))
        self.assertNotIn("write-rule", _create_row(COMPANY, "Decisions", _decision_row(Status=None, **{"Imported status": "Active"}), context=dict(IMPORT)).checks)
        older = bindings(company=company_binding(pack_version="3.0.5"))
        row = _decision_row(Evidence=[new_id("de02")], **{"Evidence sources": None})
        self.assertDenied(_create_row(COMPANY, "Decisions", dict(row, Status="Rejected"), all_bindings=older), "write-rule")
        self.assertAllowed(_create_row(COMPANY, "Decisions", row, all_bindings=older))

    def test_an_accepted_decision_is_kept(self):
        state = _decision_row()
        for write in ({"Title": "Invoices go out on the fifth."}, {"Scope": "The whole company"}, {"date:Date:start": "2026-12-01"}):
            with self.subTest(write):
                self.assertDenied(call(COMPANY, "notion-update-page", _props(**write), _known("Decisions", state)), "write-rule")
        self.assertDenied(call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "replace_content", "new_str": "x"},
                               _known("Decisions", state)), "write-rule")
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Status="Rejected"), _known("Decisions", state)), "write-rule")

    def test_superseded_by_a_new_one(self):
        state = _decision_row()
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Status="Superseded"), _known("Decisions", state)), "write-rule")
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(**{"Status": "Superseded", "Superseded by": [new_id("dec1")]}),
                                _known("Decisions", state)))
        self.assertAllowed(_create_row(COMPANY, "Decisions", _decision_row(Supersedes=[ROW])))

    def test_proposed_and_imported_decisions_move_on(self):
        verdict = call(COMPANY, "notion-update-page", _props(Status="Accepted"), _known("Decisions", _decision_row(Status="Proposed")))
        self.assertEqual((verdict.outcome, verdict.checks), (ASK, {"decision-accepted"}), verdict.reason)
        self.assertIn("goes to Accepted (Scope This entity)", verdict.reason)
        for status in ("Rejected", "Proposed"):
            self.assertAllowed(call(COMPANY, "notion-update-page", _props(Status=status), _known("Decisions", _decision_row(Status="Proposed"))))
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Title="Reworded"), _known("Decisions", _decision_row(Status="Proposed"))))
        imported = _decision_row(Status=None, **{"Imported status": "Active", "Decided by": None, "Evidence sources": None})  # a person's review of what was held
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Status="Accepted"), _known("Decisions", imported)))
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Title="x"), _known("Decisions", {"Title": "y"}, complete=False)), "unseen-row")

    def test_the_widest_scope_waits_for_the_person(self):
        """Packs 3.0.2: as on the archive (TestWideScope), a decision recorded for the whole company, or the whole
        workspace, is confirmed by the person present: created so, or a Proposed one widened so; a narrower
        Scope passes; an Accepted decision is still kept as written, whatever its Scope."""
        verdict = _create_row(COMPANY, "Decisions", _decision_row(Scope="The whole company"))
        self.assertEqual(verdict.outcome, ASK, verdict.reason)
        self.assertIn("wide-scope", verdict.checks)
        self.assertIn("Confirm only if the person who took it said, in those words, that it holds for the whole company", verdict.reason)
        self.assertAllowed(_create_row(COMPANY, "Decisions", _decision_row(Scope="This entity")))
        self.assertAllowed(_create_row(COMPANY, "Decisions", _decision_row(Scope="This question", Status="Proposed")))
        personal = {k: v for k, v in _decision_row(Scope="The whole workspace").items() if k not in ("Access", "Sensitive", "Projects")}
        personal["Dossiers"] = [PROJECT]
        verdict = _create_row(PERSONAL, "Decisions", personal)
        self.assertEqual(verdict.outcome, ASK, verdict.reason)
        # A Proposed one waits for the person anyway: its reach is asked with it, once, when it is accepted.
        self.assertAllowed(_create_row(COMPANY, "Decisions", _decision_row(Scope="The whole company", Status="Proposed")))
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Scope="The whole company"), _known("Decisions", _decision_row(Status="Proposed"))))
        verdict = call(COMPANY, "notion-update-page", _props(Status="Accepted"), _known("Decisions", _decision_row(Status="Proposed", Scope="The whole company")))
        self.assertEqual(verdict.outcome, ASK, verdict.reason)
        self.assertIn("(Scope The whole company)", verdict.reason)
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Title="Reworded"),
                                _known("Decisions", _decision_row(Status="Proposed", Scope="The whole company"))))
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Scope="The whole company"), _known("Decisions", _decision_row())), "write-rule")

    def test_a_restore_on_an_accepted_decision_and_not_on_a_proposed_one(self):
        def target(status):
            return {"markers": ["write"], "targets": {checks.normalize_id(ROW): {"database": "Decisions", "properties": _decision_row(Status=status), "complete": True}}}
        self.assertDenied(call(COMPANY, "notion-restore-version", {"page": ROW, "version": "v"}, target("Accepted")), "entity-target")
        self.assertAllowed(call(COMPANY, "notion-restore-version", {"page": ROW, "version": "v"}, target("Proposed")))


class TestADateInTheCompiledTruth(Base):
    def test_a_line_that_starts_with_a_date_is_text(self):
        """Notion's present Markdown writes a date mention ``<date start="…" />``: read as a block, it ended the text there, and an edit that changed
        that line was refused as one that removes a block."""
        text = "The shop is live.\n<date start=\"2026-12-14\" /> is the day it opened.\nInes runs it."
        page = "## Compiled truth\n%s\n<callout icon=\"📝\">\nLog\n</callout>\n" % text
        self.assertEqual(checks.compiled_truth_text(page), text)


class TestWhatIsPutRight(Base):
    """reference/corrections.md: what was recorded wrongly, or for a day to come that moves. The guard takes each gesture it names."""

    def sent(self, database, state, successor=None, **write):
        context = _known(database, state)
        if successor:  # a row this session wrote names this one in its Supersedes
            context["superseded_by"] = {ROW.replace("-", ""): [successor]}
            context["row"] = lambda ident: {"database": database, "properties": {"Status": "Accepted", "Title": "The new one.", "Owner": [OWNER]}}
        return call(COMPANY, "notion-update-page", _props(**write), context)

    def test_a_fact_whose_day_to_come_was_wrong(self):
        coming = _fact_row(Statement="The rent is 1,010 EUR.", **{"date:Valid from:start": None, "Valid from": "2099-03-01"})
        self.assertAllowed(self.sent("Facts & Beliefs", coming, Status="Retracted"))
        today = _fact_row(Statement="The rent is 950 EUR.", **{"Valid to": "2099-02-28"})
        self.assertAllowed(self.sent("Facts & Beliefs", today, **{"date:Valid to:start": "2099-03-31"}))

    def test_the_day_of_a_withdrawn_value_is_not_given(self):
        """Two rows name the present value in their Supersedes, the first since Retracted: the refusal gives the day of the one that follows."""
        wrong, right = new_id("fa21"), new_id("fa22")
        context = _known("Facts & Beliefs", _fact_row(Statement="The rent is 950 EUR."))
        context["superseded_by"] = {ROW.replace("-", ""): [wrong, right]}
        rows = {wrong: ("Retracted", "2099-03-01"), right: ("Active", "2099-04-01")}
        context["row"] = lambda ident: {"database": "Facts & Beliefs", "properties": dict(zip(("Status", "Valid from"), next(v for k, v in rows.items() if checks.normalize_id(k) == checks.normalize_id(ident))))}
        verdict = call(COMPANY, "notion-update-page", _props(Status="Superseded"), context)
        self.assertDenied(verdict, "write-rule")
        self.assertIn("the day before 2099-04-01", verdict.reason)

    def test_a_decision_recorded_wrongly_or_whose_day_moves(self):
        row = _decision_row(Owner=[OWNER])
        self.assertDenied(self.sent("Decisions", row, Status="Superseded"), "write-rule")  # the right one is written first
        self.assertAllowed(self.sent("Decisions", row, successor=new_id("dd01"), Status="Superseded"))
        self.assertAllowed(self.sent("Decisions", dict(row, **{"Valid until": "2099-02-28"}), successor=new_id("dd01"), **{"date:Valid until:start": "2099-03-31"}))


class TestDecisionAccountable(Base):
    """A decision becomes Accepted with who took it and its evidence, whatever the row held before; a Proposed one waits for
    them. A workspace whose pack had no such property yet is not held to it."""

    def test_no_accepted_decision_without_who_took_it_or_its_evidence(self):
        for database, connection, row in (("Decisions", COMPANY, _decision_row()), ("Decisions", PERSONAL, dict(
                {k: v for k, v in _decision_row().items() if k not in ("Access", "Sensitive", "Projects")}, Dossiers=[PROJECT]))):
            self.assertAllowed(_create_row(connection, database, row))
            for missing in ("Decided by", "Evidence sources"):
                with self.subTest(connection=connection, missing=missing):
                    short = {k: v for k, v in row.items() if k != missing}
                    verdict = _create_row(connection, database, short)
                    self.assertDenied(verdict, "decision-record")
                    self.assertIn("without its %s" % ("evidence" if missing == "Evidence sources" else missing), verdict.reason)
                    self.assertIn("write it Proposed", verdict.reason)
                    self.assertAllowed(_create_row(connection, database, dict(short, Status="Proposed")))
                    waiting = dict(short, Status="Proposed")
                    self.assertDenied(call(connection, "notion-update-page", _props(Status="Accepted"), _known("Decisions", waiting)), "decision-record")
                    filled = call(connection, "notion-update-page", _props(**{"Status": "Accepted", missing: [new_id("de09")]}), _known("Decisions", waiting))
                    self.assertEqual(filled.checks, {"decision-accepted"}, filled.reason)

    def test_the_refusals_say_how_the_person_gets_their_page(self):
        """Without it, a session stopped there and left Proposed a decision the person had just stated: 6 runs of 6."""
        verdict = _create_row(PERSONAL, "Decisions", dict({k: v for k, v in _decision_row().items() if k not in ("Access", "Sensitive", "Projects", "Decided by")}, Dossiers=[PROJECT]))
        self.assertIn("gets one first", verdict.reason)
        verdict = _create_row(PERSONAL, "People", {"Name": "Ada Example", "Status": "Active", "Written by": "Agent"})
        self.assertDenied(verdict, "required")
        self.assertIn("needs Relationship: one of « Family », « Friend »", verdict.reason)

    def test_what_the_session_did_not_read_of_the_row_is_not_called_missing(self):
        verdict = call(COMPANY, "notion-update-page", _props(Status="Accepted"), _known("Decisions", {"Status": "Proposed", "Evidence meeting": [new_id("de02")]}, complete=False))
        self.assertDenied(verdict, "unseen-row")
        self.assertIn("the present Decided by and Scope and Why of", verdict.reason)

    def test_an_older_workspace_is_asked_only_what_it_has(self):
        older = bindings(company=company_binding(pack_version="3.0.5"))
        row = _decision_row(Evidence=[new_id("de02")], **{"Evidence sources": None})
        self.assertAllowed(_create_row(COMPANY, "Decisions", dict(row, **{"Decided by": []}), all_bindings=older))
        verdict = _create_row(COMPANY, "Decisions", dict(row, Evidence=[]), all_bindings=older)
        self.assertDenied(verdict, "decision-record")
        self.assertIn("Its evidence is Evidence, the Timeline / Evidence row", verdict.reason)

    def test_any_of_the_three_says_where_it_comes_from(self):
        for evidence in ("Evidence sources", "Evidence meeting", "Evidence"):  # its source, its meeting, or an event that matters by itself
            row = _decision_row(**dict({"Evidence sources": None}, **{evidence: [new_id("de02")]}))
            self.assertAllowed(_create_row(COMPANY, "Decisions", row))

    def test_an_accepted_one_is_ticked_once_the_page_says_it(self):
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(**{"Compiled?": True}), _known("Decisions", _decision_row())))
        self.assertDenied(call(COMPANY, "notion-update-page", _props(**{"date:Valid until:start": "2027-01-31"}), _known("Decisions", _decision_row())), "write-rule")


class TestDecisionScopedWithItsWhy(Base):
    """A decision is scoped when it is captured and carries its why. A Decisions row a
    session writes is refused with no Scope or no Why (a placeholder is none), with the fix and who acts; an imported row is not
    held to it; a workspace built with a pack before 3.0.5 has no « Why » yet, so only its Scope is asked."""

    def test_no_scope_or_no_why_is_refused_with_the_fix(self):
        for missing in ("Scope", "Why"):
            with self.subTest(missing):
                verdict = _create_row(COMPANY, "Decisions", _decision_row(**{missing: None}))
                self.assertDenied(verdict, "decision-scope")
                self.assertIn("needs its %s" % missing, verdict.reason)
                self.assertIn("Who acts: the agent, now; the person, when the reach was not said", verdict.reason)
                self.assertIn("ask in one short question (this time, for this entity, or as a rule)", verdict.reason)
                self.assertIn("« The whole company » only on the person's own words", verdict.reason)
        verdict = _create_row(COMPANY, "Decisions", _decision_row(Scope=None, Why=None))
        self.assertIn("needs its Scope and its Why", verdict.reason)

    def test_a_placeholder_why_is_no_why(self):
        for value in ("n/a", "  ", "TBD"):
            with self.subTest(value):
                self.assertDenied(_create_row(COMPANY, "Decisions", _decision_row(Why=value)), "decision-scope")

    def test_a_decision_given_without_a_reason_is_recorded_saying_so(self):
        """Nobody is made to invent one, and the decision is not left out for want of it."""
        for value in ("none", "unknown"):
            verdict = _create_row(COMPANY, "Decisions", _decision_row(Why=value))
            self.assertDenied(verdict, "decision-scope")
            self.assertIn("with no reason given, it says that none was, with the circumstances known, and the row is written all the same", verdict.reason)
        self.assertAllowed(_create_row(COMPANY, "Decisions", _decision_row(Why="No reason was given. Said while going through the order of 12 June, for that order only.")))

    def test_a_scoped_row_with_its_why_passes(self):
        self.assertAllowed(_create_row(COMPANY, "Decisions", _decision_row(Scope="This question", Status="Proposed")))

    def test_the_personal_pack_names_its_own_widest_scope(self):
        personal = {k: v for k, v in _decision_row(Why=None).items() if k not in ("Access", "Sensitive", "Projects")}
        personal["Dossiers"] = [PROJECT]
        verdict = _create_row(PERSONAL, "Decisions", personal)
        self.assertDenied(verdict, "decision-scope")
        self.assertIn("« The whole workspace » only on the person's own words", verdict.reason)

    def test_an_import_is_not_held_to_it(self):
        row = _decision_row(Scope=None, Why=None, Status=None, **{"Imported status": "Active"})
        self.assertNotIn("decision-scope", _create_row(COMPANY, "Decisions", row, context=dict(IMPORT)).checks)

    def test_a_workspace_built_before_3_0_5_is_asked_its_scope_only(self):
        older = bindings(company=company_binding(pack_version="3.0.4"))
        self.assertAllowed(_create_row(COMPANY, "Decisions", _decision_row(Why=None, Evidence=[new_id("de02")]), all_bindings=older))
        self.assertDenied(_create_row(COMPANY, "Decisions", _decision_row(Scope=None, Why=None), all_bindings=older), "decision-scope")
        newer = bindings(company=company_binding(pack_version="3.0.5"))
        self.assertDenied(_create_row(COMPANY, "Decisions", _decision_row(Why=None), all_bindings=newer), "decision-scope")

    def test_a_proposed_decision_is_not_accepted_without_them(self):
        """A row a person or an earlier tool left Proposed with neither was put to the person, and became Accepted on their yes."""
        for missing in ("Scope", "Why"):
            with self.subTest(missing):
                waiting = _decision_row(Status="Proposed", **{missing: None})
                verdict = call(COMPANY, "notion-update-page", _props(Status="Accepted"), _known("Decisions", waiting))
                self.assertDenied(verdict, "decision-scope")
                self.assertIn("needs its %s" % missing, verdict.reason)
                filled = {"Scope": "This entity", "Why": "Asked by the client on 14-12-2026; it holds for this client alone."}[missing]
                verdict = call(COMPANY, "notion-update-page", _props(**{"Status": "Accepted", missing: filled}), _known("Decisions", waiting))
                self.assertEqual((verdict.outcome, verdict.checks), (ASK, {"decision-accepted"}), verdict.reason)
        unread = call(COMPANY, "notion-update-page", _props(Status="Accepted"), _known("Decisions", {k: v for k, v in _decision_row(Status="Proposed").items() if k != "Why"}, complete=False))
        self.assertDenied(unread, "unseen-row")

    def test_an_update_of_a_proposed_decision_is_not_a_create(self):
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Title="Reworded"), _known("Decisions", _decision_row(Status="Proposed", Why=None))))


class TestTheVideoModule(Base):
    """Packs 3.0.6: a video project (Kind Vidéo) and a Générations row are written only where the video module is on."""

    def test_kind_video_and_a_generation_wait_for_the_module(self):
        on = bindings(company=company_binding(modules=["crm", "content", "wiki", "video"]))
        self.assertDenied(_create_row(COMPANY, "Projects", project(Kind="Vidéo")), "module-off")
        self.assertAllowed(_create_row(COMPANY, "Projects", project(Kind="Vidéo"), all_bindings=on))
        generation = {"Title": "Plan 3, essai Kling", "Verdict": "À revoir", "Written by": "Agent", "Access": [COMPANY_GROUP], "Sensitive": "None",
                      "Project": [PROJECT], "Tool": "Kling", "Cost credits": 12}
        self.assertAllowed(_create_row(COMPANY, "Générations", generation, all_bindings=on))
        self.assertDenied(_create_row(COMPANY, "Générations", dict(generation, Verdict="Bof"), all_bindings=on), "closed-select")

    def test_an_unread_row_written_with_a_module_off_property_is_still_refused(self):
        """A database of a module that is off is no candidate for an unread row (3.0.6), and such a write is refused all the same."""
        self.assertDenied(update(COMPANY, {"Verdict": "Retenue"}), "module-off")
        self.assertDenied(update(COMPANY, {"Étape": "Brief"}), "module-off")
        self.assertDenied(update(COMPANY, {"Stage": "Won"}, all_bindings=bindings(company=company_binding(modules=["content", "wiki"]))), "module-off")


class TestDocuments(Base):
    """A document says how finished its text is: a session enters it Draft or To validate, a person agrees to it, and an agent's
    change to a text a person agreed to, or that went out, comes back to them. The table of what was sent takes its lines freely."""

    TEXT = "## Scope\n\nThree visits, then a report."
    SENT = "## Versions sent\n\n| Version | Date | To | File | Answer |\n|---|---|---|---|---|"

    def row(self, **over):
        return _v3_record(**dict({"Title": "Estimate, bakery website", "Kind": "Estimate", "Status": "To validate"}, **over))

    def known(self, status, **over):
        return _known("Documents", self.row(Status=status, **over))

    def edit(self, status, *pairs, **over):
        updates = [{"old_str": old, "new_str": new} for old, new in pairs or [("Three visits", "Four visits")]]
        return call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_content", "content_updates": updates}, self.known(status, **over))

    def change(self, status, **write):
        return call(COMPANY, "notion-update-page", _props(**write), self.known(status))

    def test_it_enters_draft_or_to_validate(self):
        personal = {k: v for k, v in self.row().items() if k not in ("Access", "Sensitive", "Projects")}
        self.assertAllowed(_create_row(PERSONAL, "Documents", dict(personal, Dossiers=[PROJECT]), content=self.TEXT))
        for status in ("Draft", "To validate"):
            self.assertAllowed(_create_row(COMPANY, "Documents", self.row(Status=status), content=self.TEXT))
        for status in ("Validated", "Sent", "Archived"):
            with self.subTest(status):
                verdict = _create_row(COMPANY, "Documents", self.row(Status=status), content=self.TEXT)
                self.assertDenied(verdict, "write-rule")
                self.assertIn("a document enters as Draft (being written) or To validate", verdict.reason)
                self.assertNotIn("write-rule", _create_row(COMPANY, "Documents", self.row(Status=status), context={"run": "import"}).checks)

    def test_it_says_what_it_is_and_what_it_is_about(self):
        for missing in ("Kind", "Status", "Title"):
            with self.subTest(missing):
                self.assertDenied(_create_row(COMPANY, "Documents", self.row(**{missing: None})), "required")
        self.assertDenied(_create_row(COMPANY, "Documents", self.row(Projects=None)), "required")

    def test_a_person_validates_it(self):
        verdict = self.change("To validate", Status="Validated")
        self.assertEqual((verdict.outcome, verdict.checks), (ASK, {"document-validated"}), verdict.reason)
        for words in ("« Estimate, bakery website » https://app.notion.com/p/%s becomes Validated" % checks.normalize_id(ROW),
                      "with no one there it stays To validate, and the last message gives its link"):
            self.assertIn(words, verdict.reason)
        self.assertAllowed(self.change("Validated", Status="Validated"))
        self.assertAllowed(self.change("Validated", Status="Sent"))
        self.assertDenied(update(COMPANY, {"Status": "Validated"}), "unseen-row")

    def test_sent_comes_after_validated(self):
        """A draft marked Sent said that a person had agreed to a text nobody had read."""
        for status in ("Draft", "To validate", "Archived"):
            with self.subTest(status):
                verdict = self.change(status, Status="Sent")
                self.assertDenied(verdict, "write-rule")
                for words in ("from %s" % status, "Sent comes after Validated", "Status Validated first, which the guard puts to the person present", "« Versions sent »"):
                    self.assertIn(words, verdict.reason)
        for status in ("Validated", "Sent"):
            self.assertAllowed(self.change(status, Status="Sent"))
        for unread in (update(COMPANY, {"Status": "Sent"}), call(COMPANY, "notion-update-page", _props(Status="Sent"), _known("Documents", {"Title": "x"}, complete=False))):
            self.assertDenied(unread, "unseen-row")
        personal = {k: v for k, v in self.row(Status="Draft").items() if k not in ("Access", "Sensitive", "Projects")}
        self.assertDenied(call(PERSONAL, "notion-update-page", _props(Status="Sent"), _known("Documents", personal)), "write-rule")
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(Status="Sent"), dict(self.known("Draft"), run="import")))

    def test_a_text_a_person_agreed_to_comes_back_to_them_when_it_changes(self):
        for status in ("Validated", "Sent"):
            with self.subTest(status):
                verdict = self.edit(status)
                self.assertDenied(verdict, "write-rule")
                self.assertIn("its Status to To validate first (update_properties), then the same change again", verdict.reason)
                self.assertAllowed(self.change(status, Status="To validate"))
        for status in ("Draft", "To validate"):
            self.assertAllowed(self.edit(status))
        self.assertDenied(call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "replace_content", "new_str": "Nothing."}, self.known("Validated")), "write-rule")

    def test_a_line_of_what_was_sent_changes_no_status(self):
        line = "\n| 2 | 2026-12-14 | Nadia | https://files.example.com/estimate-2.pdf | |"
        for status in ("Validated", "Sent"):
            self.assertAllowed(self.edit(status, (self.SENT, self.SENT + line)))
            self.assertAllowed(call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "insert_content", "content": self.SENT + line}, self.known(status)))
            self.assertDenied(self.edit(status, (self.SENT, self.SENT + line), ("Three visits", "Four visits")), "write-rule")
            amended = self.SENT + line + "\n\n## Scope, amended\n\nTen visits, 9,000 EUR."
            self.assertDenied(self.edit(status, (self.SENT, amended)), "write-rule")  # under the table, a text nobody agreed to
            self.assertDenied(call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "insert_content", "content": amended}, self.known(status)), "write-rule")

    def test_the_table_as_a_fetch_gives_it_takes_its_line_and_nothing_else(self):
        table = '## Versions sent\n<table header-row="true">\n<tr>\n<td>Version</td>\n</tr>\n%s</table>\nVersion 1: 7,900 EUR.'
        self.assertAllowed(self.edit("Sent", (table % "", table % "<tr>\n<td>2</td>\n</tr>\n")))
        self.assertDenied(self.edit("Sent", (table % "", (table % "").replace("7,900", "9,000"))), "write-rule")

    def test_its_file_is_its_text(self):
        """A presentation or a video is its File: another one on a Validated row is another document than the one agreed to."""
        old, new = "https://files.example.com/deck-1.pptx", "https://files.example.com/deck-2.pptx"
        for status in ("Validated", "Sent"):
            with self.subTest(status):
                change = lambda **write: call(COMPANY, "notion-update-page", _props(**write), self.known(status, File=old))  # noqa: E731,B023
                verdict = change(File=new)
                self.assertDenied(verdict, "write-rule")
                self.assertIn("its Status to To validate", verdict.reason)
                self.assertAllowed(change(File=new, Status="To validate"))
                self.assertAllowed(change(File=old, Recipient="Nadia"))
        self.assertAllowed(call(COMPANY, "notion-update-page", _props(File=new), self.known("Draft", File=old)))

    def test_a_persons_own_document_is_proposed_a_change(self):
        verdict = self.edit("Draft", **{"Written by": "Person"})
        self.assertDenied(verdict, "own-page")
        self.assertIn("notion-create-suggested-edit", verdict.reason)
        renamed = call(COMPANY, "notion-update-page", _props(Title="Another title"), self.known("Draft", **{"Written by": "Person"}))
        self.assertDenied(renamed, "own-page")
        suggestion = {"page_id": ROW, "property_name": "Title", "old_text": "bakery", "new_text": "shop"}
        for status in ("Draft", "Validated"):
            self.assertAllowed(call(COMPANY, "notion-create-suggested-edit", suggestion, self.known(status, **{"Written by": "Person"})))

    def test_a_tool_that_asks_nothing_does_not_undo_a_validation(self):
        """What was sent is kept as what was agreed to: the Trash, an older version and a move ask nobody."""
        for tool, sent in (("notion-restore-version", {"page": ROW, "version": "v"}), ("notion-delete-pages", {"page_ids": [ROW]}),
                           ("notion-move-pages", {"page_or_database_ids": [ROW], "new_parent": {"page_id": fixtures.COMPANY_PROJECT_ROW}})):
            target = lambda status: call(COMPANY, tool, sent, {"markers": ["write"], "targets": {ROW: self.known(status)["pages"][ROW]}})  # noqa: E731,B023
            for status in ("Validated", "Sent"):
                with self.subTest(tool, status=status):
                    verdict = target(status)
                    self.assertDenied(verdict, "entity-target")
                    self.assertIn("validated or that was sent", verdict.reason)
            self.assertAllowed(target("Draft"))


class TestAgentMemoryIsClosed(Base):
    """Packs 3.1.0: the base of agents' lessons takes no row; the rows a workspace built before still holds stay readable."""

    def test_no_session_writes_there(self):
        older = company_binding()
        older["databases"]["Agent Memory"] = {"data_source_id": new_id("a6e7"), "database_id": new_id("a6e8")}
        every = bindings(company=older)
        source = {"data_source_id": older["databases"]["Agent Memory"]["data_source_id"]}
        verdict = call(COMPANY, "notion-create-pages", {"parent": source, "pages": [{"properties": {"Observation": "Dates"}, "content": "Say the year."}]}, all_bindings=every)
        self.assertDenied(verdict, "emptied-database")
        for words in ("Agent Memory is closed", "its rows stay readable", "Decisions", "repository"):
            self.assertIn(words, verdict.reason)


class TestV3CompiledTruth(Base):
    """An entity page's compiled truth stays under 2,048 bytes of text, UTF-8; a hub not relabelled yet is
    read under « ① Current state »."""

    def entity(self, text_or_updates, known_text=None, heading="## Compiled truth"):
        known = {"database": "Projects", "properties": project(), "complete": True}
        if known_text is not None:
            known["compiled_truth"] = known_text
        updates = text_or_updates if isinstance(text_or_updates, list) else [
            {"old_str": "%s\nOld text." % heading, "new_str": "%s\n%s" % (heading, text_or_updates)}]
        return call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_content", "content_updates": updates},
                    {"pages": {ROW: known}})

    def test_a_link_counts_for_its_words(self):
        """Each value links the row it comes from: the cap holds what a reader sees, not the addresses."""
        link = "[5,400 EUR](https://app.notion.com/p/%s)" % ("a" * 32)
        self.assertEqual(checks.compiled_truth_bytes("The price is %s." % link), len("The price is [5,400 EUR]."))
        self.assertAllowed(self.entity("a" * 2000 + " " + link))
        self.assertDenied(self.entity("a" * 2040 + " " + link), "compiled-truth-size")

    def test_the_cap_in_bytes(self):
        self.assertAllowed(self.entity("a" * 2048))
        verdict = self.entity("a" * 2049)
        self.assertDenied(verdict, "compiled-truth-size")
        self.assertIn("2049 bytes", verdict.reason)
        self.assertDenied(self.entity("é" * 1100), "compiled-truth-size")  # 1,100 characters, 2,200 bytes
        self.assertAllowed(self.entity("a" * 2000 + "\n## Next heading\n" + "b" * 3000))  # the section ends at the next heading

    def test_a_hub_not_relabelled_yet(self):
        self.assertDenied(self.entity("a" * 2100, heading="## ① Current state"), "compiled-truth-size")

    def test_an_edit_inside_the_section_from_what_was_read(self):
        read = "The project is live. " + "x" * 1990
        self.assertAllowed(self.entity([{"old_str": "The project is live.", "new_str": "The project is paused."}], known_text=read))
        self.assertDenied(self.entity([{"old_str": "The project is live.", "new_str": "The project is paused. " + "y" * 200}], known_text=read),
                          "compiled-truth-size")

    def test_a_new_entity_page(self):
        body = "## Compiled truth\n%s\n## ③ Related" % ("z" * 2500)
        self.assertDenied(_create_row(COMPANY, "Projects", project(), content=body), "compiled-truth-size")
        self.assertAllowed(_create_row(COMPANY, "Projects", project(), content="## Compiled truth\nShort.\n"))

    def test_the_measure(self):
        md = "# Title\n## Compiled truth\nLine one.\n<database url=\"x\">view</database>\nafter the view\n## Next"
        self.assertEqual(checks.compiled_truth_text(md), "Line one.")
        self.assertEqual(checks.compiled_truth_bytes("é"), 2)
        self.assertIsNone(checks.compiled_truth_text("## Other\ntext"))


class TestV3EmptiedDatabases(Base):
    """Products and Tools are emptied into Concepts; a session's row there is refused by name, the import still lands."""

    def test_products_and_tools(self):
        for name, kind in (("Products", "Offer"), ("Tools", "Tool")):
            with self.subTest(name):
                verdict = _create_row(COMPANY, name, {"Name": "A thing"})
                self.assertDenied(verdict, "emptied-database")
                self.assertIn("Concepts, Kind %s" % kind, verdict.reason)
                self.assertAllowed(_create_row(COMPANY, name, {"Name": "A thing"}, context=IMPORT))
        self.assertDenied(call(COMPANY, "notion-update-page", _props(Name="x"), _known("Products", {"Name": "y"})), "emptied-database")


class TestV3TemplateBlocks(Base):
    """The Log evidence button, its line and the views follow the compiled truth's text and are the template's, made
    in the app; an edit of an entity page whose old text holds one that its new text drops is refused."""

    def edit(self, old, new):
        return call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_content", "content_updates": [{"old_str": old, "new_str": new}]},
                    {"pages": {ROW: {"database": "Projects", "properties": project(), "complete": True}}})

    def test_the_text_alone_is_rewritten(self):
        line = PACKS["company"]["hub_template"]["evidence_line"]
        self.assertAllowed(self.edit("## Compiled truth\nOld text.", "## Compiled truth\nNew text."))
        self.assertDenied(self.edit("## Compiled truth\nOld text.\n%s" % line, "## Compiled truth\nNew text."), "template-block")
        self.assertDenied(self.edit("## Compiled truth\nOld text.\n<database url=\"view://x\">Timeline</database>", "## Compiled truth\nNew."), "template-block")
        self.assertAllowed(self.edit("Old <mention-page url=\"x\">A</mention-page> text.", "New <mention-page url=\"x\">A</mention-page> text."))


# ---------------------------------------------------------------------------------------------
# A bet's resolution, the register's links, and refusals that give their fix.

class TestV3BetResolution(Base):
    """Packs 3.0.4: Facts & Beliefs' Resolved on and Outcome (GBrain's takes resolved and quality) are the only change a bet takes
    when it resolves, beside its Status rules; Confidence and Holder organization are written with the row."""

    def test_a_resolved_bet_takes_its_date_and_outcome(self):
        state = _fact_row(Kind="Bet", Weight=0.6)
        resolved = call(COMPANY, "notion-update-page", _props(**{"date:Resolved on:start": "2026-12-17", "Outcome": "Correct"}), _known("Facts & Beliefs", state))
        self.assertAllowed(resolved)
        for write in ({"Statement": "Another claim."}, {"Weight": 0.9}, {"Kind": "Fact"}):
            with self.subTest(write):
                verdict = call(COMPANY, "notion-update-page", _props(**write), _known("Facts & Beliefs", state))
                self.assertDenied(verdict, "write-rule")
                self.assertIn("Resolved on", verdict.reason)  # the rule's fix names the change a resolved bet takes

    def test_an_outcome_is_dated(self):
        verdict = call(COMPANY, "notion-update-page", _props(Outcome="Incorrect"), _known("Facts & Beliefs", _fact_row(Kind="Bet")))
        self.assertDenied(verdict, "required")
        self.assertIn("Resolved on", verdict.reason)
        self.assertDenied(_create_row(COMPANY, "Facts & Beliefs", _fact_row(Kind="Bet", Outcome="Partial")), "required")

    def test_confidence_and_holder_organization_on_a_new_row(self):
        self.assertAllowed(_create_row(COMPANY, "Facts & Beliefs", _fact_row(Kind="Take", Confidence=0.8, Weight=0.7, **{"Holder organization": [ORG]})))
        self.assertAllowed(_create_row(PERSONAL, "Facts & Beliefs", {"Dossiers": [DOSSIER], "Author": [OWNER], "Written by": "Agent",
                                                                    "Statement": "The lease ends in June.", "Kind": "Fact", "Status": "Active", "Evidence sources": [SOURCE],
                                                                    "Confidence": 1, "date:Valid from:start": "2026-12-14"}))
        self.assertDenied(_create_row(COMPANY, "Facts & Beliefs", _fact_row(Confidence=1.2)), "pack-rule")


class TestV3RegisterLinks(Base):
    """An open row never points to the confidential register; the link lives on the register's side. A
    session's write that sets a relation to the register on a row of any other database is refused with that fix; the import,
    which restored the citations of the register's moves, is not held."""

    CITED = new_id("cf01")

    def test_an_open_row_never_points_to_the_register(self):
        for database, row in (("Memory", _timeline_row()), ("Decisions", _decision_row(Owner=[OWNER]))):
            for prop in ("Confidential meeting", "Confidential report", "Confidential source"):
                with self.subTest((database, prop)):
                    verdict = _create_row(COMPANY, database, dict(row, **{prop: [self.CITED]}))
                    self.assertDenied(verdict, "register-link")
                    self.assertIn("register's side", verdict.reason)
                    self.assertIn("Confidential register", verdict.reason)
        proposed = _decision_row(Status="Proposed", Owner=[OWNER])
        verdict = call(COMPANY, "notion-update-page", _props(**{"Confidential source": [self.CITED]}), _known("Decisions", proposed))
        self.assertDenied(verdict, "register-link")

    def test_the_import_is_not_held_and_a_session_never_empties_a_citation(self):
        row = dict(_timeline_row(), **{"Confidential meeting": [self.CITED]})
        self.assertNotIn("register-link", _create_row(COMPANY, "Memory", row, context=IMPORT).checks)
        self.assertAllowed(_create_row(COMPANY, "Memory", _timeline_row()))
        # An imported decision (no Status: not frozen) keeps the citation the import restored: emptying it is refused too.
        imported = _decision_row(Status=None, **{"Imported status": "Active", "Confidential source": [self.CITED]})
        emptied = call(COMPANY, "notion-update-page", _props(**{"Confidential source": []}), _known("Decisions", imported))
        self.assertDenied(emptied, "register-link")
        self.assertIn("out of the write", emptied.reason)
        self.assertNotIn("empty and", emptied.reason)

    def test_a_register_row_is_written_from_its_own_side(self):
        row = {"Title": "Board meeting", "Kind": "Meeting", "date:Date:start": "2026-12-14", "Access": [OWNER], "Sensitive": "Money and legal"}
        self.assertNotIn("register-link", _create_row(COMPANY, "Confidential register", row).checks)


class TestRefusalsGiveTheirFix(Base):
    """GBrain's operator protocol, a refusal gives its next step and who acts: a refusal says
    what to do, and names the person when a person acts; no internal label reaches a reason."""

    LABEL = re.compile(r"\([A-Z]\d{1,2}\)|\(\d\.\d\)|memory model v\d|design v\d|ticket \d")

    def test_a_module_that_is_off(self):
        no_crm = bindings(company=company_binding(modules=["content", "wiki", "agent-memory"]))
        for verdict in (create(COMPANY, "Deals", deal(), all_bindings=no_crm), create(COMPANY, "Memory", memory(Deals=[new_id("abab")]), all_bindings=no_crm)):
            with self.subTest(verdict.reason[:60]):
                self.assertDenied(verdict, "module-off")
                self.assertIn("/abrain:module crm on", verdict.reason)
                self.assertIn("/abrain:connect", verdict.reason)
                self.assertIn("admin", verdict.reason)

    def test_an_agent_not_enabled_or_out_of_its_scope(self):
        disabled = create(COMPANY, "Memory", memory(), context={"agent_id": AGENT_DISABLED})
        self.assertIn("a person ticks Enabled", disabled.reason)
        self.assertIn("/abrain:connect", disabled.reason)
        outside = create(COMPANY, "Projects", project(), context={"agent_id": AGENT_OK})
        self.assertIn("May write", outside.reason)
        self.assertIn("a person adds", outside.reason)

    def test_the_closed_values_and_the_numbers(self):
        one = create(COMPANY, "Tasks", task(Kind=["Work", "Reminder"]))
        self.assertDenied(one, "closed-select")
        self.assertIn("send one of", one.reason)
        grid = _create_row(COMPANY, "Facts & Beliefs", _fact_row(Weight=0.37))
        self.assertIn("nearest", grid.reason)
        outside = _create_row(COMPANY, "Facts & Beliefs", _fact_row(Weight=1.5))
        self.assertIn("send a value from", outside.reason)

    def test_no_internal_label_in_a_reason(self):
        verdicts = [_create_row(COMPANY, "Products", {"Name": "A thing"}),
                    _create_row(COMPANY, "Facts & Beliefs", _fact_row(**{"Written by": "Person"}))]
        long_truth = "## Compiled truth\n" + "x" * 2100
        verdicts.append(call(COMPANY, "notion-update-page", {"page_id": ROW, "command": "update_content",
                                                             "content_updates": [{"old_str": "## Compiled truth\nOld.", "new_str": long_truth}]},
                             {"pages": {ROW: {"database": "Projects", "properties": project(), "complete": True, "compiled_truth": "Old."}}}))
        for verdict in verdicts:
            with self.subTest(verdict.reason[:60]):
                self.assertEqual(verdict.outcome, DENY, verdict.reason)
                self.assertNotRegex(verdict.reason, self.LABEL)
        for text in (checks.MEMORY_ARCHIVE_REASON, checks.STUB_REPLACE_REASON, checks.UNSEEN_TARGET, checks._DUPLICATE):
            self.assertNotRegex(text, self.LABEL)
            for label in ("④", "history page is its latest"):
                self.assertNotIn(label, text)


class TestHistoryRefusalsTeachTheTimeline(Base):
    """History is Timeline / Evidence rows since packs 3.0.0; an older history page and the ② and ④ blocks stay as they
    are. The guard's refusals on history pages send what happened to a Timeline / Evidence row and teach
    no ④ line, no new history page and no position."""

    LINE = TestHistoryPages.LINE
    TITLE = TestHistoryPages.TITLE
    SUBJECT = TestHistoryPages.SUBJECT

    def history(self, count=10):
        return {"pack_row": False, "outside": IN_NO_WIKI, "history": True, "history_lines": count, "properties": {"title": self.TITLE}}

    def edit(self, known, **tool_input):
        return call(COMPANY, "notion-update-page", dict(tool_input, page_id=ROW), {"pages": {ROW: known}})

    def test_each_refusal_sends_what_happened_to_the_timeline(self):
        refusals = [
            self.edit(self.history(), command="replace_content", new_str=self.LINE),
            self.edit(self.history(), command="update_content", content_updates=[{"old_str": "Signé", "new_str": "Perdu"}]),
            self.edit(self.history(), command="update_properties", properties={"title": "Old lines"}),
            self.edit(self.history(10), command="insert_content", content="A note under the lines.", position={"type": "end"}),
            self.edit(self.history(50), command="insert_content", content=self.LINE, position={"type": "end"}),
            self.edit(self.history(None), command="insert_content", content=self.LINE, position={"type": "end"}),
            call(COMPANY, "notion-create-pages", {"parent": {"type": "page_id", "page_id": ROW}, "pages": [{"properties": {"title": "Notes"}, "content": "x"}]},
                 {"parent_page": self.history()}),
            call(COMPANY, "notion-create-pages", {"parent": {"type": "page_id", "page_id": ROW}, "pages": [{"properties": {"title": "history — Website redesign (2)"}, "content": self.LINE}]},
                 {"parent_page": self.SUBJECT}),
        ]
        for verdict in refusals:
            with self.subTest(verdict.reason[:80]):
                self.assertEqual(verdict.outcome, DENY, verdict.reason)
                self.assertIn("Timeline / Evidence row", verdict.reason)
                for taught in ("④ line", "open the next history page", '{"type": "end"}', "appended with insert_content", "dated ④ line form"):
                    self.assertNotIn(taught, verdict.reason)

    def test_a_dated_line_still_goes_on_an_older_history_page(self):
        self.assertAllowed(self.edit(self.history(10), command="insert_content", content=self.LINE, position={"type": "end"}))
        self.assertAllowed(call(COMPANY, "notion-create-pages", {"parent": {"type": "page_id", "page_id": ROW}, "pages": [{"properties": {"title": self.TITLE}, "content": self.LINE}]},
                                {"parent_page": self.SUBJECT}))


# A second timeline row for one event: refused with its fix.

MEETING = new_id("ee01")
OTHER_SOURCE = new_id("ee02")


def _timeline_create(*pages, connection=COMPANY, context=None):
    """One notion-create-pages call of Timeline / Evidence rows (the bindings key the archive « Memory »), as a session sends it."""
    tool_input = {"parent": {"type": "data_source_id", "data_source_id": ds(connection, "Memory")},
                  "pages": [{"properties": p, "content": c} for p, c in pages]}
    return call(connection, "notion-create-pages", tool_input, context or {})


def _written(properties, page_id=None):
    """A row this session created, as ``session.created_rows`` gives it to the guard."""
    return {"page_id": page_id or new_id("ee03"), "database": "Memory", "properties": as_sent(properties)}


class TestV3OneTimelineRowPerSource(Base):
    """One meeting gives one Timeline row on an entity, for what happened there beside its decisions and its values, which are rows of
    their own registers. Keyed on the source and a shared entity, never on the source alone: two rows of one
    conversation, one on the shop and one on its client, must both pass. Only rows this session created count: a new row may
    cite a meeting an older row already cites."""

    FACT = _timeline_row(**{"Evidence sources": None, "Evidence meeting": [MEETING], "Title": "The client wants the app in the second half of 2027"})
    SECOND = dict(FACT, Title="The client's team visited the shop")
    DECISION = dict(FACT, Action="Decision", Title="Nothing starts before the quote is signed")

    def test_a_second_row_for_the_same_meeting_and_entity_in_one_call_is_refused(self):
        verdict = _timeline_create((self.FACT, "Source: the meeting"), (self.SECOND, "Source: the meeting"))
        self.assertDenied(verdict, "one-row-per-source")
        # Neither row is written yet: the fix is one row holding both.
        for words in ("The client wants the app in the second half of 2027", "all that one source tells of an entity is one Timeline row",
                      "send the call again with one row for that source and entity, its body holding all that happened there",
                      "a decision is a Decisions row", "each cites the source itself", "Who acts"):
            self.assertIn(words, verdict.reason)
        self.assertNotIn("without this row", verdict.reason)  # dropping the second row would drop what it held

    def test_a_second_row_after_one_this_session_wrote_is_refused(self):
        first = new_id("ee04")
        verdict = _timeline_create((self.SECOND, ""), context={"created_rows": [_written(self.FACT, first)]})
        self.assertDenied(verdict, "one-row-per-source")
        self.assertIn(first.replace("-", ""), verdict.reason)  # the row the session wrote, by its link
        for words in ("a decision is a Decisions row", "a value or a belief a Facts & Beliefs row", "Action Correction",
                      "something more that this same source tells is a new row, Action Supersedes, that says it all again and links that row"):
            self.assertIn(words, verdict.reason)
        self.assertAllowed(_timeline_create((dict(self.SECOND, Action="Supersedes"), ""), context={"created_rows": [_written(self.FACT, first)]}))  # as told
        self.assertNotIn("update that row", verdict.reason)  # a Timeline row is never edited: the fix cannot be to update it
        self.assertAllowed(_timeline_create((self.SECOND, "")))  # alone it passes

    def test_in_a_workspace_not_rebuilt_the_fix_is_one_it_can_take(self):
        """There a decision has no source of its own: it cites the timeline row, one for its two decisions of one mail."""
        first = new_id("ee04")
        two = [dict(self.DECISION), dict(self.DECISION, Title="Nothing ships before March")]
        for version in ("3.0.12", "3.0.5"):
            every = bindings(company=company_binding(pack_version=version))
            parent = {"data_source_id": every[COMPANY]["databases"]["Memory"]["data_source_id"]}
            for sent, context in ((two, {}), (two[1:], {"created_rows": [_written(two[0], first)]})):
                verdict = call(COMPANY, "notion-create-pages", {"parent": parent, "pages": [{"properties": r, "content": ""} for r in sent]}, context, all_bindings=every)
                with self.subTest(version=version, rows=len(sent)):
                    self.assertDenied(verdict, "one-row-per-source")
                    self.assertIn("whose Evidence is that row", verdict.reason)
                    self.assertNotIn("cites the source itself", verdict.reason)

    def test_a_decision_sent_as_a_second_row_gets_its_own_fix(self):
        verdict = _timeline_create((self.FACT, ""), (self.DECISION, ""), (dict(self.DECISION, Title="Nothing ships before March"), ""))
        self.assertDenied(verdict, "write-rule")
        self.assertNotIn("one-row-per-source", verdict.checks)

    def test_one_source_on_two_entities_is_two_events(self):
        """The shop's 14-day row and the client's French-rule row both cite the conversation's Sources row."""
        shop = _timeline_row(Title="The shop takes orders up to 14 days ahead")
        client = _timeline_row(Projects=None, Organizations=[ORG], Title="The client's new manager took over",
                               **{"Evidence meeting": [MEETING]})
        self.assertAllowed(_timeline_create((shop, ""), (client, "")))
        self.assertAllowed(_timeline_create((client, ""), context={"created_rows": [_written(shop)]}))

    def test_another_source_on_the_same_entity_passes(self):
        self.assertAllowed(_timeline_create((self.FACT, ""), (_timeline_row(Title="The quote was sent"), "")))
        self.assertAllowed(_timeline_create((_timeline_row(**{"Evidence sources": [OTHER_SOURCE]}), ""), context={"created_rows": [_written(_timeline_row())]}))

    def test_rows_read_but_not_written_in_this_session_do_not_count(self):
        older = {ROW: {"database": "Memory", "properties": self.FACT, "complete": True}}
        self.assertAllowed(_timeline_create((self.SECOND, ""), context={"pages": older, "created_rows": []}))

    def test_the_conversations_sources_row_is_not_held(self):
        """The person's words in this conversation are cited through its Sources row (Channel Chat, ingest step 2). Two things
        said at two moments of one session about one entity are two events, and a row already written cannot take the second:
        that source is not held."""
        chat = {"chat_sources": [checks.normalize_id(SOURCE)]}
        self.assertAllowed(_timeline_create((_timeline_row(Title="The price is now 5,400 EUR"), ""),
                                            context=dict(chat, created_rows=[_written(_timeline_row())])))
        self.assertAllowed(_timeline_create((_timeline_row(), ""), (_timeline_row(Title="Version 2 is planned for March"), ""), context=chat))
        mixed = _timeline_row(**{"Evidence meeting": [MEETING]})  # a meeting cited beside the conversation is still held
        self.assertDenied(_timeline_create((mixed, ""), (dict(mixed, Title="Another line"), ""), context=chat), "one-row-per-source")

    def test_a_correction_cites_the_same_source(self):
        for action in ("Correction", "Supersedes"):
            with self.subTest(action):
                self.assertAllowed(_timeline_create((dict(self.SECOND, Action=action), ""), context={"created_rows": [_written(self.FACT)]}))

    def test_a_message_by_its_address_and_a_sources_row_by_its_link(self):
        mail = _timeline_row(**{"Evidence sources": None, "Source URL": "https://example.org/mail/1"})
        self.assertDenied(_timeline_create((mail, ""), (dict(mail, Title="Another line", **{"Source URL": "https://example.org/mail/1/"}), "")),
                          "one-row-per-source")
        as_address = _timeline_row(**{"Evidence sources": None, "Source URL": "https://app.notion.com/p/%s" % SOURCE.replace("-", "")})
        self.assertDenied(_timeline_create((as_address, ""), context={"created_rows": [_written(_timeline_row())]}), "one-row-per-source")
        self.assertAllowed(_timeline_create((mail, ""), (_timeline_row(**{"Evidence sources": None, "Source URL": "https://example.org/mail/2"}), "")))

    def test_both_workspaces_and_not_the_import(self):
        personal = _timeline_row(Projects=None, Dossiers=[DOSSIER], Access=None, Sensitive=None, Author=[OWNER])
        verdict = _timeline_create((personal, ""), (dict(personal, Title="Another line"), ""), connection=PERSONAL)
        self.assertDenied(verdict, "one-row-per-source")
        imported = memory(**{"Evidence sources": None, "Evidence meeting": [MEETING]})
        self.assertAllowed(_timeline_create((imported, ""), (dict(imported, Title="Another line"), ""), context=IMPORT))


class TestADoubtIsLeftToTheInstruction(Base):
    """A list of words refused what was certain (« The Might Agency signed ») and let through what was not (« is likely to leave »):
    whether a sentence is a guess is read in its meaning, which the agent does. The instruction stays, and no text says that the guard does it."""

    CERTAIN = (("The client asked for the date to be confirmed", "She asked twice, by phone and in her mail."),
               ("The Might Agency signed the contract", ""), ("The site seems slow to three users", "Three users reported it on 14-12-2026."),
               ("Peut-être SARL a signé le devis", "Le devis signé est au dossier."), ("Nadia wrote « probably in March »", "Her words, in the mail of 14-12-2026."),
               ("Le client nous a demandé de tout faire à vérifier par son comptable", "Il me semble que c'est écrit dans son mail : « à confirmer »."))

    def test_what_happened_is_told_in_the_words_it_was_said_in(self):
        for title, body in self.CERTAIN:
            with self.subTest(title):
                self.assertAllowed(_timeline_create((_timeline_row(Title=title), body)))

    def test_the_instruction_stays_and_no_text_claims_a_check(self):
        read = lambda *path: " ".join((Path(checks.__file__).resolve().parents[1].joinpath(*path)).read_text(encoding="utf-8").split())  # noqa: E731
        self.assertIn("It reports and never prescribes; a doubt is a Hunch.", read("skills", "ingest", "SKILL.md"))
        guard = read("docs", "guard.md")
        self.assertNotIn("A timeline row that says", guard)
        self.assertIn("**A doubt written as an event.**", guard.split("## What it does not cover", 1)[1])
        self.assertNotIn("a secret or a doubt", read("docs", "troubleshooting.md"))

    def test_a_hunch_needs_no_timeline_row(self):
        hunch = _fact_row(Kind="Hunch", Statement="The client might want a gift-card option.", Weight=0.3, Confidence=0.5, Holder=[OWNER])
        self.assertAllowed(_create_row(COMPANY, "Facts & Beliefs", hunch))
        self.assertAllowed(_create_row(PERSONAL, "Facts & Beliefs", dict({k: v for k, v in hunch.items() if k not in ("Access", "Sensitive", "Projects")}, Dossiers=[DOSSIER])))


class TestANumberAnnouncesItsList(Base):
    """« I recorded 3 decisions: » above a list of two misstates the brain, and the reader sees it. That number alone is checked, at the
    turn's end (``hooks/reply.py``), given what each linked page is, as the session read it: a total, a share of one, or a number
    anywhere else says nothing of the list, and a correct reply was sent back for it."""

    D = [new_id("dd0%d" % i).replace("-", "") for i in range(1, 6)]
    T = [new_id("dd1%d" % i).replace("-", "") for i in range(1, 4)]
    X = new_id("dd40").replace("-", "")  # a page the session did not read

    def database_of(self, ident):
        return "Decisions" if ident in self.D else ("Tasks" if ident in self.T else None)

    def found(self, head, *items, between="\n", ident=None):
        """``items``: ids, each a linked item, or text."""
        lines = ["- [a row](https://app.notion.com/p/%s)" % i if re.fullmatch("[0-9a-f]{32}", i) else i if i.lstrip().startswith("-") else "- " + i for i in items]
        return checks.count_mismatches(head + "\n" + between.join(lines), self.database_of)

    def test_a_number_the_list_does_not_hold_is_sent_back(self):
        self.assertEqual(len(checks.count_mismatches("3 decisions:\n" + "\n".join("• [a row](https://app.notion.com/p/%s)" % i for i in self.D[:2]), self.database_of)), 1)
        for head in ("New decisions (3):", "**Decisions** (3):", "**Nouvelles décisions (3) :**", "I recorded 3 decisions:", "J'ai enregistré trois décisions :", "**Three new decisions for Marlow:**", "Today, the call settled 3 decisions:\n",
                     "We took 3 decisions with the baker:", "All 3 decisions are now on [the policy page](https://app.notion.com/p/%s):" % self.X):
            with self.subTest(head):
                self.assertEqual(len(self.found(head, *self.D[:2])), 1)
                self.assertEqual(len(self.found(head, *self.D[:2], between="\n\n")), 1)
                self.assertEqual(self.found(head, *self.D[:3]), [])
                self.assertEqual(self.found(head, *self.D[:3], between="\n\n"), [])
                self.assertEqual(len(self.found(head, *self.D[:4])), 1)
        reason = self.found("I recorded 3 decisions:", *self.D[:2])[0]
        self.assertIn("« decisions (3) »", self.found("New decisions (3):", *self.D[:2])[0])
        for words in ("« 3 decisions »", "a list of 2", "Who acts", "a short correction that reads alone"):
            self.assertIn(words, reason)

    def test_a_number_that_announces_no_list_is_left(self):
        for head in ("The project has 12 tasks. The most urgent:", "Of the 12 open tasks, these are late:", "12 tasks remain and the most urgent are:",
                     "Sur les 12 tâches ouvertes, deux sont en retard :", "Il reste 12 tâches dont les plus urgentes :", "12 tasks, of which two are late:",
                     "The two most urgent of the 12 tasks:", "More than 12 tasks are open:", "Tasks (12 open, 3 late):", "Open tasks (12), the most urgent:", "12 open tasks\n", "### 12 open tasks\n", "(12 tasks in all)\n"):
            with self.subTest(head):
                self.assertEqual(self.found(head, *self.T[:2]), [])
        link = "[it](https://app.notion.com/p/%s)" % self.D[0]
        for text in ("Of the 12 decisions in force, the one that matters is " + link, "I wrote 3 decisions, see " + link + " first.",
                     "**Dernières décisions** (le registre contient 4 décisions pour Marlow)\n- " + link, "The register holds 5 decisions for this client."):
            with self.subTest(text[:40]):
                self.assertEqual(checks.count_mismatches(text, self.database_of), [])

    def test_an_item_that_may_be_one_of_them_counts(self):
        head = "3 decisions:"
        self.assertEqual(self.found(head, self.D[0], self.D[1], "The third waits for your yes"), [])
        self.assertEqual(self.found(head, self.D[0], self.D[1], self.X), [])
        self.assertEqual(self.found("7 decisions:", self.D[0], self.D[1], "and 5 others"), [])
        self.assertEqual(self.found("7 décisions :", self.D[0], self.D[1], "…"), [])
        self.assertEqual(self.found("7 decisions:", self.D[0], self.D[1], "and 5 others, on [the board](https://app.notion.com/p/%s)" % self.X), [])
        old = "- [the new rate](https://app.notion.com/p/%s), in place of [the old one](https://app.notion.com/p/%s)" % (self.D[0], self.D[1])
        self.assertEqual(self.found("2 decisions:", old, self.D[2]), [])                       # an item is one of them, whatever else it links
        self.assertEqual(self.found("2 decisions:", self.D[0], "  - it replaces [this](https://app.notion.com/p/%s)" % self.D[1], self.D[2]), [])
        self.assertEqual(self.found("2 decisions and 2 tasks:", *(self.D[:2] + self.T[:2])), [])
        self.assertEqual(len(self.found("3 decisions and 2 tasks:", *(self.D[:2] + self.T[:2]))), 1)
        self.assertEqual(self.found("3 new decisions and 2 old ones:", *self.D[:5]), [])

    def test_a_list_the_session_cannot_place_is_not_judged(self):
        """The hook runs at the end of every turn on a bound machine, coding sessions included."""
        self.assertEqual(checks.count_mismatches("Three tasks left:\n- Fix the parser\n- Add a test\n- Update the docs\n- Release", self.database_of), [])
        self.assertEqual(self.found("Four decisions:", *[new_id("dd3%d" % i).replace("-", "") for i in range(3)]), [])

    def test_numbers_that_count_no_rows(self):
        for text in ("Le point a eu lieu le 10 décembre 2026.", "5 400 EUR HT, hébergement 45 EUR par mois, factures à 30 jours :", "Two revision rounds are included:"):
            with self.subTest(text):
                self.assertEqual(self.found(text, self.D[0]), [])


