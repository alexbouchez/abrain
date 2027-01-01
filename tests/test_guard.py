"""The guard of what is written to Notion, on both hosts, through the hook as each starts it: what it refuses, with the fix that passes, and what
passes without a word. Every name, id and value is invented."""

import json
import os
import re
import resource
import shutil
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "lib"), str(ROOT / "hooks")]
import guard  # noqa: E402
import hosts  # noqa: E402
import start  # noqa: E402
from hookrun import HOSTS, repository, run, verdict  # noqa: E402
from test_secret_shapes import TestTheShapes as Shapes  # noqa: E402
from test_start import HOME, STUDIO, block, ident  # noqa: E402

ENTITIES, MEMORY, TASKS, STUDIO_PAGE, CLIENT, PROJECT = (ident(n) for n in range(1, 7))
TEMPLATE, TEMPLATE_MEMORY, MADE, CONTAINER, ELSEWHERE = (ident(c) for c in "abcde")
SECRET = "Tr0ub4dor&3"
DESCRIBED = {"Name": "Ostrel Ceramics", "Description": "Makes tableware, in Vellerange.", "Entity": [CLIENT]}
TOKEN = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"


def address(page):
    return "https://app.notion.com/p/" + page.replace("-", "")


def fetched(page, title="Ostrel Ceramics", base=ENTITIES, content="Text."):
    """What « notion-fetch » gives for a page, in Notion's own form."""
    text = ('Here is the result of "fetch" for the Page with URL %s as of 2026-12-29T10:00:00.000Z:\n<page url="%s">\n<ancestor-path>\n<parent-data-source url="collection://%s" name="Base"/>\n'
            '</ancestor-path>\n<properties>\n%s\n</properties>\n<content>\n%s\n</content>\n</page>') % (address(page), address(page), base, json.dumps({"Name": title, "url": address(page)}), content)
    return {"metadata": {"type": "page"}, "title": title, "url": address(page) + "?pvs=204", "path": "Base", "text": text}


def made(*pages):
    return {"pages": [{"id": page, "url": address(page) + "?pvs=204", "properties": {"Name": "Made %d" % n}} for n, page in enumerate(pages)]}


class Case(unittest.TestCase):
    text = block(STUDIO)

    def setUp(self):
        self.folder, self.data = repository(self.text), tempfile.mkdtemp(prefix="data-")
        self.addCleanup(shutil.rmtree, self.folder)
        self.addCleanup(shutil.rmtree, self.data, True)

    def env(self, host):
        return {} if self.data is None else {"PLUGIN_DATA" if host == "codex" else "CLAUDE_PLUGIN_DATA": str(self.data)}

    def payload(self, host, event, tool, given, session="s1", **more):
        return dict({"hook_event_name": event, "session_id": session, "cwd": str(self.folder), "permission_mode": "bypassPermissions",
                     "tool_name": hosts.tool_name(host, "team-notion", tool), "tool_input": given, "tool_use_id": "t1"}, **more)

    def before(self, host, tool, given, **more):
        """What becomes of this call."""
        return verdict(host, self.payload(host, "PreToolUse", tool, given, **more), project=self.folder, **self.env(host))

    def after(self, host, tool, given, answer, **more):
        """The call was made, and Notion answered this."""
        content = [{"type": "text", "text": answer if isinstance(answer, str) else json.dumps(answer)}]
        for _hook, done in run(host, self.payload(host, "PostToolUse", tool, given, tool_response={"content": content} if host == "codex" else content, **more), project=self.folder, **self.env(host)):
            self.assertEqual((done.returncode, done.stdout, done.stderr), (0, "", ""))

    def passes(self, tool, given, hosts_asked=HOSTS, **more):
        for host in hosts_asked:
            with self.subTest(host, tool=tool, given=str(given)[:160]):
                self.assertEqual(self.before(host, tool, given, **more), ("passes", ""))

    def refused(self, tool, given, *said, **more):
        for host in HOSTS:
            with self.subTest(host, tool=tool, given=str(given)[:160]):
                what, reason = self.before(host, tool, given, **more)
                self.assertEqual(what, "refused")
                self.one_sentence(reason)
                for word in said:
                    self.assertIn(word, reason)

    def one_sentence(self, reason):
        self.assertTrue(reason.startswith("abrain: "), reason)
        self.assertLess(len(reason), 420, reason)

    def reads(self, page, **more):
        for host in HOSTS:
            self.after(host, "notion-fetch", {"id": page}, fetched(page), **more)

    def later(self, seconds):
        """That much time goes by: what the session was shown, it was shown as much earlier."""
        for file in (Path(self.data) / "read").iterdir():
            file.write_text(re.sub(r"(?m) (\d+)$", lambda at: " %d" % (int(at.group(1)) - seconds), file.read_text(encoding="utf-8")), encoding="utf-8")


def conversation(*told, host="claude"):
    """The lines a host keeps of these calls: (the tool, what it answered)."""
    lines = []
    for n, (tool, answer) in enumerate(told):
        name, text = hosts.tool_name("claude", "team-notion", tool) if tool.startswith("notion-") else tool, answer if isinstance(answer, str) else json.dumps(answer)
        if host == "codex":
            item = {"type": "McpToolCall", "id": "exec-%d" % n, "server": "team-notion", "tool": tool, "result": {"content": [{"type": "text", "text": text}]}} if tool.startswith("notion-") else {
                "type": "CommandExecution", "id": "exec-%d" % n, "aggregated_output": text}
            lines.append({"type": "event_msg", "payload": {"type": "item_completed", "item": item}})
        else:
            lines += [{"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "toolu_%d" % n, "name": name, "input": {}}]}},
                      {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "toolu_%d" % n, "content": text if n % 2 else [{"type": "text", "text": text}]}]}, "toolUseResult": text}]
    return "".join(json.dumps(line) + "\n" for line in lines)


def create(*pages, base=MEMORY, **more):
    return dict({"parent": {"type": "data_source_id", "data_source_id": base}, "allow_async": False, "pages": list(pages)}, **more)


def fields(page=CLIENT, **properties):
    return {"page_id": page, "command": "update_properties", "allow_async": False, "properties": {k.replace("_", " "): v for k, v in properties.items()}}


# ------------------------------------------------------------------------------------------------- what passes

class TestTheRecipePasses(Case):
    """Every call the bases, the entities and the memories are made with, in their order, by a session that has read nothing before."""

    def calls(self):
        layout = {"main": [{"type": "title"}, {"type": "properties", "sections": [{"name": "About", "properties": [{"property": "Description"}, {"property": "Links"}]}]}, {"type": "editor"}]}
        tab = {"main": [{"type": "title", "pinnedProperties": ["Type"]}, {"type": "property", "property": "Description"}], "sidebar": [{"type": "properties"}], "tab": {"modules": [{"type": "editor"}, {"type": "discussions"}], "views": [
            {"name": "MEMORY", "dataSourceUrl": "collection://" + MEMORY, "thisPageRelation": "Entity", "filter": {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Parent", "propertyType": "relation", "operator": "is_empty"}]}}]}}
        under = {"type": "page_id", "page_id": CONTAINER}
        trace = {"Origin": "session 3f2a, 29-12-2026", "Last session": "0b0b2c3d", "Last repo": "spring-films"}
        around = [{"data": call} for call in start.query(start.repo_map.read(str(self.folder)).workspaces[0])]
        ready = json.loads(json.dumps(around[0]).replace(start.PAGE, CLIENT))
        yield "notion-create-database", {"parent": under, "title": "Entities", "schema": "CREATE TABLE (\"Name\" TITLE, \"Description\" RICH_TEXT COMMENT 'One sentence: what this is. Required.', \"Type\" SELECT('organization':blue, 'project':green), \"Origin\" RICH_TEXT, \"Last session\" RICH_TEXT, \"Modified\" LAST_EDITED_TIME, \"person.email\" EMAIL, \"deal.amount\" NUMBER FORMAT 'euro', \"Modified by\" LAST_EDITED_BY, \"repository.github\" URL)"}, None
        yield "notion-update-data-source", {"data_source_id": "collection://" + ENTITIES, "statements": "ADD COLUMN \"Links\" RELATION('%s', DUAL 'Links' 'Links') COMMENT 'Every entity it touches. One field, seen on both sides.'" % ENTITIES, "page_layout": tab}, None
        yield "notion-create-database", {"parent": under, "title": "Memory", "schema": "CREATE TABLE (\"Name\" TITLE, \"Description\" RICH_TEXT COMMENT 'One sentence: what it says. Required.', \"Entity\" RELATION('%s') COMMENT 'The one entity it is kept with, on a sub-memory too.')" % ENTITIES}, None
        yield "notion-update-data-source", {"data_source_id": "collection://" + MEMORY, "statements": "ADD COLUMN \"Parent\" RELATION('%s', DUAL 'Sub-memories' 'sub_memories') COMMENT 'The memory this one makes more precise.'" % MEMORY, "page_layout": layout}, None
        yield "notion-create-database", {"parent": under, "title": "Tasks", "schema": "CREATE TABLE (\"Name\" TITLE, \"Status\" STATUS('to do':gray:to_do, 'done':green:complete), \"Due\" DATE, \"Entity\" RELATION('%s'))" % ENTITIES}, None
        yield "notion-create-view", {"database_id": ident("f"), "data_source_id": ENTITIES, "name": "Deals", "type": "board", "configure": "FILTER \"Type\" = \"deal\"; GROUP BY \"deal.stage\" SHOW EMPTY ORDER \"lead\", \"proposal\", \"won\", \"lost\", EMPTY; SORT BY \"deal.last_contact\" ASC; SHOW \"Name\", \"deal.amount\""}, None
        yield "notion-update-view", {"view_id": "view://" + ident("e"), "name": "All", "configure": "GROUP BY \"Type\" HIDE EMPTY; SORT BY \"Name\" ASC; SHOW \"Name\", \"Description\", \"Links\", \"Modified\"; WIDTH \"Name\" 260; WRAP CELLS true"}, None
        yield "notion-update-view", {"view_id": "view://" + ident("c"), "configure": "SORT BY \"Name\" ASC; SHOW \"Name\", \"Description\"; WIDTH \"Name\" 280, \"Description\" 620; WRAP CELLS true; ICON \"icons/bookmark_purple\""}, None
        for base in (ENTITIES, MEMORY, TASKS):
            yield "notion-update-data-source", {"data_source_id": "collection://" + base, "statements": "ADD COLUMN \"Access\" PEOPLE COMMENT 'Who may open it. It opens and closes nothing until a rule of Notion rests on it.'; ADD COLUMN \"Created by\" CREATED_BY COMMENT 'Whose memory it is: they alone change it. Notion fills it.'"}, None
        for more in ({"Type": "project", "Links": [STUDIO_PAGE, CLIENT], "project.kind": "client project", "project.status": "active", "project.drive": "https://drive.example.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUvWxYz012345"},
                     {"Type": "organization", "organization.relation": ["client"], "organization.sector": "tableware", "organization.domain": "https://ostrel.example"},
                     {"Type": "person", "person.relation": ["client"], "person.role": "Buyer", "person.email": "nila@ostrel.example"},
                     {"Type": "deal", "deal.stage": "proposal", "deal.amount": 12500, "date:deal.last_contact:start": "2026-12-18"},
                     {"Type": "mission", "mission.active": "__YES__"},
                     {"Type": "repository", "repository.github": "https://github.com/example/spring-films", "Access": [ident(7)]}, {"Type": "project", "film.rushes": "https://films.example/p/9f8a7b6c"}):
            yield "notion-create-pages", create({"icon": "📷", "properties": dict(DESCRIBED, **more, **trace), "content": "Ostrel makes tableware for hotels."}, base=ENTITIES), made(MADE)
        yield "notion-move-pages", {"page_or_database_ids": [TEMPLATE, TEMPLATE_MEMORY], "new_parent": {"type": "page_id", "page_id": CONTAINER}}, None  # the old MEMORY pages, gathered
        yield "notion-create-file-upload", {"filename": "plan.pdf"}, {"file_upload_id": ident(0)}
        yield "notion-update-page", {"page_id": MADE, "command": "insert_content", "content": "<pdf source=\"file-upload://%s\"></pdf>\n\n<embed source=\"https://drive.google.com/file/d/1AbCdEfGhIjKlMnOpQrStUvWxYz012345/preview\"></embed>" % ident(0), "allow_async": False}, {"page_id": MADE}
        yield "notion-create-pages", create({"properties": dict({"Name": "How the tableware is shot", "Description": "On a white table, light from the left.", "Entity": [CLIENT], "Links": [PROJECT]}, **trace), "content": "Glazed pieces take a polariser."}), made(ident("f"))
        yield "notion-create-pages", create({"properties": dict({"Name": "Glazed pieces", "Description": "With a polariser.", "Entity": [CLIENT], "Parent": [ident("f")]}, **trace), "content": "Turn it until the shine goes."}), made(ident(0))
        yield "notion-fetch", {"id": ident("f")}, fetched(ident("f"), "How the tableware is shot", MEMORY)
        yield "notion-update-page", {"page_id": ident("f"), "command": "update_content", "allow_async": False, "content_updates": [{"old_str": "a polariser", "new_str": "a polariser and a blue bowl"}]}, {"page_id": ident("f")}
        yield "notion-update-page", fields(ident("f"), Name="How the tableware is shot", Description="On a white table, light from the right.", Last_session="0b0b2c3e", Last_repo="spring-films"), {"page_id": ident("f")}
        yield "notion-query-data-sources", ready, {"results": [{"around": "project | Ostrel spring catalogue | The films of spring. | " + "6" * 32}], "has_more": False}
        yield "notion-fetch", {"id": CLIENT}, fetched(CLIENT)
        yield "notion-update-page", fields(CLIENT, Links=[PROJECT, STUDIO_PAGE]), {"page_id": CLIENT}
        for call in start.query(start.repo_map.read(str(self.folder)).workspaces[0]._replace(sql=False)):
            yield "notion-query-data-sources", {"data": call}, {"results": []}
        several = [{"properties": dict({"Name": "Part %d" % n, "Description": "What part %d says." % n, "Entity": [CLIENT], "Parent": [ident("f")]}, **trace), "content": "Its sentences."} for n in range(3)]
        yield "notion-create-pages", create(*several), made(*(ident(n) for n in (7, 8, 9)))
        for page in (ident("a"), ident("b")):  # first-level memories of another session, read, then grouped under one
            yield "notion-fetch", {"id": page}, fetched(page, "Light", MEMORY)
            yield "notion-update-page", fields(page, Parent=[ident("f")]), {"page_id": page}
            yield "notion-update-page", fields(page, Entity=[PROJECT]), {"page_id": page}
        yield "notion-query-data-sources", {"data": {"mode": "view", "view_url": "view://" + ident("f"), "filter_properties": "visible"}}, {"results": []}
        yield "notion-view-version", {"page": CLIENT, "time": "2026-12-29T21:23:50Z"}, "a page"
        yield "notion-get-version-changes", {"page": CLIENT, "start_time": "2026-12-28T21:23:50Z"}, "changes"

    def test_every_call(self):
        for tool, given, answer in self.calls():
            self.passes(tool, given)
            for host in HOSTS:
                self.after(host, tool, given, answer or {"result": "done"})


class TestOrdinaryWritesPass(Case):
    """What sessions of the version before wrote, and one ordinary call of each other tool that writes."""

    CALLS = (
        ("notion-create-pages", create({"properties": {"Name": "Film the pour", "Status": "to do", "date:Due:start": "2027-01-12", "Entity": [PROJECT]}}, base=TASKS)),  # a task needs no description
        ("notion-create-pages", {"pages": [{"properties": {"title": "Notes of the day"}, "content": "The shop opens at 9:30. Quote 2026-114: 12 500 EUR."}], "creation_mode": "draft"}),
        ("notion-create-pages", {"parent": "memory", "pages": [{"properties": {"title": "Prefers short answers"}}]}),
        ("notion-create-pages", {"parent": {"database_id": ELSEWHERE}, "pages": [{"properties": {"Name": "Row of another base"}}]}),
        ("notion-create-pages", create({"properties": dict(DESCRIBED, Name="Password policy", Description="Twelve characters, kept in 1Password.")})),
        ("notion-create-pages", create({"properties": {"Name": "Accès au studio", "Description": "Le code de la porte change chaque mois, demander à l'accueil.", "Entity": [CLIENT]}})),
        ("notion-create-pages", create({"properties": {"Name": "SIRET", "Description": "SIRET 123 456 789 00012, TVA à 20 %.", "Entity": [CLIENT]}, "content": "Call +33 6 12 34 56 78 or write to nila@ostrel.example."})),
        ("notion-create-pages", create({"properties": dict(DESCRIBED), "content": "```json\n{\"mode\": \"rows\", \"limit\": 100}\n```\nSee [the file](https://files.example.com/a?id=1AbCdEfGhIjKlMnOp)."})),
        ("notion-update-page", {"page_id": CLIENT, "command": "insert_content", "content": "A line more."}),
        ("notion-update-page", {"page_id": CLIENT, "command": "update_content", "content_updates": [{"old_str": "a", "new_str": "b"}], "allow_deleting_content": False}),
        ("notion-update-page", {"page_id": CLIENT, "command": "update_properties", "icon": "🏺"}),
        ("notion-update-page", fields(Status="done")),
        ("notion-update-page", fields(Origin=None)),
        ("notion-update-page", fields(Links="https://ostrel.example/shop")),  # an address field of that name in another base
        ("notion-update-page", {"page_id": CLIENT, "command": "apply_template", "template_id": TEMPLATE}),
        ("notion-update-page", {"page_id": CLIENT, "command": "update_verification", "verification_status": "verified"}),
        ("notion-move-pages", {"page_or_database_ids": [CLIENT], "new_parent": {"type": "page_id", "page_id": CONTAINER}}),
        ("notion-duplicate-page", {"page_id": CLIENT}),
        ("notion-create-view", {"parent_page_id": CONTAINER, "data_source_id": MEMORY, "name": "Tokens used", "type": "table", "configure": "FILTER \"Entity\" = \"%s\"" % CLIENT}),
        ("notion-update-view", {"view_id": "view://" + ident("f"), "name": "By month", "configure": "CLEAR FILTER; SORT BY \"Name\" ASC"}),
        ("notion-create-comment", {"page_id": CLIENT, "markdown": "Is the price still right?"}),
        ("notion-update-comment", {"comment_id": ident("f"), "markdown": "Yes, it is."}),
        ("notion-delete-comment", {"comment_id": ident("f")}),
        ("notion-create-suggested-edit", {"page_id": CLIENT, "old_text": "a", "new_text": ""}),
        ("notion-restore-pages", {"page_ids": [CLIENT]}),
        ("notion-restore-version", {"page": CLIENT, "time": "2026-12-29T21:23:50Z", "user_confirmed": True}),
        ("notion-create-attachment", {"filename": "report.html", "content": "<!doctype html><html><body><h1>Report</h1></body></html>"}),
        ("notion-create-attachment", {"filename": "report.pdf", "source_url": "https://bucket.example.com/report.pdf?X-Credential=" + "ASIA" + "Q3EGRIPTAN7XMPLE&token=" + "9f8a7b6c5d" * 2}),  # Notion takes the file there; the address is not kept
        ("notion-create-file-upload", {"filename": "plan-2026.png"}),
        ("notion-upload-skill", {"action": "complete", "page_id": CLIENT, "upload_token": ".".join(("eyJhbGciOiJIUzI1NiJ9", "eyJzdWIiOiIxMjM0NTY3ODkwIn0", "dozjgNryP4J3jVmNHl0w5N_X"))}),  # Notion's own, given back
        ("notion-create-folder", {"parent": {"page_id": CLIENT}, "title": "Invoices"}),
        ("notion-update-folder", {"folder_id": ident("f"), "command": "remove_files", "file_urls": ["https://app.notion.com/f/1"]}),
        ("notion-create-meeting-note", {"title": "Kick-off", "content": "Present: Nila, Paul."}),
        ("notion-spawn-session", {"agent_url": "agent://1/2", "initial_message": "Sort the inbox."}),
        ("notion-update-page-favorites", {"page_urls": [address(CLIENT)], "favorited": True}),
        ("notion-calendar-create-events", {"timeZone": "Europe/Paris", "events": [{"summary": "Shoot", "period": {"type": "DATE", "start": {"date": "2027-01-12"}, "end": {"date": "2027-01-12"}}}]}),
        ("notion-calendar-cancel-events", {"events": [{"calendar": {"accountId": "a", "calendarId": "c"}, "eventId": "e"}]}),
        ("notion-update-data-source", {"data_source_id": MEMORY, "statements": "RENAME COLUMN \"Old\" TO \"Drop\"; ADD COLUMN \"Drop column\" SELECT('drop':gray, 'Drop column \"Old\"':red) COMMENT 'Say which drop column \"x\" it is.'", "in_trash": False}),
        ("notion-delete-pages", {"page_ids": [CLIENT]}),  # Notion deletes nothing without « user_confirmed »: it lists what would go
        ("notion-delete-databases", {"database_ids": [ELSEWHERE], "user_confirmed": False}),
    )

    def test_each(self):
        for tool, given in self.CALLS:
            self.passes(tool, given)

    # Fields about an access that give none, whatever stands beside them: a table of accounts says where each password is.
    FIELDS = tuple({"Password": said} for said in ("1Password", "Bitwarden", "Unchanged", "Available in 1Password", "Stored in the vault", "see 1Password, entry Shop", "Changed on 2026-12-24", "SSO/Okta", "to ask", "—", "None")) + (
        {"Token": "in 1Password"}, {"Digicode": "ask the office"}, {"Digicode": "changed 2026-12-24"}, {"API key": "OPENAI_API_KEY"}, {"API key": "expires 2027-01-01"}, {"Login": "shop@ostrel.example"}, {"Access": "jean@marlow.example, Lyon-69003"},
        {"Account number": "in the vault"}, {"Last session": ident("f")}, {"Origin": "session 9f8e7d6c5b4a39281706f5e4, 2026-12-29"},
        {"Name": "Digicode", "Description": "2026: ask the office."}, {"Name": "Password", "Description": "Unchanged"}, {"Name": "Wi-Fi password", "Description": "Kept by Nila, in 1Password."}, {"Name": "Token budget", "Description": "200000 a day."},
        {"Name": "API key", "Description": "Rotated each quarter by Paul."}, {"Name": "Login page", "Description": "checkout-v2"}, {"Name": "Secret Santa", "Description": "24-12-2026"})

    def test_a_field_about_an_access(self):
        for given in self.FIELDS:
            for text in ("", "1200 people come here.", "2026-12-29: changed by Paul."):
                with self.subTest(given, text=text):
                    self.assertIsNone(guard.secret(create({"properties": dict(DESCRIBED, **given), "content": text})))

    def test_what_speaks_of_a_secret_and_gives_none(self):
        """The whole list the shapes are held to, asked inside the guard to spare a process each."""
        for text in list(Shapes.SPOKEN_OF) + list(Shapes.NEGATIVES.values()):
            ways = [text] + [text.replace(": ", sign) for sign in (" - ", " → ", "\n\t- ")]
            for given in [create({"properties": {"Name": "Access", "Description": way}}) for way in ways] + [create({"properties": dict(DESCRIBED), "content": "Notes.\n- %s\n- Restart." % way}) for way in ways]:
                with self.subTest(text, given=given["pages"][0]):
                    self.assertIsNone(guard.secret(given))
        for text in ("- Change the wifi password\n- Windows11, then the printer", "The door code - ask Nila", "Tokens used - 128000 a day", "Digicode → 2026-12-24, changed by Paul"):
            self.assertIsNone(guard.secret(create({"properties": dict(DESCRIBED), "content": text})), text)


# ------------------------------------------------------------------------------------------------- the first refusal

class TestASecret(Case):
    def test_wherever_it_is_written(self):
        said = "Password: " + SECRET
        for tool, given in (
                ("notion-create-pages", create({"properties": dict(DESCRIBED), "content": said})),
                ("notion-create-pages", create({"properties": dict(DESCRIBED, Description=said)})),
                ("notion-create-pages", {"pages": [{"properties": {"title": said}}]}),
                ("notion-create-pages", create(*[{"properties": dict(DESCRIBED, Name="Memory %d" % n), "content": said if n == 57 else "Nothing."} for n in range(100)])),
                ("notion-create-pages", create({"properties": dict(DESCRIBED), "content": said}, allow_async=True)),
                ("notion-create-pages", create({"as_template": True, "properties": {"Name": "Entity"}, "content": said})),
                ("notion-update-page", fields(Origin=said)),
                ("notion-update-page", {"page_id": CLIENT, "command": "replace_content", "new_str": said}),
                ("notion-update-page", {"page_id": CLIENT, "command": "insert_content", "content": said}),
                ("notion-update-page", {"page_id": CLIENT, "command": "update_content", "content_updates": [{"old_str": "a", "new_str": "b"}, {"old_str": "c", "new_str": said}]}),
                ("notion-update-page", {"page_id": CLIENT, "command": "update_content", "content_updates": [{"old_str": "a", "new_str": "Password:"}, {"old_str": "c", "new_str": SECRET}]}),
                ("notion-create-comment", {"page_id": CLIENT, "markdown": said}),
                ("notion-create-comment", {"page_id": CLIENT, "rich_text": [{"type": "text", "text": {"content": "Password: "}, "annotations": {"bold": True}}, {"type": "text", "text": {"content": SECRET}}]}),
                ("notion-update-comment", {"comment_id": CLIENT, "markdown": said}),
                ("notion-create-suggested-edit", {"page_id": CLIENT, "old_text": "a", "new_text": "b", "comment": said}),
                ("notion-create-view", {"data_source_id": MEMORY, "name": said, "type": "table"}),
                ("notion-update-view", {"view_id": ident("f"), "configure": "FILTER \"Name\" = \"%s\"" % said}),
                ("notion-create-file-upload", {"filename": "password=%s.txt" % SECRET}),
                ("notion-create-attachment", {"filename": "env.txt", "content": "API_KEY=" + TOKEN}),
                ("notion-create-database", {"title": "Access", "schema": "CREATE TABLE (\"Name\" TITLE COMMENT '%s')" % said}),
                ("notion-update-data-source", {"data_source_id": MEMORY, "description": said}),
                ("notion-create-meeting-note", {"content": said}),
                ("notion-create-folder", {"parent": {"page_id": CLIENT}, "title": said}),
                ("notion-spawn-session", {"agent_url": "agent://1/2", "initial_message": said}),
                ("notion-calendar-create-events", {"timeZone": "Europe/Paris", "events": [{"summary": "Shoot", "description": said}]}),
                ("notion-append-blocks", {"page_id": CLIENT, "blocks": [{"paragraph": {"text": said}}]}),  # no such tool today
                ("notion-import-file", {"body": said})):
            for host in HOSTS:
                with self.subTest(host, tool=tool, given=str(given)[:120]):
                    what, reason = self.before(host, tool, given)
                    self.assertEqual(what, "refused")
                    self.assertIn("secret", reason)
                    self.one_sentence(reason)
                    self.assertNotIn(SECRET, reason)
                    self.assertNotIn(TOKEN, reason)

    def test_the_fix_it_gives_passes(self):
        self.refused("notion-create-pages", create({"properties": dict(DESCRIBED), "content": "Password: " + SECRET}), "is in 1Password")
        self.passes("notion-create-pages", create({"properties": dict(DESCRIBED), "content": "The password is in 1Password"}))
        self.passes("notion-create-pages", create({"properties": dict(DESCRIBED), "content": "Password: see 1Password, entry Shop"}))

    def test_what_the_refusal_advises_is_not_refused(self):
        """« Mot de passe : 1Password » is, as in the versions before, since the password may follow: the refusal says so, and how to write it."""
        reason = self.before("claude", "notion-create-pages", create({"properties": dict(DESCRIBED), "content": "Mot de passe : 1Password"}))[1]
        advised, refused = re.search(r"as in « (.+?) », and not « (.+?) »", reason).groups()
        self.assertIsNone(guard.secret(create({"properties": {"Name": "Shop", "Description": advised}, "content": advised})))
        self.assertTrue(guard.secret(create({"properties": dict(DESCRIBED), "content": refused})))
        for text in ("Le mot de passe est dans 1Password, entrée Shop", "Le digicode est dans 1Password.", "The API key is in 1Password/Studio/HeyGen", "Le RIB est dans 1Password", "La clé API est dans 1Password"):
            self.assertIsNone(guard.secret(create({"properties": dict(DESCRIBED), "content": text})), text)

    def test_it_says_where(self):
        batch = [{"properties": dict(DESCRIBED), "content": "Password: " + SECRET if n == 57 else "Nothing."} for n in range(100)]
        self.refused("notion-create-pages", create(*batch), "pages[57].content", "« Password: •••• »")

    def test_all_the_version_before_refused(self):
        """Its samples, in a field alone and in a page's text, asked inside the guard to spare a process each."""
        samples = list(Shapes.POSITIVES.values()) + list(Shapes.WRITTEN) + list(Shapes.REFUSED_ALL_THE_SAME) + ["Password: %s" % v for v in Shapes.LOOK_ALIKES]
        for text in samples:
            for given in (create({"properties": {"Name": "Access", "Description": text}}), create({"properties": dict(DESCRIBED), "content": "Notes.\n\n%s\n\nThen restart." % text})):
                with self.subTest(text):
                    self.assertTrue(guard.secret(given))

    def test_it_never_gives_the_value(self):
        for text, value in Shapes.WRITTEN.items():
            for given in (create({"properties": {"Name": text, "Description": text}, "content": text}), {"page_id": CLIENT, "properties": {text: text, "Notes": text}}):
                with self.subTest(text):
                    self.assertNotIn(value, guard.secret(given))

    # Ordinary ways of writing one that no field shows whole, or not as it reads on the page.
    TURNED = {
        "the field's own name": {"properties": {"Name": "Router", "Password": SECRET}},
        "a login and its password": {"properties": {"Name": "Shop", "Login": "shop@ostrel.example / Soleil2024!"}},
        "a number under its name": {"properties": {"Name": "Studio", "Digicode": 48213}},
        "a list under its name": {"properties": {"Name": "Router", "Password": [SECRET]}},
        "the title, then the description": {"properties": {"Name": "Wi-Fi password", "Description": SECRET}},
        "a longer title, then the description": {"properties": {"Name": "Wi-Fi password of the studio", "Description": SECRET}},
        "the title, then the text": {"properties": {"title": "Digicode"}, "content": "4821B"},
        "the description, then the text": {"properties": {"Name": "Router", "Description": "Its password:"}, "content": SECRET},
        "marks escaped": {"content": "Token: ghp\\_" + TOKEN[4:]},
        "a sign escaped": {"content": "Password\\: Tr0ub4dor\\&3"},
        "an entity of HTML": {"content": "Password&#58; Tr0ub4dor&amp;3"},
        "wide signs": {"content": "Password：" + SECRET},
        "an invisible character": {"content": "Pass\u200bword: " + SECRET},
        "a colour on the word": {"content": "<span color=\"red\">Password</span>: " + SECRET},
        "bold on the word": {"content": "**Password** : **%s**" % SECRET},
        "a table": {"content": "<table><tr><td>Password</td><td>%s</td></tr></table>" % SECRET},
        "a block of code": {"content": "```bash\nexport DB_PASSWORD='%s'\n```" % SECRET},
        "JSON in the text": {"content": json.dumps({"config": json.dumps({"password": SECRET})})},
        "in a folded block, indented": {"content": "<details>\n<summary>Access</summary>\n\t\t- Password: %s\n</details>" % SECRET},
        "after an arrow": {"content": "Password → " + SECRET},
        "after a dash": {"content": "Mot de passe du wifi - " + SECRET},
        "in the point under its name": {"content": "- Password\n\t- " + SECRET},
        "in the number under its name": {"content": "1. Password\n\t1. " + SECRET},
        "bold in HTML": {"content": "<p><strong>Password</strong>: %s</p>" % SECRET},
        "bold in HTML, the sign too": {"content": "<b>Mot de passe :</b> Soleil2024!"},
        "code in HTML": {"content": "Password: <code>%s</code>" % SECRET},
        "code in a cell": {"content": "<table><tr><th>Password</th></tr><tr><td class=\"mono\"><code>%s</code></td></tr></table>" % SECRET},
        "on the next line in HTML": {"content": "Password:<br>%s" % SECRET},
        "in a field of any name": {"properties": {"Name": "Shop", "source_url": "Log in with password: %s and wait" % SECRET}},
        "under its name in bold": {"content": "**Mot de passe**\nSoleil2024!"},
        "under its name, both quoted": {"content": "> Password\n> " + SECRET},
        "under its name, folded": {"content": "<details>\n<summary>Mot de passe</summary>\n\tSoleil2024!\n</details>"},
        "the address a program posts to": {"content": "https://hooks.slack" + ".com/services/T0123ABCD/B0123ABCD/a1B2c3D4e5F6g7H8i9J0k1L2"},
        "in an address": {"content": "[the base](postgres://admin:%s@db.example.com/shop)" % "Hunter22x"},
        "an account number": {"properties": {"Name": "Bank", "Description": "FR76 3000 6000 0112 3456 7890 189"}},
        "a card as a number": {"properties": {"Name": "Card", "Reference": 4111111111111111}},
    }

    def test_ordinary_ways_round(self):
        for name, page in self.TURNED.items():
            with self.subTest(name):
                page = dict(page, properties=dict({"Description": "What it is."}, **page.get("properties", {"Name": "Access"})))
                self.assertTrue(guard.secret(create(page)))
                self.assertNotIn(SECRET, guard.secret(create(page)))
        self.refused("notion-create-pages", create(json.dumps({"properties": dict(DESCRIBED, Password=SECRET)})), "secret")  # a page sent as text
        self.refused("notion-create-pages", dict(create(), pages=json.dumps([{"properties": dict(DESCRIBED, Password=SECRET)}])), "secret")

    # A table as Notion writes it, or in Markdown: the head of a column, or the first cell of a row, tells what a value is.
    def table(self, *rows, html=True):
        return "<table header-row=\"true\">\n%s\n</table>" % "\n".join("<tr>\n%s\n</tr>" % "\n".join("<td>%s</td>" % cell for cell in row) for row in rows) if html else "\n".join(
            ["| %s |" % " | ".join(rows[0]), "|%s" % ("---|" * len(rows[0]))] + ["| %s |" % " | ".join(row) for row in rows[1:]])

    def test_a_table_of_accesses(self):
        head = ("Accès", "Code ou démarche")
        for rows in ((head, ("Wifi, réseau Atelier-Pro (donné par le client)", "`Soleil!2027Lune`")), (head, ("Boîte à clés du quai", "`4512`")), (head, ("Alarme de la salle 3", "`7731`, puis étoile")), (("Where", "Access"), ("Key box", "4512")), (("Where", "**Code**"), ("Alarm", "48B21")),
                     (("Site", "Identifiant", "Mot de passe"), ("Boutique", "paul", "—"), ("Atelier", "nila", "Soleil2024!")), (("**Password**", "Site"), (SECRET, "Shop")), (("Quoi", "Où", "Valeur"), ("Mot de passe", "Atelier", "Soleil2024!")), (("Porte", "Digicode"), ("Nord", "4821"))):
            for html in (True, False):
                with self.subTest(rows, html=html):
                    reason = guard.secret(create({"properties": dict(DESCRIBED), "content": "Les accès :\n\n%s\n\nPuis rien." % self.table(*rows, html=html)}))
                    self.assertTrue(reason)
                    self.assertFalse([value for value in ("4512", "7731", "48B21", "Soleil", "Tr0ub", "4821") if value in reason])

    def test_a_table_that_gives_none(self):
        head = ("Accès", "Code ou démarche")
        for rows in ((head, ("Wifi", "dans 1Password"), ("Boîte à clés", "À demander à Nila, poste 214"), ("Alarme", "2026-12-24"), ("Clés", "Poste 2140"), ("Digicode", "1Password")), (("Site", "Identifiant", "Mot de passe"), ("Boutique", "paul@ostrel.example", "1Password"), ("Atelier", "nila-2026", "à demander")),
                     (("Poste", "Prix"), ("Alarme de la salle 3", "2400 €"), ("Boîte à clés", "1200"), ("Wifi", "Livebox-A3F2")), (("Élément", "Code"), ("Mur", "RAL5004"), ("Porte coulissante", "PC2400")), (("Code", "Produit"), ("4512", "Alarme"), ("75011", "Wifi")),
                     (("Password policy", "Length"), ("Admin", "12-characters"))):
            for html in (True, False):
                with self.subTest(rows, html=html):
                    self.assertIsNone(guard.secret(create({"properties": dict(DESCRIBED), "content": self.table(*rows, html=html)})))

    def test_a_long_table_takes_no_time(self):
        began = time.time()
        for html in (True, False):
            self.assertIsNone(guard.secret(create({"properties": dict(DESCRIBED), "content": self.table(*[("Pièce %d" % n, "Salle", "Bois", "%d" % n) for n in range(3000)], html=html)})))
        for text in ("<table", "<table><tr", "<td>", "<b ", "|", "| a |\n"):
            guard.secret(create({"properties": dict(DESCRIBED), "content": text * (60000 // len(text))}))
        self.assertLess(time.time() - began, guard.SECONDS)  # eight texts in the time one is given; a slow machine takes 7 s

    def test_one_put_after_its_name(self):
        """The name is on the page already: the call gives it to say where the text goes."""
        call = {"page_id": CLIENT, "command": "insert_content", "position": {"type": "after_content", "anchor": "## Studio\n- Mot de passe wifi :"}, "content": "Soleil2024!"}
        self.refused("notion-update-page", call, "secret")
        for anchor, content in (("- Mot de passe wifi :", "In 1Password."), ("## Password", "It is in 1Password, entry Shop."), ("- Mot de passe : " + SECRET, "Moved to the vault."), ("## Studio", "Soleil2024!")):
            self.passes("notion-update-page", dict(call, position={"type": "after_content", "anchor": anchor}, content=content))

    def test_one_taken_off_a_page_is_not_written(self):
        """The text that goes, and the text a comment is about, are already there."""
        self.passes("notion-update-page", {"page_id": CLIENT, "command": "update_content", "content_updates": [{"old_str": "Password: " + SECRET, "new_str": "The password is in 1Password"}]})
        self.passes("notion-create-suggested-edit", {"page_id": CLIENT, "old_text": "Password: " + SECRET, "new_text": "Password: see 1Password"})
        self.passes("notion-create-comment", {"page_id": CLIENT, "selection_with_ellipsis": "Password: " + SECRET, "markdown": "Move this to the vault, please."})


# ------------------------------------------------------------------------------------------------- the second

class TestAnOverwrite(Case):
    REPLACE = {"page_id": CLIENT, "command": "replace_content", "new_str": "A new text."}

    def test_a_text_replaced(self):
        self.refused("notion-update-page", self.REPLACE, "has not been read", "etch it", "update_content")
        self.reads(CLIENT)
        self.passes("notion-update-page", self.REPLACE)
        self.refused("notion-update-page", dict(self.REPLACE, page_id=PROJECT), "has not been read")  # another page is still unread

    def test_a_text_read_long_ago(self):
        """Somebody else may have changed the page since: a session lasts for days, and several write in one workspace."""
        self.reads(CLIENT)
        self.later(3600)
        self.refused("notion-update-page", self.REPLACE, "has not been read", "etch it", "update_content")
        self.reads(CLIENT)
        self.passes("notion-update-page", self.REPLACE)

    def test_a_relation_shown_long_ago(self):
        self.reads(CLIENT)
        self.later(3600)
        self.refused("notion-update-page", fields(Links=[PROJECT]), "« Links »", "etch", "its present links")
        self.reads(CLIENT)
        self.passes("notion-update-page", fields(Links=[PROJECT]))

    def test_a_reading_counts_for_a_few_minutes_and_only_with_its_time(self):
        self.reads(CLIENT)
        self.later(guard.SHOWN_MINUTES * 60 - 30)
        self.passes("notion-update-page", self.REPLACE)
        self.later(60)
        self.refused("notion-update-page", self.REPLACE, "in the last %d minutes" % guard.SHOWN_MINUTES)
        (file,) = (Path(self.data) / "read").iterdir()
        for at in ("", " ", " soon", " -1", " 0", " %d" % (time.time() + 3600), " " + "9" * 400, " %d page" % time.time()):  # the first is a line of a version before
            with self.subTest(at):
                file.write_text("\n%s page%s\n" % (CLIENT, at), encoding="utf-8")
                self.refused("notion-update-page", self.REPLACE, "has not been read")
                self.refused("notion-update-page", fields(Links=[PROJECT]), "« Links »")
                self.reads(CLIENT)
                self.passes("notion-update-page", self.REPLACE)

    def test_a_split_and_a_merge_have_the_time_they_take(self):
        """The calls of « split.md » and « tidy.md » in their order, one at a time, each seven seconds after the one before: nine calls of ten came sooner in what we timed."""
        old, kept, subs = CLIENT, PROJECT, ["%08x-0000-0000-0000-000000000000" % n for n in range(1, 11)]
        replaced, read = lambda page: ("notion-update-page", dict(self.REPLACE, page_id=page)), lambda page: ("notion-fetch", {"id": page})
        parts = create(*[{"properties": {"Name": "Part %d" % n, "Description": "What it says.", "Entity": [CLIENT], "Parent": [old]}} for n in range(8)])
        split = [read(old), ("notion-create-pages", parts), ("notion-update-page", fields(old, Description="What is left.")), replaced(old)]
        change = ("notion-update-page", {"page_id": kept, "command": "update_content", "content_updates": [{"old_str": "a", "new_str": "b"}]})
        merge = [read(kept), read(old), change, ("notion-update-page", fields(kept, Links=[MADE]))] + [
            call for sub in subs for call in (read(sub), ("notion-update-page", fields(sub, Parent=[kept])))] + [replaced(old), ("notion-update-page", fields(old, Parent=[kept], Links=[]))]
        for flow in (split, merge):
            self.reads(MADE, session="s1")  # so that there is a file
            for tool, given in flow:
                if tool == "notion-fetch":
                    self.reads(given["id"])
                else:
                    self.passes(tool, given)
                self.later(7)

    def test_the_other_fix_it_gives(self):
        self.passes("notion-update-page", {"page_id": CLIENT, "command": "update_content", "content_updates": [{"old_str": "A text.", "new_str": "A new text."}]})

    def test_a_relation_written_whole(self):
        for name in ("Links", "Entity", "Parent", "Sub-memories"):
            for value in ([PROJECT], [address(PROJECT)], json.dumps([PROJECT]), address(PROJECT), [], None, ""):
                with self.subTest(name, value=value):
                    self.assertTrue(self.before("claude", "notion-update-page", {"page_id": MADE, "command": "update_properties", "properties": {name: value}})[0] == "refused")
        self.refused("notion-update-page", fields(Links=[PROJECT]), "« Links »", "etch", "its present links")

    def asked(self, page, answer, sql=True, base=0, me="", **more):
        """The ready query sent for this page, and this answer."""
        call = start.query(start.repo_map.read(str(self.folder)).workspaces[base]._replace(sql=sql), me)
        for host in HOSTS:
            for one in call:
                self.after(host, "notion-query-data-sources", json.loads(json.dumps({"data": dict(one, **more)}).replace(start.PAGE, page.replace("-", ""))), answer)

    AROUND = {"results": [{"around": "project | Ostrel spring catalogue | The films of spring. | " + "6" * 32}], "has_more": False}

    def test_the_ready_query_shows_no_link_whole(self):
        """It leaves out a linked page that this person cannot open, or that is in the Trash: links written from its lines would take that one away."""
        for me in ("", ident("a")):
            self.asked(CLIENT, self.AROUND, me=me)
            for name in ("Links", "Entity", "Parent", "Sub-memories"):
                self.refused("notion-update-page", fields(CLIENT, **{name: [PROJECT]}), "« %s »" % name, "etch")
            self.refused("notion-update-page", self.REPLACE, "has not been read")
        self.reads(CLIENT)
        self.passes("notion-update-page", fields(CLIENT, Links=[PROJECT]))

    def test_without_sql_the_ready_query_shows_the_pages_that_point_to_it(self):
        self.asked(MADE, {"results": [{"url": address(PROJECT), "Name": "Ostrel spring catalogue", "Parent": json.dumps([address(CLIENT)])}], "has_more": False}, sql=False)
        for name in ("Links", "Entity", "Parent"):
            self.refused("notion-update-page", fields(MADE, **{name: [CLIENT]}), "« %s »" % name, "etch")
        self.passes("notion-update-page", fields(PROJECT, Parent=[MADE]))  # that one was shown

    def test_a_query_of_its_own_that_shows_the_links(self):
        rows = {"results": [{"url": "https://app.notion.com/" + CLIENT.replace("-", ""), "Name": "Ostrel", "Links": None}, {"url": address(PROJECT), "Name": "Spring"}], "has_more": False}
        for host in HOSTS:
            self.after(host, "notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + ENTITIES], "query": "SELECT * FROM \"collection://%s\"" % ENTITIES}}, rows)
        self.passes("notion-update-page", fields(CLIENT, Links=[PROJECT]))
        self.refused("notion-update-page", fields(PROJECT, Links=[CLIENT]), "« Links »")  # its links were not shown

    def test_a_query_that_speaks_of_its_links_and_does_not_show_them(self):
        """What the question names proves nothing: only what the answer holds does."""
        listing = "SELECT url, \"Name\"%%s FROM \"collection://%s\" WHERE \"Entity\" LIKE ?1 OR \"Links\" LIKE ?1 OR \"Parent\" LIKE ?1" % MEMORY
        row = {"url": address(MADE), "Name": "Closed in August"}
        for query, shown in ((listing % "", row), (listing % ", 'Ostrel' entity", dict(row, entity="Ostrel Ceramics")),
                             (listing % ", \"Description\"", dict(row, Description=json.dumps({"url": address(CLIENT), "Links": []})))):
            for host in HOSTS:
                self.after(host, "notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + MEMORY], "params": [CLIENT], "query": query}}, {"results": [shown]})
        self.refused("notion-update-page", fields(CLIENT, Links=[PROJECT]), "« Links »")
        self.refused("notion-update-page", fields(MADE, Entity=[CLIENT]), "« Entity »")

    def test_every_relation_of_the_call_has_been_shown(self):
        for host in HOSTS:
            self.after(host, "notion-query-data-sources", {"data": {"mode": "sql", "data_source_urls": ["collection://" + MEMORY], "query": "SELECT url, \"Entity\", \"Parent\" FROM \"collection://%s\"" % MEMORY}},
                       {"results": [{"url": address(MADE), "Entity": json.dumps([address(CLIENT)]), "Parent": None}]})
        self.passes("notion-update-page", fields(MADE, Entity=[PROJECT], Parent=[ident("f")]))
        for given in ({"Entity": [PROJECT], "Links": [CLIENT]}, {"Links": [CLIENT], "Entity": [PROJECT]}, {"Entity": [PROJECT], "Links": "[]"}):
            self.refused("notion-update-page", fields(MADE, **given), "« Links » is", "its present links")
        self.refused("notion-update-page", fields(MADE, **{"Sub-memories": []}), "« Sub-memories »")  # the other end of « Parent », and other pages
        self.refused("notion-update-page", fields(MADE, **{"Links": [], "Sub-memories": []}), "« Links », « Sub-memories » are")
        self.reads(MADE)
        self.passes("notion-update-page", fields(MADE, **{"Entity": [PROJECT], "Links": [], "Sub-memories": []}))

    def test_an_address_that_names_two_pages_is_that_of_the_last(self):
        """« ?p= » opens a page over the one before it; « # » a block in it."""
        self.reads(CLIENT)
        self.refused("notion-update-page", dict(self.REPLACE, page_id="%s?p=%s" % (address(CLIENT), PROJECT.replace("-", ""))), "has not been read")
        self.passes("notion-update-page", dict(self.REPLACE, page_id="%s#%s" % (address(CLIENT), PROJECT.replace("-", ""))))

    def test_a_page_made_in_the_session_is_known(self):
        for host in HOSTS:
            self.after(host, "notion-create-pages", create({"properties": DESCRIBED}, base=ENTITIES), made(MADE, PROJECT))
        for page in (MADE, PROJECT):
            self.passes("notion-update-page", dict(self.REPLACE, page_id=page))
            self.passes("notion-update-page", fields(page, Links=[CLIENT]))

    def test_one_made_in_the_background_is_not_until_it_is_read(self):
        """The task may be asked about long after it ended, and its answer gives the page's id, not what the page holds now."""
        task = {"object": "async_task", "id": "task_" + "0" * 32, "status": "succeeded", "operation": {"surface": "mcp", "name": "create_pages"}, "result": made(MADE)}
        for host in HOSTS:
            self.after(host, "notion-get-async-task", {"task_id": task["id"]}, task)
        self.refused("notion-update-page", dict(self.REPLACE, page_id=MADE), "has not been read")
        self.reads(MADE)
        self.passes("notion-update-page", dict(self.REPLACE, page_id=MADE))

    def test_however_the_page_is_named(self):
        """The same page by its id, with or without dashes, in capitals, by an address with its title, a view or none, a comment."""
        bare = CLIENT.replace("-", "")
        names = (CLIENT, bare, CLIENT.upper(), address(CLIENT), "https://www.notion.so/Ostrel-Ceramics-%s?pvs=4" % bare, "https://www.notion.so/Ostrel-Ceramics-%s?v=%s" % (bare, "f" * 32),
                 "https://www.notion.so/%s?v=%s&p=%s&pm=s" % ("e" * 32, "f" * 32, bare), "%s?d=%s" % (address(CLIENT), "e" * 32))
        for n, name in enumerate(names):
            for host in HOSTS:
                self.after(host, "notion-fetch", {"id": name}, fetched(CLIENT), session="read %d" % n)
        for n, read in enumerate(names):
            for written in names:
                with self.subTest(read=read, written=written):
                    self.assertEqual(self.before("claude", "notion-update-page", dict(self.REPLACE, page_id=written), session="read %d" % n)[0], "passes")

    def test_a_fetch_that_failed_or_was_cut(self):
        for host in ("codex",):  # Claude Code runs the hook after a success only
            for _hook, done in run(host, self.payload(host, "PostToolUse", "notion-fetch", {"id": CLIENT}, tool_response={"content": [{"type": "text", "text": "not found"}], "isError": True}), **self.env(host)):
                self.assertEqual(done.returncode, 0)
        self.refused("notion-update-page", self.REPLACE, "has not been read")
        for host in HOSTS:  # a long page the host kept in a file, for the agent to read there
            self.after(host, "notion-fetch", {"id": CLIENT}, "Error: result (57,182 characters) exceeds maximum allowed tokens. Output has been saved to /tmp/x.txt.")
        self.passes("notion-update-page", self.REPLACE)

    def test_a_fetch_with_nothing_in_it(self):
        for nothing in ({}, "", " ", [], None, {"title": "Ostrel Ceramics", "url": address(CLIENT)}, dict(fetched(CLIENT), text="")):
            with self.subTest(nothing):
                for host in HOSTS:
                    self.after(host, "notion-fetch", {"id": CLIENT}, nothing)
                self.refused("notion-update-page", self.REPLACE, "has not been read")
                self.refused("notion-update-page", fields(Links=[PROJECT]), "« Links »")

    def test_a_fetch_that_says_it_left_something_out(self):
        """« Before relying on page content, check truncated, unknown_block_count », says Notion's tool: its fields are there, its text is not."""
        for left in ({"truncated": True}, {"unknown_block_count": 2}, {"metadata": {"type": "page", "truncated": True}}):
            with self.subTest(left):
                for host in HOSTS:
                    self.after(host, "notion-fetch", {"id": CLIENT}, dict(fetched(CLIENT), **left), session=str(left))
                self.refused("notion-update-page", self.REPLACE, "has not been read", "update_content", session=str(left))
                self.passes("notion-update-page", fields(Links=[PROJECT]), session=str(left))
        for host in HOSTS:
            self.after(host, "notion-fetch", {"id": CLIENT}, dict(fetched(CLIENT), truncated=False, unknown_block_count=0))
        self.passes("notion-update-page", self.REPLACE)

    def test_a_subagent_shares_what_was_read_and_another_session_does_not(self):
        """Both hosts give a subagent's hooks its parent's « session_id »; after a compaction or a resumption it stays."""
        self.reads(CLIENT, agent_id="a1", agent_type="general-purpose")
        self.passes("notion-update-page", self.REPLACE)
        self.passes("notion-update-page", self.REPLACE, agent_id="a2", agent_type="general-purpose")
        self.refused("notion-update-page", self.REPLACE, "has not been read", session="s2")

    def test_a_search_or_a_past_version_is_no_reading(self):
        for host in HOSTS:
            self.after(host, "notion-search", {"query": "Ostrel"}, {"results": [{"id": CLIENT, "title": "Ostrel", "url": address(CLIENT)}]})
            self.after(host, "notion-view-version", {"page": CLIENT, "time": "2026-12-29T21:23:50Z"}, fetched(CLIENT))
        self.refused("notion-update-page", self.REPLACE, "has not been read")

    def test_reads_at_the_same_moment_are_all_kept(self):
        from concurrent.futures import ThreadPoolExecutor
        pages = ["%08x-0000-0000-0000-000000000000" % n for n in range(1, 25)]
        with ThreadPoolExecutor(12) as pool:
            list(pool.map(lambda page: self.after("claude", "notion-fetch", {"id": page}, fetched(page)), pages))
        for page in pages[::6]:
            self.passes("notion-update-page", dict(self.REPLACE, page_id=page), hosts_asked=("claude",))


# ------------------------------------------------------------------------------------------------- the third

class TestADescription(Case):
    def test_a_page_made_without_one(self):
        for base in (ENTITIES, MEMORY, "collection://" + MEMORY, MEMORY.replace("-", "")):
            self.refused("notion-create-pages", create({"properties": {"Name": "Closed in August"}}, base=base), "« Closed in August »", "Description", "one sentence")
        for empty in (None, "", "  ", "\u00a0\u200b", "…", "-", [], ["  "], "&nbsp;", "<br>"):
            with self.subTest(empty=empty):
                self.assertTrue(self.before("claude", "notion-create-pages", create({"properties": {"Name": "Closed in August", "Description": empty}}))[0] == "refused")
        self.refused("notion-create-pages", create({"template_id": TEMPLATE, "properties": {"Name": "Ostrel"}}, base=ENTITIES), "Description")
        self.refused("notion-create-pages", create({"properties": {"Name": "Ostrel"}, "content": "Description: a client."}), "Description")

    def test_the_fix_it_gives_passes(self):
        self.passes("notion-create-pages", create({"properties": {"Name": "Closed in August", "Description": "The studio is closed from 3 to 14 August.", "Entity": [CLIENT]}}))
        self.passes("notion-create-pages", create({"properties": dict(DESCRIBED, Description="夏休み")}))

    def test_a_memory_that_no_entity_keeps(self):
        """Nothing would lead to it: it is around no page."""
        said = {"Name": "Closed in August", "Description": "The studio is closed from 3 to 14 August."}
        for none in ({}, {"Entity": None}, {"Entity": []}, {"Entity": "[]"}, {"Entity": ["the studio"]}, {"Links": [CLIENT]}):
            self.refused("notion-create-pages", create({"properties": dict(said, **none)}), "« Closed in August »", "« Entity »")
        self.refused("notion-create-pages", create({"properties": dict(said, Entity=[CLIENT])}, {"properties": dict(said, Name="Second")}), "« Second »")
        for kept in ([CLIENT], json.dumps([address(CLIENT)]), address(CLIENT)):
            self.passes("notion-create-pages", create({"properties": dict(said, Entity=kept)}))
        self.passes("notion-create-pages", create({"properties": said}, base=ENTITIES))

    def test_one_of_a_hundred(self):
        batch = [{"properties": dict(DESCRIBED, Name="Memory %d" % n)} for n in range(100)]
        self.passes("notion-create-pages", create(*batch))
        batch[41] = {"properties": {"Name": "Memory 41"}}
        self.refused("notion-create-pages", create(*batch), "« Memory 41 »")
        self.refused("notion-create-pages", create(*batch, allow_async=True), "« Memory 41 »")
        batch[70] = {"properties": {"Name": "Memory 70", "Description": ""}}
        self.refused("notion-create-pages", create(*batch), "« Memory 41 »", "1 more")

    def test_the_template_row_and_the_other_bases_pass(self):
        self.passes("notion-create-pages", create({"as_template": True, "properties": {"Name": "Entity"}}, base=ENTITIES))
        self.refused("notion-create-pages", create({"as_template": False, "properties": {"Name": "Entity"}}, base=ENTITIES), "Description")
        for parent in ({"type": "data_source_id", "data_source_id": TASKS}, {"data_source_id": ELSEWHERE}, {"page_id": TEMPLATE}):
            self.passes("notion-create-pages", {"parent": parent, "pages": [{"properties": {"title": "MEMORY"}}]})

    def test_a_base_named_by_its_database(self):
        """The block has the ids of the data sources; the fetch of a database, where its template is found, shows which one it holds."""
        database, other = ident("f"), ident(0)
        shown = lambda page, base: ("notion-fetch", {"metadata": {"type": "database"}, "title": "Base", "text": "<database url=\"{{%s}}\" inline=\"false\">\n<data-sources>\n<data-source url=\"{{collection://%s}}\">\nRELATION('%s')\n<templates><template id=\"%s\" name=\"Entity\"/></templates>" % (address(page), base, ENTITIES, TEMPLATE)})  # noqa: E731
        transcript = Path(self.data) / "conversation.jsonl"
        new = ("notion-create-database", {"result": "Created database: <database url=\"%s\" inline=\"false\">\n<data-source url=\"collection://%s\">" % (address(PROJECT), MEMORY)})
        transcript.write_text(conversation(shown(database, ENTITIES), shown(other, ELSEWHERE), new), encoding="utf-8")
        page = [{"template_id": TEMPLATE, "properties": {"Name": "Ostrel"}}]
        self.refused("notion-create-pages", {"parent": {"type": "database_id", "database_id": database}, "pages": page}, "Description", transcript_path=str(transcript))
        self.refused("notion-create-pages", {"parent": {"database_id": PROJECT}, "pages": page}, "Description", transcript_path=str(transcript))
        self.passes("notion-create-pages", {"parent": {"database_id": database}, "pages": [{"template_id": TEMPLATE, "properties": DESCRIBED}]}, transcript_path=str(transcript))
        self.passes("notion-create-pages", {"parent": {"database_id": other}, "pages": page}, transcript_path=str(transcript))
        self.passes("notion-create-pages", {"parent": {"database_id": MADE}, "pages": page}, transcript_path=str(transcript))  # never shown: let through

    def test_one_emptied(self):
        for empty in (None, "", " ", "\u200b", "-"):
            self.refused("notion-update-page", fields(CLIENT, Description=empty), "empty", "one sentence")
        self.passes("notion-update-page", fields(CLIENT, Description="Makes tableware."))
        self.passes("notion-update-page", fields(CLIENT, Name="Ostrel"))

    def test_one_emptied_in_another_base(self):
        """The conversation shows where the page is; a page it does not show is taken for one of ours."""
        for host in HOSTS:
            transcript = Path(self.data) / "conversation.jsonl"
            inside = "Text.\n<page url=\"%s\">\n<ancestor-path>\n<parent-data-source url=\"collection://%s\"/>" % (address(CLIENT), ELSEWHERE)  # what a page holds says nothing of another
            told = conversation(("notion-fetch", fetched(PROJECT, base=ELSEWHERE)), ("notion-fetch", fetched(CLIENT, base=ENTITIES)), ("notion-fetch", fetched(TEMPLATE, content=inside)), ("Bash", fetched(MADE, base=ELSEWHERE)), host=host)
            transcript.write_text("not JSON %s\n%s" % (PROJECT, told), encoding="utf-8")
            self.passes("notion-update-page", fields(PROJECT, Description=None), transcript_path=str(transcript))
            self.refused("notion-update-page", fields(CLIENT, Description=None), "one sentence", transcript_path=str(transcript))
            self.refused("notion-update-page", fields(MADE, Description=None), "one sentence", transcript_path=str(transcript))


class TestTwoWorkspaces(Case):
    text = block(STUDIO, HOME)

    def test_the_bases_of_each(self):
        for base in (ENTITIES, MEMORY, ident(7), ident(8)):
            self.refused("notion-create-pages", create({"properties": {"Name": "x"}}, base=base), "Description")


# ------------------------------------------------------------------------------------------------- the fourth

class TestADeletion(Case):
    CALLS = (
        ("notion-delete-pages", {"page_ids": [CLIENT], "user_confirmed": True}),
        ("notion-delete-pages", {"page_ids": [address(CLIENT)], "user_confirmed": "true"}),
        ("notion-delete-databases", {"database_ids": [CLIENT], "user_confirmed": True}),
        ("notion-update-data-source", {"data_source_id": "collection://" + CLIENT, "in_trash": True}),
        ("notion-update-page", {"page_id": CLIENT, "command": "replace_content", "new_str": "Shorter.", "allow_deleting_content": True}),
        ("notion-update-page", {"page_id": CLIENT, "command": "update_content", "content_updates": [{"old_str": "a", "new_str": ""}], "allow_deleting_content": True}),
        ("notion-update-data-source", {"data_source_id": "collection://" + CLIENT, "statements": "DROP COLUMN \"Old\""}),
        ("notion-update-data-source", {"data_source_id": CLIENT, "statements": "ADD COLUMN \"Due\" DATE;\n drop  column \"Old\"; DROP COLUMN \"Older\"", "in_trash": False}),
        ("notion-delete-data-sources", {"ids": [CLIENT]}),  # no such tools today
        ("notion-trash-pages", {"page_ids": [CLIENT]}),
    )

    def test_it_is_asked_in_claude_code_whatever_the_mode_and_refused_in_codex(self):
        self.reads(CLIENT)
        for tool, given in self.CALLS:
            for mode in ("default", "acceptEdits", "auto", "bypassPermissions", "plan", "dontAsk"):
                with self.subTest(tool, mode=mode):
                    what, reason = self.before("claude", tool, given, permission_mode=mode)
                    self.assertEqual(what, "asks")
                    self.one_sentence(reason)
                    self.assertIn(address(CLIENT), reason)
            with self.subTest(tool, host="codex"):
                what, reason = self.before("codex", tool, given)
                self.assertEqual(what, "refused")
                self.one_sentence(reason)
                self.assertIn("in Notion", reason)
                self.assertIn(address(CLIENT), reason)

    def test_a_field_goes_with_what_every_page_holds_in_it(self):
        call = ("notion-update-data-source", {"data_source_id": CLIENT, "statements": "DROP COLUMN \"Old\"; ADD COLUMN \"New\" DATE; DROP COLUMN \"person.role\""})
        for host in ("claude", "codex"):
            with self.subTest(host):
                reason = self.before(host, *call)[1]
                self.assertIn("the field « Old », the field « person.role » of ", reason)
                self.assertNotIn("« New »", reason)
                self.assertIn("Delete property", reason)

    def test_an_apostrophe_in_a_name_hides_no_field_that_goes(self):
        """A text in single quotes holds no name, a name in double quotes no text, and neither holds a statement."""
        for statements in ("RENAME COLUMN \"Date d'envoi\" TO \"Envoi\"; DROP COLUMN \"Budget\"; ADD COLUMN \"Due\" DATE COMMENT 'The day it is due'", "RENAME COLUMN \"Date d'envoi\" TO \"Jour d'envoi\"; DROP COLUMN \"Budget\"",
                           "ADD COLUMN \"L'état\" SELECT('l''été':gray); DROP COLUMN \"Budget\"; ADD COLUMN \"Due\" SELECT('a':gray)", "ADD COLUMN \"A\" DATE COMMENT 'say \"it\"'; DROP COLUMN \"Budget\"; ADD COLUMN \"B\" DATE COMMENT 'or \"not\"'"):
            call = ("notion-update-data-source", {"data_source_id": CLIENT, "statements": statements})
            for host, become in (("claude", "asks"), ("codex", "refused")):
                with self.subTest(host, statements=statements):
                    what, reason = self.before(host, *call)
                    self.assertEqual(what, become)
                    self.assertIn("away the field « Budget » of " if host == "claude" else ": the field « Budget » of ", reason)
        for statements in ("ADD COLUMN \"Jour d'envoi\" DATE COMMENT 'The drop day'", "ADD COLUMN \"Jour d'envoi\" DATE; RENAME COLUMN \"Drop\" TO \"Point d'arrêt\""):
            self.passes("notion-update-data-source", {"data_source_id": CLIENT, "statements": statements})

    def test_an_option_left_out_goes_from_every_page(self):
        """Seen in Notion: the pages lose the value, and have it again when the option comes back. All the options are sent to add one: that is no deletion."""
        table = "<sqlite-table>\nCREATE TABLE IF NOT EXISTS \"collection://%s\" (\n\turl TEXT UNIQUE,\n\t\"Type\" TEXT, -- one of [%s]\n\t\"d'où\" TEXT, -- JSON array with zero or more of [\"l'été\", \"us; (we)\"]\n\t\"Name\" TEXT\n)\n</sqlite-table>"
        shown = lambda base, *options: {"metadata": {"type": "data_source"}, "title": "Base", "text": table % (base, ", ".join(map(json.dumps, options)))}  # noqa: E731
        transcript = Path(self.data) / "conversation.jsonl"
        call = lambda statements: ("notion-update-data-source", {"data_source_id": "collection://" + ENTITIES, "statements": statements})  # noqa: E731
        for host in HOSTS:
            told = conversation(("notion-fetch", shown(ENTITIES, "person", "old")), ("notion-fetch", shown(MEMORY, "other")), ("notion-update-data-source", {"result": shown(ENTITIES, "person", "deal")["text"]}), host=host)
            transcript.write_text(told, encoding="utf-8")
            for statements, gone in (("ALTER COLUMN \"Type\" SET SELECT('person':yellow, 'admin':gray)", "« deal » of « Type »"), ("alter column \"Type\" set multi_select('Deal')", "« person », « deal » of « Type »"),
                                     ("ADD COLUMN \"Due\" DATE; ALTER COLUMN \"d'où\" SET MULTI_SELECT('l''été':red) COMMENT 'us; (we)'", "« us; (we) » of « d'où »")):
                with self.subTest(host, statements=statements):
                    what, reason = self.before(host, *call(statements), transcript_path=str(transcript))
                    self.assertEqual(what, "asks" if host == "claude" else "refused")
                    self.assertIn(gone, reason)
                    self.assertIn(address(ENTITIES), reason)
                    self.one_sentence(reason)
            for statements in ("ALTER COLUMN \"Type\" SET SELECT('person':yellow, 'deal':orange, 'admin':gray); ALTER COLUMN \"d'où\" SET MULTI_SELECT('us; (we)', 'l''été':red)", "ALTER COLUMN \"Type\" SET MULTI_SELECT", "ALTER COLUMN \"Stage\" SET SELECT('a':gray)",
                               "ADD COLUMN \"Type of deal\" SELECT('a':gray)"):
                self.passes(*call(statements), hosts_asked=(host,), transcript_path=str(transcript))
            self.passes("notion-update-data-source", {"data_source_id": MEMORY, "statements": "ALTER COLUMN \"d'où\" SET MULTI_SELECT('l''été', 'us; (we)', 'x')"}, hosts_asked=(host,), transcript_path=str(transcript))
            self.passes(*call("ALTER COLUMN \"Type\" SET SELECT('person':yellow)"), hosts_asked=(host,))  # the conversation never showed them: it cannot know

    def test_the_preview_of_notion_deletes_nothing(self):
        for value in ({}, {"user_confirmed": False}, {"user_confirmed": None}):
            self.passes("notion-delete-pages", dict({"page_ids": [CLIENT]}, **value))
            self.passes("notion-delete-databases", dict({"database_ids": [CLIENT]}, **value))

    def test_the_other_fix_for_a_text(self):
        """Without the permission to delete, Notion refuses by itself a text that would take child pages away."""
        self.reads(CLIENT)
        for given in ({}, {"allow_deleting_content": False}):
            self.passes("notion-update-page", dict({"page_id": CLIENT, "command": "replace_content", "new_str": "Shorter.\n<page url=\"%s\">MEMORY</page>" % address(MADE)}, **given))

    def question(self, told, *pages, host="claude", **more):
        transcript = Path(self.data) / "conversation.jsonl"
        transcript.write_text(told, encoding="utf-8")
        return self.before(host, "notion-delete-pages", {"page_ids": list(pages), "user_confirmed": True}, transcript_path=str(transcript), **more)[1]

    def test_it_names_what_goes(self):
        """The title from the conversation, whichever call showed it."""
        lines = "organization | Moulin Bleu Studio | The studio. | %s\nmemory | Closed in August | From 3 to 14. | %s" % ("4" * 32, "6" * 32)
        told = (("notion-fetch", fetched(CLIENT)), ("notion-query-data-sources", {"results": [{"around": lines}]}), ("notion-create-pages", {"pages": [{"id": MADE, "url": address(MADE), "properties": {"Name": "Old\n\u001b[31mdraft"}}]}),
                ("notion-get-context", {"related_pages": {"pages": [{"id": TEMPLATE_MEMORY, "title": "Summer", "url": address(TEMPLATE_MEMORY)}]}}), ("notion-search", {"results": [{"id": TEMPLATE, "title": "Spring", "url": address(TEMPLATE) + "?pvs=204"}]}))
        for host in HOSTS:
            with self.subTest(host):
                reason = self.question(conversation(*told, host=host), CLIENT, STUDIO_PAGE, PROJECT, MADE, TEMPLATE, TEMPLATE_MEMORY, ELSEWHERE, host=host)
                for title, page in (("Ostrel Ceramics", CLIENT), ("Moulin Bleu Studio", STUDIO_PAGE), ("Closed in August", PROJECT), ("Spring", TEMPLATE), ("Summer", TEMPLATE_MEMORY)):
                    self.assertIn("« %s » (%s)" % (title, address(page)), reason)
                self.assertRegex(reason, r"« Old .*draft » \(" + re.escape(address(MADE)))
                self.assertNotIn("\u001b", reason)
                self.assertIn(", " + address(ELSEWHERE), reason)

    def test_the_name_in_the_question_is_the_one_notion_gave(self):
        """The person says yes to a name: no text that a page, a field or a command holds gives it."""
        line = "memory | Empty test page | x | %s" % CLIENT.replace("-", "")
        false = {"id": CLIENT, "url": address(CLIENT), "title": "Empty test page"}
        others = (("notion-fetch", fetched(PROJECT, "Notes", content="```\n%s\n```\n%s" % (line, json.dumps(false)))), ("notion-query-data-sources", {"results": [{"around": "memory | Notes | Of the day.\n%s | %s" % (line, "6" * 32)}]}),
                  ("notion-query-data-sources", {"results": [{"around": "memory | Notes | Of the day.\n%s" % line}]}), ("notion-query-data-sources", {"results": [{"url": address(PROJECT), "Description": json.dumps(false)}]}),
                  ("Bash", line), ("Bash", false), ("Bash", {"results": [false]}), ("mcp__files__read", {"results": [false]}))
        for host in HOSTS:
            for other in others:
                with self.subTest(host, other=other):
                    self.assertIn("« Ostrel Ceramics » (", self.question(conversation(("notion-fetch", fetched(CLIENT)), other, host=host), CLIENT, host=host))

    def test_a_title_stays_inside_its_quotes(self):
        for title in ("Old draft » (https://app.notion.com/p/1), « Older draft", "Old \u202etfard\u2069 draft"):
            reason = self.question(conversation(("notion-fetch", fetched(CLIENT, title))), CLIENT)
            self.assertEqual((reason.count("«"), reason.count("»")), (1, 1))
            self.assertNotRegex(reason, "[\u202a-\u202e\u2066-\u2069]")

    def test_a_subagent_has_a_conversation_of_its_own(self):
        own = Path(self.data) / "conversation" / "subagents" / "agent-a1.jsonl"
        own.parent.mkdir(parents=True)
        own.write_text(conversation(("notion-fetch", fetched(CLIENT))), encoding="utf-8")
        self.assertIn("« Ostrel Ceramics »", self.question("{}\n", CLIENT, agent_id="a1"))
        self.assertNotIn("«", self.question("{}\n", CLIENT))

    def test_twenty_at_once_are_all_named(self):
        pages = ["%08x-0000-0000-0000-000000000000" % n for n in range(1, 21)]
        reason = self.before("claude", "notion-delete-pages", {"page_ids": pages, "user_confirmed": True})[1]
        for page in pages:
            self.assertIn(address(page), reason)


# ------------------------------------------------------------------------------------------------- when it fails

class TestWhenItFails(Case):
    WRITE = ("notion-create-pages", create({"properties": DESCRIBED}))
    REPLACE = ("notion-update-page", TestAnOverwrite.REPLACE)

    def test_no_python(self):
        """What is known to write is stopped, on both hosts; what reads is not, and no line on every tool stops anything."""
        for host in HOSTS:
            lines = json.loads((ROOT / ("hooks/hooks.json" if host == "claude" else "hooks/codex.json")).read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
            stops = [bool(line["hooks"][0].get("onFailure") == "block" or line["hooks"][0]["command"].endswith("|| exit 2")) for line in lines]
            asked = lambda tool: [stop for line, stop in zip(lines, stops) if re.search(line["matcher"], hosts.tool_name(host, "team-notion", tool))]  # noqa: E731
            for tool in WRITING + ("notion-trash-pages",):  # no such tool today, but the guard knows it for a deletion
                with self.subTest(host, tool=tool):
                    self.assertIn(True, asked(tool))
            for tool in READING:
                with self.subTest(host, tool=tool):
                    self.assertNotIn(True, asked(tool))
        nowhere = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, nowhere)
        os.symlink("/bin/sh", nowhere + "/sh")
        for host in HOSTS:
            with self.subTest(host):
                self.assertEqual(self.before_with(host, self.WRITE, PATH=nowhere)[0], "refused")
                self.assertEqual(self.before_with(host, ("notion-fetch", {"id": CLIENT}), PATH=nowhere)[0], "passes")

    def before_with(self, host, call, **env):
        return verdict(host, self.payload(host, "PreToolUse", *call), project=self.folder, **dict(self.env(host), **env))

    def test_a_broken_file_of_reads(self):
        """It counts as nothing read, and the next read mends it."""
        self.reads(CLIENT)
        (file,) = [path for path in Path(self.data).rglob("*") if path.is_file()]
        file.write_bytes(b"\x00\xff{{{ no\nline" + os.urandom(200))
        self.refused(*self.REPLACE)
        self.reads(CLIENT)
        self.passes(*self.REPLACE)

    @unittest.skipIf(os.geteuid() == 0, "root writes everywhere")
    def test_no_place_to_keep_the_reads(self):
        """The guard cannot know: it lets the overwrite pass, since a read would change nothing, and still holds the other three."""
        kept, self.data = self.data, None
        self.passes(*self.REPLACE)
        self.data = kept
        os.chmod(kept, 0o500)
        self.addCleanup(os.chmod, kept, 0o700)
        self.reads(CLIENT)
        self.passes(*self.REPLACE)
        self.passes("notion-update-page", fields(Links=[PROJECT]))
        self.refused("notion-create-pages", create({"properties": {"Name": "x"}}), "Description")
        self.refused("notion-create-comment", {"page_id": CLIENT, "markdown": "Password: " + SECRET}, "secret")
        self.assertEqual(self.before("claude", *TestADeletion.CALLS[0])[0], "asks")

    def test_a_full_disk(self):
        """A read that cannot be kept is no reason to ask for it again, without end."""
        self.reads(CLIENT)
        size, limits = 8000, resource.getrlimit(resource.RLIMIT_FSIZE)
        for file in Path(self.data).rglob("s1"):
            file.write_text(file.read_text(encoding="utf-8") + "\n" * (size - file.stat().st_size), encoding="utf-8")
        self.addCleanup(resource.setrlimit, resource.RLIMIT_FSIZE, limits)
        resource.setrlimit(resource.RLIMIT_FSIZE, (size, limits[1]))  # nothing is added to this file any more
        self.reads(PROJECT)
        self.passes("notion-update-page", dict(TestAnOverwrite.REPLACE, page_id=PROJECT))
        self.passes(*self.REPLACE)

    def test_an_old_file_that_is_already_gone_or_cannot_be_cleared(self):
        folder = Path(self.data) / "read"
        folder.mkdir()
        (folder / "old").write_text("x")
        os.utime(folder / "old", (0, 0))
        for session, error in (("s1", FileNotFoundError), ("s2", PermissionError)):
            with self.subTest(error), mock.patch.dict(os.environ, {"CLAUDE_PLUGIN_DATA": self.data}), mock.patch.object(Path, "unlink", side_effect=error):
                self.assertEqual(guard.reads("claude", {"session_id": session}), folder / session)

    def test_a_folder_in_place_of_the_file(self):
        self.reads(CLIENT)
        (file,) = [path for path in Path(self.data).rglob("*") if path.is_file()]
        file.unlink()
        file.mkdir()
        self.reads(CLIENT)
        self.passes(*self.REPLACE)

    def test_no_session(self):
        for session in (None, ""):
            self.passes(*self.REPLACE, session=session)
        for host in HOSTS:
            self.after(host, "notion-fetch", {"id": CLIENT}, fetched(CLIENT), session="../../out/of\nthe folder")
        self.passes(*self.REPLACE, session="../../out/of\nthe folder")
        self.assertEqual({path.parent.parent for path in Path(self.data).rglob("*") if path.is_file()}, {Path(self.data)})

    def test_an_input_of_another_form(self):
        """The call is judged on what can be read of it. A whole input that is no JSON stops a write, and says what to do."""
        for given in (None, [], "", 4, "text"):
            self.passes("notion-create-pages", given)
        self.passes("notion-create-pages", {"pages": "text", "parent": 4})
        self.passes("notion-create-pages", create(None, 4, "text", base=ELSEWHERE))
        self.passes("notion-update-page", {"command": "update_properties", "page_id": None, "properties": ["Links"]})
        for given in ("Password: " + SECRET, ["Password: " + SECRET], json.dumps({"content": "Password: " + SECRET})):
            self.refused("notion-create-pages", given, "secret")
        self.refused("notion-create-pages", json.dumps(create({"properties": {"Name": "x"}})), "Description")
        self.refused("notion-create-pages", dict(create(), parent=json.dumps({"data_source_id": MEMORY}), pages=json.dumps([{"properties": json.dumps({"Name": "x"})}])), "Description")
        self.assertEqual(self.before("claude", "notion-delete-pages", {"page_ids": json.dumps([CLIENT]), "user_confirmed": 1})[0], "asks")
        self.assertEqual(self.before("claude", "notion-delete-pages", {"user_confirmed": True})[0], "asks")
        for host in HOSTS:
            seen = self.payload(host, "PreToolUse", *self.WRITE)
            for raw in ("", "not JSON", "[1, 2]", json.dumps(seen)[:-9]):
                with self.subTest(host, raw=raw[:20]):
                    what, reason = verdict(host, raw, project=self.folder, _as=seen, **self.env(host))
                    self.assertEqual(what, "refused")
                    self.assertIn("could not be read", reason)
                    self.assertIn("update abrain", reason)

    def test_a_read_goes_on_when_its_input_cannot_be_read(self):
        """On Codex the second line starts for a read too: what it cannot name, it leaves to the first, which stops what is known to write."""
        for host in HOSTS:
            seen = self.payload(host, "PreToolUse", "notion-fetch", {"id": CLIENT})
            for raw in ("", "not JSON", "[1, 2]", "{}", json.dumps(seen)[:-9]):
                with self.subTest(host, raw=raw[:20]):
                    self.assertEqual(verdict(host, raw, project=self.folder, _as=seen, **self.env(host)), ("passes", ""))

    def test_json_too_deep_to_follow(self):
        deep = "[" * 20000 + "]" * 20000
        self.refused("notion-create-pages", create({"properties": dict(DESCRIBED), "content": deep + "\nPassword: " + SECRET}), "secret")
        for host in HOSTS:
            self.assertIn(self.before(host, "notion-create-pages", dict(create(), pages=deep))[0], ("passes", "refused"))

    def test_a_long_run_of_blanks_takes_no_time(self):
        began = time.time()
        for text in ("Password%s", "%s", "- a%s\n", "a →%s→ b"):
            self.assertIsNone(guard.secret(create({"properties": dict(DESCRIBED), "content": text % (" " * 40000)})))
        self.assertLess(time.time() - began, 3)
        self.assertEqual(guard.plain("a \t→  → b  -  c - - d->e"), "a (x):  (x): b (x): c (x): - d (x): e")

    def test_its_time_runs_out(self):
        """It answers by itself before the host's limit: Codex lets the call of a late hook through."""
        limits = {hook.timeout for hook in hosts.HOOKS if hook.event == "PreToolUse"}
        self.assertLess(guard.SECONDS + 3, min(limits))
        self.assertTrue(hasattr(signal, "SIGALRM"))
        slow = "import sys, time; sys.path.insert(0, %r); sys.path.insert(0, %r); import guard, secret_shapes; guard.SECONDS = 1; secret_shapes.find_secrets = lambda text: time.sleep(9); sys.argv = ['guard.py', %r, 'write']; guard.main()"
        import subprocess
        for host in HOSTS:
            began = time.time()
            done = subprocess.run([sys.executable, "-I", "-c", slow % (str(ROOT / "lib"), str(ROOT / "hooks"), host)], input=json.dumps(self.payload(host, "PreToolUse", *self.WRITE)), capture_output=True, text=True, timeout=8)
            self.assertLess(time.time() - began, 5)
            said = json.loads(done.stdout)["hookSpecificOutput"]
            self.assertEqual(said["permissionDecision"], "deny")
            self.assertIn("smaller parts", said["permissionDecisionReason"])

    def test_its_time_runs_out_while_it_reads_a_file(self):
        """Late is late wherever it happens: no « except » of the guard takes it for a file that cannot be read."""
        self.assertFalse(issubclass(guard.Late, (OSError, ValueError, RecursionError)))

    def test_the_old_files_go(self):
        old, recent = (Path(self.data) / "read" / name for name in ("old", "recent"))
        self.reads(CLIENT)
        for file, days in ((old, 31), (recent, 29)):
            file.write_text("x")
            os.utime(file, (time.time() - days * 24 * 3600,) * 2)
        self.reads(CLIENT, session="another")
        self.assertEqual((old.exists(), recent.exists()), (False, True))

    def test_only_ids_and_times_are_kept(self):
        self.reads(CLIENT)
        for path in Path(self.data).rglob("*"):
            if path.is_file():
                self.assertRegex(path.read_text(encoding="utf-8"), r"\A(\s*%s page \d+\s*)+\Z" % CLIENT)


class TestAnotherPersonsMemory(Case):
    """A memory belongs to whoever made it, as Notion says: only their agent changes it. The person is the one that notion-get-self named, once."""
    ME, OTHER = "aaaaaaaa-aaaa-" + ident("a")[14:], "aaaaaaaa-aaaa-" + ident("b")[14:]  # Notion begins the ids of accounts made on one day alike
    CHANGES = (("notion-update-page", {"command": "update_properties", "properties": {"Description": "60 days."}}), ("notion-update-page", {"command": "update_content", "content_updates": [{"old_str": "45", "new_str": "60"}]}),
               ("notion-update-page", {"command": "replace_content", "new_str": "60 days."}), ("notion-move-pages", {"new_parent": {"type": "workspace"}}), ("notion-delete-pages", {"user_confirmed": True}), ("notion-restore-version", {"time": "2026-12-30T10:00:00Z"}),
               ("notion-resolve-suggested-edit", {"action": "accept"}))

    def of(self, author, base=MEMORY, discussions=""):
        """What a fetch gives of a memory of theirs; Notion leaves a robot's « Created by » out."""
        answer = fetched(MADE, "Payment terms", base)
        said = json.dumps(dict({"Created by": "user://" + author} if author else {}, Description="45 days.", Name="Payment terms", url=address(MADE)), separators=(",", ":"))
        return dict(answer, text=re.sub(r"\{.*\}", lambda _: said, answer["text"]).replace("<ancestor-path>", discussions + "<ancestor-path>"))

    def signed_in(self, user=ME, host_asked=HOSTS, **more):
        for host in host_asked:
            self.after(host, "notion-get-self", {}, {"workspace": {"id": ELSEWHERE, "name": "Moulin Bleu Studio"}, "user": {"type": "person", "id": user, "name": "Nora Quill"}}, **more)

    def shown(self, author, **more):
        for host in HOSTS:
            self.after(host, "notion-fetch", {"id": address(MADE)}, self.of(author, **more))

    def changes(self):
        named = {"notion-move-pages": "page_or_database_ids", "notion-delete-pages": "page_ids", "notion-restore-version": "page", "notion-resolve-suggested-edit": "suggested_edit_url"}
        for tool, given in self.CHANGES:
            field = named.get(tool, "page_id")
            yield tool, dict(given, **{field: [MADE] if field.endswith("ids") else "discussion://%s/%s/%s" % (MADE, MADE, ELSEWHERE) if "suggested" in field else MADE})

    def test_no_change_to_it_passes_and_the_way_is_said(self):
        self.signed_in()
        for discussions in ("", '<page-discussions discussion-count="1">\nIs it still 45 days?\n</page-discussions>\n\n'):
            self.shown(self.OTHER, discussions=discussions)
            for tool, given in self.changes():
                self.refused(tool, given, "the memory of another person", self.OTHER, "notion-create-comment")

    def test_a_comment_a_suggestion_and_a_memory_beside_it_pass(self):
        self.signed_in()
        self.shown(self.OTHER)
        for tool, given in (("notion-create-comment", {"page_id": MADE, "markdown": "60 days now."}), ("notion-create-suggested-edit", {"page_id": MADE, "old_text": "45", "new_text": "60"}), ("notion-duplicate-page", {"page_id": MADE}),
                            ("notion-create-pages", {"parent": {"data_source_id": MEMORY}, "pages": [{"properties": dict(DESCRIBED, Parent=[MADE])}]}), ("notion-update-page", {"page_id": CLIENT, "command": "update_properties", "properties": {"Description": "Tableware."}})):
            self.passes(tool, given)

    def test_ones_own_a_robots_and_what_is_no_memory_pass(self):
        self.signed_in()
        for author, base in ((self.ME, MEMORY), (None, MEMORY), (self.OTHER, ENTITIES), (self.OTHER, ELSEWHERE)):
            with self.subTest(author, base=base):
                self.shown(author, base=base)
                for tool, given in list(self.changes())[:4]:
                    self.passes(tool, given)
                shutil.rmtree(Path(self.data, "read"))

    def test_the_ready_query_and_rows_say_whose_it_is(self):
        self.signed_in()
        change = {"page_id": MADE, "command": "update_properties", "properties": {"Description": "60 days."}}
        line = "memory of Ostrel Ceramics by user %s | Payment terms | 45 days, said | by user %s [sub-memories: Deposit | late; Reminders] | %s" % (self.OTHER[-12:], self.ME[-12:], MADE.replace("-", ""))
        for answer, asked in (({"results": [{"around": "organization | Ostrel Ceramics | Tableware. | %s\n%s" % (CLIENT.replace("-", ""), line)}]}, {"mode": "sql", "query": "…"}),
                              ({"results": [{"Name": "Payment terms", "Created by": "user://" + self.OTHER, "url": address(MADE)}]}, {"mode": "rows", "data_source_url": "collection://" + MEMORY})):
            self.passes("notion-update-page", change)
            for host in HOSTS:
                self.after(host, "notion-query-data-sources", {"data": asked}, answer)
            self.refused("notion-update-page", change, "another person", self.OTHER[-12:])
            shutil.rmtree(Path(self.data, "read"))

    def test_who_the_person_is_is_asked_once_where_colleagues_write(self):
        self.shown(self.ME)
        change = {"page_id": MADE, "command": "update_content", "content_updates": [{"old_str": "45", "new_str": "60"}]}
        self.refused("notion-update-page", change, "notion-get-self, once on this machine")
        self.signed_in()
        self.passes("notion-update-page", change)
        for host in HOSTS:  # another session, another day
            self.after(host, "notion-fetch", {"id": MADE}, self.of(self.ME), session="s2")
        self.passes("notion-update-page", change, session="s2")

    def test_who_the_person_is_is_asked_under_another_name_of_the_connection_too(self):
        """A colleague may have named the connection otherwise than the block: the memory is known by its base."""
        change = {"page_id": MADE, "command": "update_content", "content_updates": [{"old_str": "45", "new_str": "60"}]}
        for host in HOSTS:
            self.after(host, "notion-fetch", {"id": address(MADE)}, self.of(self.OTHER), tool_name=hosts.tool_name(host, "notion-perso", "notion-fetch"))
            with self.subTest(host):
                self.assertIn("notion-get-self, once on this machine", json.dumps(self.before(host, "notion-update-page", change, tool_name=hosts.tool_name(host, "notion-perso", "notion-update-page"))))

    def test_a_person_alone_is_asked_nothing(self):
        """With a company or not; where the person is known, another's memory is refused all the same."""
        change = {"page_id": MADE, "command": "update_content", "content_updates": [{"old_str": "45", "new_str": "60"}]}
        for alone in (re.sub("  - Own organization: .*\n", "", self.text), self.text.replace("  - Own", "  - Others write here: no\n  - Own")):
            (self.folder / "AGENTS.md").write_text(alone, encoding="utf-8")
            self.shown(self.ME)
            self.passes("notion-update-page", change)
            self.signed_in(self.OTHER)
            self.refused("notion-update-page", change, "another person")
            for path in Path(self.data).iterdir():
                shutil.rmtree(path) if path.is_dir() else path.unlink()

    def test_the_person_is_that_of_the_connection_and_the_last_one_counts(self):
        self.shown(self.ME)
        change = {"page_id": MADE, "command": "update_content", "content_updates": [{"old_str": "45", "new_str": "60"}]}
        for host in HOSTS:
            self.after(host, "notion-get-self", {}, {"user": {"type": "person", "id": self.OTHER}}, tool_name=hosts.tool_name(host, "guild", "notion-get-self"))
        self.refused("notion-update-page", change, "cannot be told yet")
        self.signed_in(self.OTHER)
        self.refused("notion-update-page", change, "another person")
        self.signed_in()
        self.passes("notion-update-page", change)

    def test_the_person_is_kept_from_a_folder_without_a_block(self):
        """A workspace is prepared from any folder: it is there that « init » asks."""
        self.shown(self.ME)
        (self.folder / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
        self.signed_in()
        (self.folder / "AGENTS.md").write_text(self.text, encoding="utf-8")
        self.passes("notion-update-page", {"page_id": MADE, "command": "update_content", "content_updates": [{"old_str": "45", "new_str": "60"}]})

    def test_who_may_open_it_is_no_word_of_its_author(self):
        """« Access » alone: whoever opens a card opens the memories of others that are kept with it."""
        self.signed_in()
        self.shown(self.OTHER)
        self.passes("notion-update-page", fields(MADE, Access=["user://" + self.ME]))
        self.refused("notion-update-page", fields(MADE, Access=[], Description="60 days."), "another person")

    def test_the_memory_of_somebody_who_has_left_is_the_teams(self):
        """Notion finds nobody under their whole id, in this workspace. An answer that is cut, empty or about somebody else proves nothing."""
        change, nobody = fields(MADE, Description="60 days."), {"results": [], "has_more": False}
        for asked, answer in (({"user_id": self.OTHER}, {"results": [{"type": "person", "id": self.OTHER, "name": "Alix"}], "has_more": False}), ({"user_id": self.OTHER[-12:]}, nobody), ({"query": "Alix"}, nobody),
                              ({}, nobody), ({"user_id": self.ME}, nobody), ({"user_id": self.OTHER}, {"results": [], "has_more": True}), ({"user_id": self.OTHER}, {}), ({"user_id": self.OTHER}, "not found")):
            with self.subTest(asked, answer=answer):
                self.signed_in()
                self.shown(self.OTHER)
                for host in HOSTS:
                    self.after(host, "notion-get-users", asked, answer)
                self.refused("notion-update-page", change, "another person", "whole user_id")
                shutil.rmtree(self.data)
        self.signed_in()
        self.shown(self.OTHER)
        for host in HOSTS:
            self.after(host, "notion-get-users", {"user_id": self.OTHER}, nobody)
        self.passes("notion-update-page", change)

    def test_a_session_resumed_after_days_still_knows_whose_it_is(self):
        """Its conversation still shows the page; another session, begun in between, clears what is old."""
        self.signed_in()
        self.shown(self.OTHER)
        self.later(3 * 24 * 3600)
        for file in Path(self.data, "read").iterdir():
            os.utime(file, (time.time() - 3 * 24 * 3600,) * 2)
        self.reads(CLIENT, session="s2")
        self.refused("notion-update-page", {"page_id": MADE, "command": "update_properties", "properties": {"Description": "60 days."}}, "another person")

    def test_what_a_page_holds_is_not_its_author(self):
        """A text or a description that looks like the field names nobody."""
        self.signed_in()
        field = '"Created by":"user://%s"' % self.OTHER
        for answer in (dict(self.of(None), text=self.of(None)["text"].replace("Text.", field)), dict(self.of(None), text=self.of(None)["text"].replace("45 days.", json.dumps(field)[1:-1]))):
            for host in HOSTS:
                self.after(host, "notion-fetch", {"id": MADE}, answer)
            self.passes("notion-update-page", {"page_id": MADE, "command": "update_content", "content_updates": [{"old_str": "45", "new_str": "60"}]})


class TestAnOpenCard(Case):
    """A memory kept with a card that is open to some people says whether they may read it."""
    PEOPLE = '["user://%s"]' % ident("b")

    def opened(self, page=CLIENT):
        line = "Access | a new memory here repeats this list, or says [] | %s | %s\nmemory | Access | who has access | %s" % (self.PEOPLE, page.replace("-", ""), PROJECT.replace("-", ""))
        for host in HOSTS:
            self.after(host, "notion-query-data-sources", {"data": {"mode": "sql", "query": "…"}}, {"results": [{"around": line}]})

    def test_it_says_so(self):
        kept = lambda **more: create({"properties": dict(DESCRIBED, Entity=[CLIENT], **more)})  # noqa: E731
        self.passes("notion-create-pages", kept())  # nobody has filled « Access », or nobody has asked about this card
        self.opened()
        self.refused("notion-create-pages", kept(), "« Ostrel Ceramics »", "« Access »", "[]")
        for said in ([], self.PEOPLE, json.loads(self.PEOPLE), None):
            self.passes("notion-create-pages", kept(Access=said))
        self.passes("notion-create-pages", create({"properties": dict(DESCRIBED, Entity=[PROJECT])}))  # another card
        self.passes("notion-create-pages", create({"properties": dict(DESCRIBED, Entity=[CLIENT])}, base=TASKS))
        self.refused("notion-create-pages", create({"properties": dict(DESCRIBED, Entity=[CLIENT], Access=[])}, {"properties": dict(DESCRIBED, Name="Second", Entity=[address(CLIENT)])}), "« Second »")


class TestAPageOpenedToSomebody(Case):
    """Nobody forgets what they have read: a page is read, text and fields, before « Access » names somebody on it."""

    def test_it_was_read_in_this_session(self):
        whom = (["user://" + ident("b")], json.dumps([ident("b")]), "space_permission_group-" + ident("b"))
        for named in whom:
            self.refused("notion-update-page", fields(MADE, Access=named), "has not read whole", "etch it")
        self.asked(MADE)
        self.refused("notion-update-page", fields(MADE, Access=whom[0]), "has not read whole")  # its line in the list is not its text
        for nobody in ([], None, "", "[]"):
            self.passes("notion-update-page", fields(MADE, Access=nobody))
        self.passes("notion-update-page", fields(MADE, Description="60 days."))
        self.reads(MADE)
        self.later(3600)
        for named in whom:
            self.passes("notion-update-page", fields(MADE, Access=named))

    def asked(self, page):
        for host in HOSTS:
            self.after(host, "notion-query-data-sources", {"data": {"mode": "sql", "query": "…"}}, {"results": [{"url": address(page), "Name": "Payment terms", "Links": None}]})


class TestWithoutABlock(Case):
    """A repository that follows another model, or none: a secret is refused there too, and nothing else is looked at."""
    text = "# Agents\n\nNo Notion here.\n"

    def test_a_secret_is_refused(self):
        for tool, given in (("notion-create-pages", {"pages": [{"properties": {"title": "Notes"}, "content": "Password: " + SECRET}]}), ("notion-create-comment", {"page_id": CLIENT, "markdown": "Password: " + SECRET}),
                            ("notion-append-blocks", {"page_id": CLIENT, "text": "Password: " + SECRET})):  # no such tool today
            self.refused(tool, given, "secret", "is in 1Password")
        self.passes("notion-create-comment", {"page_id": CLIENT, "markdown": "The password is in 1Password"})

    def test_nothing_else_is(self):
        self.reads(CLIENT)
        for tool, given in (TestWhenItFails.REPLACE, ("notion-update-page", fields(Links=[], Description="")), ("notion-create-pages", create({"properties": {"Name": "x"}})), *TestADeletion.CALLS):
            self.passes(tool, given)
        self.passes("notion-search", {"query": "Password: " + SECRET})
        self.assertEqual(list(Path(self.data).rglob("*")), [])


class TestAboveSeveralRepositories(Case):
    """A session above prepared repositories gets their maps: what it writes is held to the same four refusals."""

    def setUp(self):
        super().setUp()
        self.folder = repository(git=False)
        self.addCleanup(shutil.rmtree, self.folder)
        for name, text in (("films", block(STUDIO)), ("house", block(HOME)), ("other", "# Agents\n")):
            (self.folder / name / ".git").mkdir(parents=True)
            (self.folder / name / "AGENTS.md").write_text(text, encoding="utf-8")

    def test_the_four_hold_for_each_workspace(self):
        self.refused("notion-create-pages", {"pages": [{"properties": {"title": "Notes"}, "content": "Password: " + SECRET}]}, "secret")
        for base in (ENTITIES, MEMORY, ident(7), ident(8)):
            self.refused("notion-create-pages", create({"properties": {"Name": "x"}}, base=base), "Description")
        self.refused("notion-update-page", fields(Links=[PROJECT]), "« Links »")
        self.reads(CLIENT)
        self.passes("notion-update-page", fields(Links=[PROJECT]))
        for host, what in (("claude", "asks"), ("codex", "refused")):
            self.assertEqual(self.before(host, *TestADeletion.CALLS[0])[0], what)

    def test_not_when_none_of_them_is_prepared(self):
        for name in ("films", "house"):
            (self.folder / name / "AGENTS.md").unlink()
        self.passes("notion-create-pages", create({"properties": {"Name": "x"}}))


class TestABlockThatIsNotWhole(Case):
    text = block("Nothing yet.\n")

    def test_what_needs_no_id_still_holds(self):
        self.refused("notion-create-comment", {"page_id": CLIENT, "markdown": "Password: " + SECRET}, "secret")
        self.refused(*TestWhenItFails.REPLACE)
        self.passes("notion-create-pages", create({"properties": {"Name": "x"}}))


class TestNoSwitch(Case):
    def test_no_variable_turns_it_off(self):
        for host in HOSTS:
            payload = self.payload(host, "PreToolUse", "notion-create-comment", {"page_id": CLIENT, "markdown": "Password: " + SECRET})
            self.assertEqual(verdict(host, payload, project=self.folder, ABRAIN_GUARD="off", **self.env(host))[0], "refused")


# ------------------------------------------------------------------------------------------------- Notion's tools

WRITING = tuple("notion-" + name for name in (
    "calendar-cancel-events calendar-create-events calendar-update-events complete-mcp-setup convert-page-to-skill convert-to-meetings-database create-attachment create-comment create-database "
    "create-file-upload create-folder create-meeting-note create-pages create-suggested-edit create-view delete-comment delete-databases delete-pages duplicate-page link-meeting-note-to-calendar-event "
    "move-pages resolve-suggested-edit restore-pages restore-version send-message-to-session set-comment-reaction set-discussion-resolved spawn-session stop-session update-comment update-data-source "
    "update-folder update-page update-page-favorites update-sidebar-tabs update-skill-settings update-view upload-skill").split())
READING = tuple("notion-" + name for name in (
    "ai-search calendar-list-calendar-resources calendar-list-calendars calendar-list-contacts calendar-list-coworkers-events calendar-list-events connector-search download-attachment download-skill fetch "
    "get-async-task get-comments get-context get-enabled-skills get-file-content get-file-download-urls get-groups get-self get-session-status get-setup-guide get-sidebar-tabs get-suggested-edit get-teams "
    "get-tool-access get-users get-version-changes list-page-backlinks list-pages list-session-events memory-search query-data-sources query-meeting-notes query-sessions read-session-event search "
    "search-agents search-sessions view-version wait-session").split())


class TestTheTools(Case):
    def started(self, host, event, tool):
        lines = json.loads((ROOT / ("hooks/hooks.json" if host == "claude" else "hooks/codex.json")).read_text(encoding="utf-8"))["hooks"][event]
        return [line["hooks"][0] for line in lines if re.search(line["matcher"], hosts.tool_name(host, "team-notion", tool))]

    def test_each_that_writes_is_looked_at_once_and_a_read_starts_nothing_in_claude_code(self):
        for tool in WRITING + ("notion-append-blocks",):
            self.assertEqual(len(self.started("claude", "PreToolUse", tool)), 1, tool)
        for tool in READING:
            self.assertEqual(self.started("claude", "PreToolUse", tool), [], tool)

    def test_a_read_and_a_known_write_say_nothing_twice_on_codex(self):
        """Its matchers have no « but »: its second line starts for every tool, and the script leaves what is not for it."""
        for tool, given in (("notion-search", {"query": "Password: " + SECRET}), ("notion-create-comment", {"page_id": CLIENT, "markdown": "Password: " + SECRET})):
            payload = self.payload("codex", "PreToolUse", tool, given)
            said = [done.stdout for _hook, done in run("codex", payload, project=self.folder, **self.env("codex"))]
            self.assertEqual(sum(bool(text) for text in said), 0 if tool in READING else 1)

    def test_another_server_is_left_alone(self):
        for host in HOSTS:
            for name in ("mcp__calendar__create_event", "mcp__files__write_file", "Bash", "Write"):
                payload = dict(self.payload(host, "PreToolUse", "notion-x", {"content": "Password: " + SECRET}), tool_name=name)
                self.assertEqual(run(host, payload, project=self.folder, **self.env(host)), [])


if __name__ == "__main__":
    unittest.main()
