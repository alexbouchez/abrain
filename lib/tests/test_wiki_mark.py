"""Who wrote a wiki page, in the wiki's property ``Written by`` (packs 3.0.11 company, 3.0.12 personal).

A fetch of a wiki page shows its title and no other property; below another page, not even that it is in a wiki. A query of the
wiki's data source, in rows mode, returns its pages at any depth, a hundred at most and no cursor for the rest, and leaves an empty property
out of its row; a view of it is read page after page, by its cursor. The shapes are those the hosted Notion MCP returned on 26-12-2026 and,
for the cursors and a wiki's own fetch, on 28-12-2026; ids and values are invented. Every test goes through the hooks, and
``test_codex`` runs them all again as Codex does.
"""

import json
import unittest
import uuid

from fixtures import COMPANY, COMPANY_WIKI_DS, PACKS, checks, company_binding, new_id, personal_binding, project, task
import fake_notion_mcp  # noqa: E402
import session  # noqa: E402
import test_hooks  # noqa: E402

TOP, NESTED, DEEP = new_id("ab01"), new_id("ab02"), new_id("ab03")
ENTITY, UNDER_ENTITY, DEEPER_ENTITY = new_id("ab04"), new_id("ab05"), new_id("ab06")
WIKI_PAGE, SECOND, SECOND_DS = new_id("c1c1"), new_id("ab07"), new_id("ab08")
ALL_PAGES, OWN_PAGES, BY_STATUS = new_id("ab10"), new_id("ab11"), new_id("ab12")  # three views of the wiki: no filter, a filter, groups
SOURCES = "## Sources\n- https://example.org/contract.pdf"
TEXT = "Invoices go out on the first working day.\n" + SOURCES
AGENT_LINE, PERSON_LINE = "Written by: Agent", "Written by: Person"


def url(page):
    return "https://app.notion.com/p/%s" % page.replace("-", "")


def collection(source):
    return "collection://%s" % uuid.UUID(source.replace("-", ""))


class WikiCase(test_hooks.HookCase):
    VERSION = "3.0.11"

    def setUp(self):
        super().setUp()
        self.company.update(pack_version=self.VERSION)
        self.company["pages"]["wiki"] = {"page_id": WIKI_PAGE, "data_source_id": COMPANY_WIKI_DS, "title_property": "Page"}
        self.write_binding(self.company)

    # -- what Notion returns
    def show(self, page, title="Invoicing", text=TEXT, path="Example / Main wiki / Billing", above=()):
        """A fetch of a page: under a page of the wiki it names nothing above it, only its place in words."""
        lines = "".join('<%s url="%s" title="%s"/>\n' % (tag, address, (named or ["Main wiki"])[0]) for tag, address, *named in above)
        body = ('Here is the result of "fetch" for the Page with URL %s as of 2026-12-26T10:00:00.000Z:\n<page url="%s">\n<ancestor-path>\n%s'
                '</ancestor-path>\n<properties>\n%s\n</properties>\n<content>\n%s\n</content>\n</page>') % (
                    url(page), url(page), lines, json.dumps({"title": title}), text)
        self.post(COMPANY, "notion-fetch", {"id": page}, test_hooks.as_mcp_content(json.dumps(
            dict({"metadata": {"type": "page"}, "title": title, "url": url(page), "text": body}, **({} if path is None else {"path": path})))))

    def show_wiki(self):
        """A fetch of the wiki's own page: a database, whose views say what each one leaves out."""
        table = {"dataSourceUrl": collection(COMPANY_WIKI_DS), "type": "table", "sorts": [{"direction": "descending", "property": "Last edited"}],
                 "subitemDisplayMode": "show", "subitemFilterScope": "parents"}
        mine = {"simpleFilters": [{"id": "x", "filter": {"type": "property", "property": "Owner", "propertyType": "person", "operator": "person_contains",
                                                         "value": {"type": "relative", "value": "me"}}}]}
        views = ((ALL_PAGES, dict(table, name="All pages")), (OWN_PAGES, dict(table, name="My pages", **mine)),
                 (BY_STATUS, dict(table, name="By status", type="board", groupBy={"property": "Status"})))
        state = {"name": "Main wiki", "schema": {"Page": {"name": "Page", "type": "title"}}, "url": collection(COMPANY_WIKI_DS)}
        text = ('<database url="%s" inline="false">\nThe title of this Database is: Main wiki\n<wiki-home-content>\n</wiki-home-content>\n<ancestor-path>\n'
                '</ancestor-path>\n<data-sources>\n<data-source url="%s" wiki="true" page-url="%s">\n<data-source-state>\n%s\n</data-source-state>\n'
                '</data-source>\n</data-sources>\n<views>\n%s\n</views>\n</database>') % (
                    url(WIKI_PAGE), collection(COMPANY_WIKI_DS), url(WIKI_PAGE), json.dumps(state),
                    "\n".join('<view url="view://%s">\n%s\n</view>' % (uuid.UUID(i.replace("-", "")), json.dumps(b)) for i, b in views))
        self.post(COMPANY, "notion-fetch", {"id": url(WIKI_PAGE)}, test_hooks.as_mcp_content(json.dumps(
            {"metadata": {"type": "database"}, "title": "Main wiki", "url": url(WIKI_PAGE), "text": text})))

    def look(self, rows, view=ALL_PAGES, more=False, cursor=None, columns=("Written by",), address=False, **data):
        """The rows of a view of the wiki, a page of them at a time: the one mode that gives a cursor."""
        named = "%s?v=%s" % (url(WIKI_PAGE), view.replace("-", "")) if address else "view://%s" % uuid.UUID(view.replace("-", ""))
        data = dict({"mode": "view", "view_url": named, "page_size": 100, "filter_properties": list(columns)}, **data)
        if cursor:
            data["start_cursor"] = cursor
        found = [dict({"url": url(p)}, **({"Written by": v} if v else {})) for p, v in rows.items()]
        self.post(COMPANY, "notion-query-data-sources", {"data": data}, test_hooks.as_mcp_content(json.dumps(
            dict({"results": found, "has_more": more}, **({"next_cursor": "page-2"} if more else {})))))

    def ask(self, rows, source=COMPANY_WIKI_DS, columns=("Written by",), more=False, connection=COMPANY, **data):
        """The rows query of a wiki: ``rows``, {page: its Written by, or None}, an empty one left out of its row."""
        data = dict({"mode": "rows", "data_source_url": collection(source), "limit": 100}, **data)
        if columns is not None:
            data["filter_properties"] = list(columns)
        found = [dict({"url": url(p)}, **({"Written by": v} if v else {})) for p, v in rows.items()]
        result = {"results": found, "has_more": more}
        self.post(connection, "notion-query-data-sources", {"data": data}, test_hooks.as_mcp_content(json.dumps(result)))

    def show_entity(self, children=((UNDER_ENTITY, "Notes"),), path="Example / Data / Projects"):
        entry = self.company["databases"]["Projects"]
        row = {"data_source_id": entry["data_source_id"], "database": "Projects", "database_id": entry["database_id"], "title": "Example shop", "path": path,
               "properties": {"Name": "Example shop"}, "content": "\n".join('<page url="%s">%s</page>' % (url(p), t) for p, t in children)}
        self.post(COMPANY, "notion-fetch", {"id": url(ENTITY)}, fake_notion_mcp.row_text(ENTITY, row))

    # -- what the session sends
    def edit(self, page, command="update_content", **more):
        if command == "update_content" and "old" in more:
            more = {"content_updates": [{"old_str": more["old"], "new_str": more["new"]}]}
        elif not more:
            more = {"content_updates": [{"old_str": "first", "new_str": "second"}]}
        return self.guard(COMPANY, "notion-update-page", dict({"page_id": page, "command": command}, **more))

    def mark(self, page, value="Agent", **more):
        return self.edit(page, "update_properties", properties=dict({"Written by": value}, **more))

    def set_mark(self, page, value="Agent"):
        sent = {"page_id": page, "command": "update_properties", "properties": {"Status": "Draft", "Written by": value}}
        self.assertEqual(self.guard(COMPANY, "notion-update-page", sent), ("allow", ""))
        return self.post(COMPANY, "notion-update-page", sent, test_hooks.as_mcp_content(json.dumps({"page_id": page})))

    def make(self, parent, text=TEXT, send=True, page=DEEP, **properties):
        sent = {"parent": parent, "pages": [{"properties": dict({"title": "Refunds"}, **properties), "content": text}]}
        verdict = self.guard(COMPANY, "notion-create-pages", sent)
        note = self.post(COMPANY, "notion-create-pages", sent, test_hooks.as_mcp_content(json.dumps(
            {"pages": [{"id": page, "url": url(page)}]}))) if send and verdict[0] == "allow" else ""
        return verdict, note

    def refused(self, verdict, *words):
        self.assertEqual(verdict[0], "deny", verdict)
        for word in words:
            self.assertIn(word, verdict[1])

    def allowed(self, verdict):
        self.assertEqual(verdict, ("allow", ""))


class TestAPersonsPageByItsProperty(WikiCase):
    """A page a person marked in its properties alone is never edited directly, whatever the session read, or did not read."""

    PATHS = {"nested": {}, "top": {"path": "Example / Main wiki", "above": [("parent-database", url(WIKI_PAGE))]}}

    def every_direct_edit(self, page):
        return [self.edit(page), self.edit(page, "replace_content", new_str=TEXT), self.edit(page, "insert_content", content="More.", position={"type": "end"}),
                self.edit(page, "update_properties", properties={"title": "Other"}), self.edit(page, "apply_template", template_id=new_id("ab0f")),
                self.guard(COMPANY, "notion-delete-pages", {"page_ids": [page]})]

    def test_nobody_looked_so_nothing_is_edited(self):
        for name, shape in self.PATHS.items():
            with self.subTest(name):
                self.show(NESTED, **shape)
                for verdict in self.every_direct_edit(NESTED):
                    self.refused(verdict, "Written by")
                self.allowed(self.guard(COMPANY, "notion-create-suggested-edit", {
                    "page_id": NESTED, "old_text": "first", "new_text": "second"}))
                self.session_id += name

    def test_the_refusal_gives_the_query_that_settles_it(self):
        self.show(NESTED, title="Invoicing")
        reason = self.edit(NESTED)[1]
        self.assertIn("notion-query-data-sources", reason)
        sent = json.JSONDecoder().raw_decode(reason[reason.index('{"data"'):])[0]["data"]
        self.assertEqual((sent["mode"], sent["data_source_url"], sent["filter_properties"]), ("rows", collection(COMPANY_WIKI_DS), ["Written by"]))
        asked = sent["filter"]["filters"][0]
        self.assertEqual((asked["property"], asked["propertyType"], asked["value"]["value"]), ("Page", "title", "Invoicing"))
        # Sent as it is given, it settles it.
        sent.pop("data_source_url"), sent.pop("mode")
        self.ask({NESTED: None}, columns=sent.pop("filter_properties"), **sent)
        self.allowed(self.edit(NESTED))

    def test_a_person_is_known_whatever_the_order_of_the_reads(self):
        fetch, query = (lambda: self.show(NESTED)), (lambda: self.ask({NESTED: "Person", TOP: "Agent"}))
        for name, reads in {"fetch, query": (fetch, query), "query, fetch": (query, fetch), "query, fetch, fetch": (query, fetch, fetch)}.items():
            with self.subTest(name):
                self.session_id = "test-session-" + name.replace(", ", "-")
                for read in reads:
                    read()
                for verdict in self.every_direct_edit(NESTED):
                    self.refused(verdict)
                self.refused(self.edit(NESTED), "notion-create-suggested-edit: the same page_id")
                self.allowed(self.guard(COMPANY, "notion-create-suggested-edit", {
                    "page_id": NESTED, "old_text": "first", "new_text": "second"}))

    def test_an_agents_page_and_an_empty_one_are_edited_as_before(self):
        self.show(NESTED)
        self.show(TOP, **self.PATHS["top"])
        self.ask({NESTED: "Agent", TOP: None})
        self.allowed(self.edit(NESTED))
        self.allowed(self.edit(NESTED, "replace_content", new_str=TEXT))
        self.allowed(self.edit(TOP))
        self.refused(self.edit(TOP, "replace_content", new_str=TEXT), "never the whole text")  # unmarked: it may be a person's, changed by the sentence
        self.ask({TOP: "Import"})  # brought in by a script: its text may be a person's
        self.allowed(self.edit(TOP))
        self.refused(self.edit(TOP, "replace_content", new_str=TEXT), "never the whole text")

    def test_a_column_the_query_did_not_ask_for_says_nothing(self):
        self.show(NESTED)
        self.ask({NESTED: None}, columns=("Status",))
        self.refused(self.edit(NESTED), "Written by", "filter_properties")
        self.ask({NESTED: None}, columns=None)  # every property asked for: an empty one is left out
        self.allowed(self.edit(NESTED))

    def test_a_view_of_the_wiki_shows_it_too(self):
        self.show(NESTED)
        for row in ({"Status": "Active"}, {"Written by": "Person"}):
            self.refused(self.edit(NESTED), "filter_properties")  # a view may hide the column: a row without it says nothing
            self.post(COMPANY, "notion-query-data-sources", {"data": {"mode": "view", "view_url": "%s?v=%s" % (url(WIKI_PAGE), "1" * 32)}},
                      test_hooks.as_mcp_content(json.dumps({"results": [dict(row, url=url(NESTED))], "has_more": False})))
        self.refused(self.edit(NESTED), "notion-create-suggested-edit: the same page_id")

    def test_the_typed_line_still_makes_a_page_its_persons(self):
        self.show(NESTED, text=TEXT + "\n" + PERSON_LINE)
        self.refused(self.edit(NESTED), "notion-create-suggested-edit: the same page_id")
        self.ask({NESTED: None})
        self.refused(self.edit(NESTED), "notion-create-suggested-edit: the same page_id")
        self.ask({NESTED: "Agent"})  # the line and the property disagree: the person's own word holds
        self.refused(self.edit(NESTED), "notion-create-suggested-edit: the same page_id")

    def test_no_session_sets_person_nor_changes_it(self):
        self.show(NESTED)
        self.refused(self.mark(NESTED), "Written by")  # not known yet
        self.ask({NESTED: "Person"})
        for value in ("Agent", "Import", None):
            self.refused(self.mark(NESTED, value), "Person is a person's own mark")
        self.refused(self.guard(COMPANY, "notion-update-page", {"page_id": NESTED, "command": "replace_content", "new_str": TEXT, "allow_deleting_content": True}))
        self.show(TOP, **self.PATHS["top"])
        for author in (None, "Agent"):
            self.ask({TOP: author})
            self.refused(self.mark(TOP, "Person"), "Person is a person's own mark")
        self.refused(self.mark(new_id("ab0e")))  # a page never read
        self.allowed(self.edit(NESTED, "update_properties", properties={"Status": "Active"}))  # its other properties are no text of theirs

    def test_a_named_page_of_the_manual_is_read_first(self):
        """The bootstrap page is a page of a wiki: named by the binding, it could be written unread."""
        readme = self.company["pages"]["readme"]["page_id"]
        self.refused(self.edit(readme), "notion-fetch")
        self.show(readme)
        self.refused(self.edit(readme), "filter_properties")
        self.ask({readme: None})
        self.allowed(self.edit(readme))


class TestWhereAPageIs(WikiCase):
    """A page under an entity's row reads like a page nested in a wiki: nothing above it is named. It has no property to say who
    wrote it, so its text does, as before."""

    def test_a_page_of_an_entity_keeps_its_line(self):
        self.show_entity()
        self.show(UNDER_ENTITY, title="Notes", path="Example / Data / Projects / Example shop", text=TEXT + "\n" + AGENT_LINE)
        self.allowed(self.edit(UNDER_ENTITY))
        self.refused(self.edit(UNDER_ENTITY, "replace_content", new_str=TEXT), "end it with the line")
        self.refused(self.edit(UNDER_ENTITY, old="contract.pdf\n" + AGENT_LINE, new="contract.pdf"), "Leave it as it is")
        for parent in (ENTITY, UNDER_ENTITY):
            self.refused(self.make({"page_id": parent}, send=False)[0], "end it with the line")
            verdict, note = self.make({"page_id": parent}, TEXT + "\n" + AGENT_LINE)
            self.allowed(verdict)
            self.assertEqual(note, "")
        self.allowed(self.edit(DEEP))  # its own page

    def test_a_listed_page_that_sits_elsewhere_is_not_vouched_for(self):
        """A page or a row may list a page that sits in a wiki: its own fetch then gives another place."""
        for number, place in enumerate(("Billing", "My Example shop")):
            self.session_id += str(number)
            self.show_entity()
            self.show(UNDER_ENTITY, title="Notes", path="Example / Main wiki / " + place)
            self.refused(self.edit(UNDER_ENTITY), "filter_properties")

    def test_a_page_whose_place_is_not_said_waits_for_its_query(self):
        self.show(UNDER_ENTITY, title="Notes", path="Example / Data / Projects / Example shop")
        self.refused(self.edit(UNDER_ENTITY), "does not say whether it is in a wiki", "Example shop", "a fetch of the page or row just above it")
        self.allowed(self.make({"page_id": UNDER_ENTITY}, send=False)[0])  # as 0.4.1: a page made below it changes nothing of it
        self.show_entity()
        self.allowed(self.edit(UNDER_ENTITY))

    def test_a_wiki_read_whole_vouches_for_the_pages_it_did_not_return(self):
        self.show(UNDER_ENTITY, title="Notes", path="Example / Notes")
        self.ask({NESTED: "Agent"}, filter={"type": "group", "operator": "and", "filters": []})
        self.refused(self.edit(UNDER_ENTITY))  # a filtered reading proves nothing
        self.ask({NESTED: "Agent"}, more=True)
        self.refused(self.edit(UNDER_ENTITY))  # nor its first rows
        self.ask({NESTED: "Agent", TOP: "Agent"})
        self.allowed(self.edit(UNDER_ENTITY))

    def test_a_wiki_of_more_than_a_hundred_pages_is_read_whole_through_a_view(self):
        """Rows mode stops at a hundred pages and gives no cursor: the refusal says how to go on, and what it says settles the page."""
        for number, address in enumerate((False, True)):
            with self.subTest(address=address):
                self.session_id += str(number)
                title = "Pricing & offers (2027) / draft"  # no filter on it is sure to find the page: the whole wiki is needed
                self.show(UNDER_ENTITY, title=title, path="Example / " + title)
                self.ask({NESTED: "Agent"}, more=True)
                reason = self.edit(UNDER_ENTITY)[1]
                for words in ("notion-fetch the wiki's page", "mode view", "no filter", "start_cursor its next_cursor", "until has_more is false"):
                    self.assertIn(words, reason)
                self.assertNotIn("Follow start_cursor", reason)
                self.look({NESTED: "Agent"}, more=True, address=address)
                self.look({TOP: "Agent"}, cursor="page-2", address=address)
                self.refused(self.edit(UNDER_ENTITY))  # nothing said yet that this view leaves no page out
                self.show_wiki()
                self.look({NESTED: "Agent"}, more=True, address=address)
                self.refused(self.edit(UNDER_ENTITY))
                self.look({TOP: "Agent"}, cursor="page-2", address=address)
                self.allowed(self.edit(UNDER_ENTITY))

    def test_a_persons_page_is_known_by_a_view_as_by_the_rows(self):
        self.show(NESTED)
        self.show_wiki()
        self.look({NESTED: "Person"}, view=OWN_PAGES)  # whatever the view leaves out, what it shows of a page is true
        self.refused(self.edit(NESTED), PERSON_SAID)
        self.session_id += "-empty"
        self.show(DEEP)
        self.show_wiki()
        self.look({DEEP: None})  # an empty one: nobody marked it theirs
        self.allowed(self.edit(DEEP))

    def test_a_page_read_after_the_wiki_may_be_newer_than_that_reading(self):
        self.ask({NESTED: "Agent"})
        self.show(DEEP, title="Notes", path="Example / Main wiki / Billing")
        self.refused(self.edit(DEEP), "filter_properties")
        self.ask({NESTED: "Agent", DEEP: "Person"})
        self.refused(self.edit(DEEP), "notion-create-suggested-edit: the same page_id")

    def test_every_wiki_is_asked(self):
        self.company["wikis"] = {"Delivery": {"page_id": SECOND, "data_source_id": SECOND_DS, "title_property": "Page"}}
        self.write_binding(self.company)
        self.show(NESTED)
        self.refused(self.edit(NESTED), collection(SECOND_DS), collection(COMPANY_WIKI_DS), "all in one turn")
        self.ask({TOP: None})
        self.refused(self.edit(NESTED), collection(SECOND_DS))
        self.assertNotIn(collection(COMPANY_WIKI_DS), self.edit(NESTED)[1])  # read whole since, it does not hold the page
        self.ask({NESTED: "Person"}, source=SECOND_DS)
        self.refused(self.edit(NESTED), "notion-create-suggested-edit: the same page_id")

    def test_the_pages_that_hold_the_brain_need_no_query(self):
        """The commands write the settings page and the containers, wherever they sit: they are pages of no wiki."""
        parent, hubs = new_id("ab10"), new_id("ab11")
        self.company.update(parent_page_id=parent, containers={"Hubs": {"page_id": hubs}})
        self.write_binding(self.company)
        for page in (self.company["pages"]["settings"]["page_id"], parent, hubs):
            self.show(page, title="abrain", text="A page.", path="Example / Data / Projects / Example shop")
            with self.subTest(page):
                self.allowed(self.edit(page))
            self.allowed(self.make({"page_id": page}, "A plain page.", send=False)[0])

    def test_the_wikis_home_is_edited_as_before(self):
        source = {"data_source_id": COMPANY_WIKI_DS, "database_id": WIKI_PAGE}
        self.post(COMPANY, "notion-fetch", {"id": url(WIKI_PAGE)}, test_hooks.as_mcp_content(fake_notion_mcp.database_text(
            WIKI_PAGE, source["data_source_id"], "Main wiki", {"Page": {"name": "Page", "type": "title"}}, views=[])))
        outcomes = []
        for version in ("3.0.10", "3.0.11"):
            self.company["pack_version"] = version
            self.write_binding(self.company)
            outcomes.append(self.edit(WIKI_PAGE))
        self.assertEqual(outcomes[0], outcomes[1])
        self.allowed(outcomes[1])

    def test_a_page_whose_fetch_names_what_is_above_it_is_in_no_wiki(self):
        self.show(NESTED, path="Example", above=[("parent-page", url(new_id("ab0d")), "Example")])
        self.allowed(self.edit(NESTED))
        # Named in part, what is above it proves nothing: the wiki may be higher.
        for number, (path, above) in enumerate((("Example / Main wiki / Billing", [("parent-page", url(new_id("ab0d")), "Billing")]),
                                                (None, [("parent-page", url(new_id("ab0d")), "Example")]),
                                                ("Example / Notes", [("ancestor-2-page", url(new_id("ab0d")), "Example")]))):
            self.session_id += str(number)
            self.show(NESTED, path=path, above=above)
            self.refused(self.edit(NESTED), "does not say whether it is in a wiki")


PERSON_SAID = "notion-create-suggested-edit: the same page_id"


class TestEveryWayToAPersonsPage(WikiCase):
    """A page whose wiki's property says Person, reached each way a session can reach it, is never edited directly: what the session
    does not know for certain counts as unknown."""

    def closed(self, page=NESTED):
        """Not edited before the wiki is asked, nor after: its rows say Person."""
        verdict = self.edit(page)
        self.refused(verdict, "Written by")
        self.assertNotIn(PERSON_SAID, verdict[1])
        for edit in ({}, {"command": "replace_content", "new_str": TEXT}, {"command": "update_properties", "properties": {"title": "Other"}}):
            self.refused(self.edit(page, **edit))
        self.ask({page: "Person"})
        self.refused(self.edit(page), PERSON_SAID)

    def entry(self, page, **changes):
        """An entry as an earlier version wrote it."""
        folder = session.session_dir(self.session_id, self.env()) / "pages"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / (checks.normalize_id(page) + ".json")).write_text(json.dumps(dict({
            "connection": COMPANY, "database": None, "pack_row": False, "properties": {"title": "Invoicing"}, "complete": True, "source": "fetch",
            "deleted": False, "at": "2026-12-26T10:00:00+0100"}, **changes)), encoding="utf-8")

    def test_an_entry_kept_before_the_upgrade(self):
        kept = {"known as a wiki page": {"wiki": True, "marks": []}, "of a wiki recorded no more": {"wiki": True, "wiki_source": checks.normalize_id(SECOND_DS), "author": ""},
                "said outside in another form": {"outside": True, "path": "Example / Main wiki / Billing"}, "a plain page": {"marks": []}}
        for name, entry in kept.items():
            for again in (False, True):  # resumed, with or without a new fetch
                with self.subTest(name, again=again):
                    self.session_id = "test-session-" + "-".join((name + str(again)).split())
                    self.entry(NESTED, **entry)
                    if again:
                        self.show(NESTED)
                    self.closed()

    def test_a_session_open_while_connect_recorded_the_new_pack(self):
        self.company["pack_version"] = "3.0.10"
        self.write_binding(self.company)
        self.show(TOP, title="Billing", path="Example / Main wiki", text='<page url="%s">Invoicing</page>\n' % url(NESTED), above=[("parent-database", url(WIKI_PAGE))])
        self.show(NESTED)
        self.allowed(self.edit(NESTED))
        self.company["pack_version"] = self.VERSION
        self.write_binding(self.company)
        self.show(NESTED)
        self.closed()

    def test_an_old_entry_may_still_be_settled(self):
        """What the refusal asks for is enough, with no new fetch of the page."""
        self.entry(NESTED, wiki=True)
        self.ask({TOP: "Agent"})
        self.allowed(self.edit(NESTED))
        self.session_id += "-row"
        self.entry(NESTED, wiki=True)
        self.show(NESTED, title="Notes", path="Example / Data / Projects / Example shop")
        self.refused(self.edit(NESTED), "Written by")
        self.show_entity(children=((NESTED, "Notes"),))
        self.allowed(self.edit(NESTED))

    def test_a_list_is_no_proof_once_the_page_was_read(self):
        for name, place in {"no place": {"path": None}, "an empty one": {"path": ""}, "another": {}, "one that ends the same": {"path": "Example / Main wiki / Example shop"}}.items():
            for order in ("list first", "page first"):
                with self.subTest(name, order=order):
                    self.session_id = "test-session-" + "-".join((name + " " + order).split())
                    for read in (self.show_entity, lambda: self.show(UNDER_ENTITY, title="Notes", **place))[::1 if order == "list first" else -1]:
                        read()
                    self.closed(UNDER_ENTITY)

    def test_a_list_whose_own_place_is_not_said_is_no_proof(self):
        self.show_entity(path="")
        self.show(UNDER_ENTITY, title="Notes", path="Example / Data / Projects / Example shop")
        self.closed(UNDER_ENTITY)

    def test_a_page_three_levels_down(self):
        self.show(DEEP, title="Refunds", path="Example / Main wiki / Billing / Invoicing")
        self.closed(DEEP)

    def test_a_page_found_by_a_search_and_not_read(self):
        found = {"results": [{"id": NESTED, "title": "Invoicing", "url": url(NESTED), "type": "page", "path": "Example / Main wiki / Billing"}]}
        self.post(COMPANY, "notion-search", {"query": "invoicing"}, test_hooks.as_mcp_content(json.dumps(found)))
        self.refused(self.edit(NESTED), "notion-fetch")
        self.show(NESTED)
        self.closed()

    def test_the_wiki_is_recorded_after_the_page_was_judged(self):
        self.show(NESTED, path="Example / Delivery / Billing", title="Notes")
        self.ask({TOP: "Agent"})
        self.allowed(self.edit(NESTED))
        self.show_entity()
        self.show(UNDER_ENTITY, title="Notes", path="Example / Data / Projects / Example shop")
        self.allowed(self.edit(UNDER_ENTITY))
        self.company["wikis"] = {"Delivery": {"page_id": SECOND, "data_source_id": SECOND_DS, "title_property": "Page"}}
        self.write_binding(self.company)
        self.refused(self.edit(NESTED), collection(SECOND_DS))
        self.refused(self.edit(UNDER_ENTITY), collection(SECOND_DS))
        self.assertNotIn(collection(COMPANY_WIKI_DS), self.edit(UNDER_ENTITY)[1])
        self.ask({NESTED: "Person", UNDER_ENTITY: "Person"}, source=SECOND_DS)
        for page in (NESTED, UNDER_ENTITY):
            self.refused(self.edit(page), PERSON_SAID)

    def test_a_page_moved_during_the_session(self):
        self.show_entity()
        self.show(UNDER_ENTITY, title="Notes", path="Example / Data / Projects / Example shop")
        self.allowed(self.edit(UNDER_ENTITY))
        self.show(UNDER_ENTITY, title="Notes")  # moved into the wiki
        self.closed(UNDER_ENTITY)
        self.show(TOP, path="Example", above=[("parent-page", url(new_id("ab0d")), "Example")])
        self.allowed(self.edit(TOP))
        for path in ("Example", "Example / Main wiki / Billing"):  # what named the pages above it names them no more
            self.show(TOP, path=path)
            self.refused(self.edit(TOP), "Written by")

    def test_an_agents_page_moved_to_another_wiki_is_asked_again(self):
        self.show(NESTED)
        self.ask({NESTED: "Agent"})
        self.allowed(self.edit(NESTED))
        self.show(NESTED, path="Example / Main wiki / Delivery")
        self.closed()

    def test_a_row_of_a_database_that_sits_in_a_wiki(self):
        row, source = new_id("ab12"), new_id("ab13")
        above = [("parent-data-source", collection(source), "Rates"), ("ancestor-2-database", url(new_id("ab14")), "Rates"),
                 ("ancestor-3-database", url(WIKI_PAGE), "Main wiki"), ("ancestor-4-page", url(new_id("ab0d")), "Example")]
        self.show(row, title="Hourly", path="Example / Main wiki / Rates", above=above, text='<page url="%s">Notes</page>\n%s' % (url(NESTED), SOURCES))
        self.allowed(self.edit(row))  # a row belongs to its own database, not to the wiki
        self.show(NESTED, title="Notes", path="Example / Main wiki / Rates / Hourly")
        self.closed()  # what is below it may be the wiki's

    def test_a_row_of_the_brain_whose_database_sits_in_a_wiki(self):
        entry = self.company["databases"]["Projects"]
        self.show(ENTITY, title="Example shop", path="Example / Main wiki / Projects", text='<page url="%s">Notes</page>' % url(UNDER_ENTITY), above=[
            ("parent-data-source", collection(entry["data_source_id"]), "Projects"), ("ancestor-2-database", url(entry["database_id"]), "Projects"),
            ("ancestor-3-database", url(WIKI_PAGE), "Main wiki"), ("ancestor-4-page", url(new_id("ab0d")), "Example")])
        self.show(UNDER_ENTITY, title="Notes", path="Example / Main wiki / Projects / Example shop")
        self.closed(UNDER_ENTITY)

    def test_a_page_with_the_title_of_a_history_page(self):
        title = "History — Example shop (1)"
        self.assertTrue(checks.is_history_title(title, checks.resolve_pack(PACKS["company"], None, PACKS)))
        self.show(NESTED, title=title)
        line = {"command": "insert_content", "content": "- 01-12-2026: called.", "position": {"type": "end"}}
        self.assertEqual(self.edit(NESTED, **line)[0], "deny")
        self.refused(self.edit(NESTED), "history")  # refused as one, whoever wrote it
        self.ask({NESTED: "Person"})
        self.refused(self.edit(NESTED, **line), PERSON_SAID)
        self.show_entity(children=((UNDER_ENTITY, title),))  # an entity's own, as before
        self.show(UNDER_ENTITY, title=title, path="Example / Data / Projects / Example shop", text="- 01-12-2026: opened.")
        self.assertNotIn("filter_properties", self.edit(UNDER_ENTITY, **line)[1])

    def test_the_wiki_its_place_names_is_not_ruled_out_by_a_reading(self):
        """Rows a reading leaves out (a page renamed since, or archived) are no proof against the page's own place."""
        self.company["wikis"] = {"Main wiki": self.company["pages"].pop("wiki")}
        self.write_binding(self.company)
        self.show(NESTED)
        self.ask({}, filter=self.titled("Invoicing"))
        self.refused(self.edit(NESTED), "filter_properties")
        self.assertNotIn('"filter":', self.edit(NESTED)[1])  # asked by its title already: now the whole wiki
        self.ask({TOP: "Agent"})
        self.refused(self.edit(NESTED), "names the wiki Main wiki")

    def titled(self, title):
        return {"type": "group", "operator": "and", "filters": [{"type": "property", "property": "Page", "propertyType": "title",
                                                                 "operator": "string_contains", "value": {"type": "exact", "value": title}}]}

    def test_a_narrower_or_cut_short_reading_rules_no_wiki_out(self):
        """Only the title alone, or no filter at all, with every row given, says that a page is not in a wiki."""
        title, agent = self.titled("Notes")["filters"][0], {"type": "property", "property": "Written by", "propertyType": "select",
                                                            "operator": "enum_is", "value": {"type": "exact", "value": "Agent"}}
        many = {TOP: "Agent", DEEP: "Agent"}
        readings = {
            "a second condition": lambda: self.ask({}, filter={"type": "group", "operator": "and", "filters": [title, agent]}),
            "either condition": lambda: self.ask({}, filter={"type": "group", "operator": "or", "filters": [title, agent]}),
            "a group in the group": lambda: self.ask({}, filter={"type": "group", "operator": "and", "filters": [self.titled("Notes")]}),
            "another condition alone": lambda: self.ask({}, filter={"type": "group", "operator": "and", "filters": [agent]}),
            "another comparison": lambda: self.ask({}, filter={"type": "group", "operator": "and", "filters": [dict(title, operator="string_does_not_contain")]}),
            "a view": lambda: self.ask({}, mode="view", view_url="https://app.notion.com/p/%s?v=%s" % ("a" * 32, "b" * 32)),
            "a view, filtered": lambda: self.ask({}, mode="view", filter=self.titled("Notes")),
            "rows with this title left": lambda: self.ask(many, filter=self.titled("Notes"), more=True),
            "rows left": lambda: self.ask(many, more=True),
            "a view with a filter": lambda: self.look(many, view=OWN_PAGES),
            "a view in groups": lambda: self.look(many, view=BY_STATUS),
            "the first page of a view": lambda: self.look(many, more=True),
            "the last page of a view alone": lambda: self.look(many, cursor="page-2"),
            "the last page of another reading": lambda: (self.look(many, more=True), self.look(many, cursor="page-9")),
            "the archived pages of a view": lambda: self.look(many, archive_status="archived"),
            "more rows not said": lambda: self.answer({"results": []}),
            "a row with no address": lambda: self.answer({"results": [{"Written by": "Person"}], "has_more": False}),
            "a row with no address, by the title": lambda: self.answer({"results": [{"Written by": "Person"}], "has_more": False}, filter=self.titled("Notes")),
            "a row with no address on its first page": lambda: (
                self.answer({"results": [{"Written by": "Person"}], "has_more": True, "next_cursor": "page-2"}, mode="view",
                            view_url="view://%s" % uuid.UUID(ALL_PAGES.replace("-", "")), data_source_url=None, limit=None), self.look(many, cursor="page-2")),
            "a result too long to show": lambda: self.answer("Error: result exceeds maximum allowed tokens. Output has been saved to /tmp/result.txt"),
        }
        for number, (name, read) in enumerate(readings.items()):
            with self.subTest(name):
                self.session_id = "reading-%d" % number
                self.show(NESTED, title="Notes", path="Example / Elsewhere")
                self.show_wiki()
                read()
                self.refused(self.edit(NESTED), "filter_properties")

    def answer(self, result, **data):
        data = {k: v for k, v in dict({"mode": "rows", "data_source_url": collection(COMPANY_WIKI_DS), "limit": 100, "filter_properties": ["Written by"]},
                                      **data).items() if v is not None}
        self.post(COMPANY, "notion-query-data-sources", {"data": data}, test_hooks.as_mcp_content(result if isinstance(result, str) else json.dumps(result)))

    def test_a_list_of_what_is_above_with_a_page_left_out(self):
        """The first word of a place may be the title of two pages: every title is compared, not the top one alone."""
        page = lambda i, title: ("parent-page" if i == 1 else "ancestor-%d-page" % i, url("%032x" % (0xabc0 + i)), title)  # noqa: E731
        for path, titles in (("A / B / A / C", ("C", "A")), ("A / Main wiki / C", ("C", "A")), ("A / B", ("A",)), ("A", ("B", "A")), ("A / B", ("A / B",) * 2)):
            with self.subTest(path=path, titles=titles):
                self.show(NESTED, path=path, above=[page(i, t) for i, t in enumerate(titles, 1)])
                self.refused(self.edit(NESTED), "filter_properties")
        self.show(NESTED, path="A / B / A / C", above=[page(i, t) for i, t in enumerate(("C", "A", "B", "A"), 1)])
        self.allowed(self.edit(NESTED))

    def test_a_row_is_placed_by_the_name_of_its_database_or_of_its_data_source(self):
        """Observed: a place gives one of the two, and a fetch lists both."""
        ancestors = ('<parent-data-source url="collection://1" name="Events"/>\n<ancestor-2-database url="x" title="Log"/>\n<ancestor-3-page url="y" title="Data"/>')
        for path, whole in (("Data / Events", True), ("Data / Log", True), ("Data / Log / Events", False), ("Data", False), ("Data / Other", False), ("", False)):
            with self.subTest(path):
                self.assertEqual(session._whole_chain(ancestors, path), whole)

    def test_a_title_a_wiki_does_not_have(self):
        """The query the refusal gives settles a page that is in no wiki, at one call for each: no whole reading."""
        self.show(NESTED, title="Notes", path="Example / Elsewhere")
        self.ask({TOP: "Agent"}, filter=self.titled("Not"), more=True)
        self.ask({TOP: "Agent"}, filter=self.titled("Other"))
        self.refused(self.edit(NESTED), "filter_properties")
        self.ask({TOP: "Agent"}, filter=self.titled("Notes"))
        self.allowed(self.edit(NESTED))
        self.show(NESTED, title="Notes", path="Example / Elsewhere")  # read again: it may have been renamed since the query
        self.refused(self.edit(NESTED), "filter_properties")
        for title in ("The **bold** one", "A \\*star", "Q&amp;A", '<mention-page url="x"/>'):  # a filter may miss such a title
            self.show(NESTED, title=title, path="Example / Elsewhere")
            self.ask({TOP: "Agent"}, filter=self.titled(title))
            self.refused(self.edit(NESTED), "filter_properties")


class TestTheWikiAPlaceNames(WikiCase):
    """Several wikis, and a nested page whose fetch names nothing above it: its place in words says which one to ask first."""

    def setUp(self):
        super().setUp()
        self.company["wikis"] = {"Delivery": {"page_id": SECOND, "data_source_id": SECOND_DS, "title": "Delivery & Clients", "title_property": "Page"},
                                 "Main wiki": self.company["pages"].pop("wiki")}
        self.write_binding(self.company)

    def test_it_is_asked_first(self):
        for path, first in (("Example / Main wiki / Billing", COMPANY_WIKI_DS), ("Example / Delivery & Clients / Billing", SECOND_DS)):
            self.show(NESTED, path=path)
            reason = self.edit(NESTED)[1]
            sent = json.JSONDecoder().raw_decode(reason[reason.index('{"data"'):])[0]["data"]
            self.assertEqual(sent["data_source_url"], collection(first))
        self.ask({NESTED: None}, source=SECOND_DS)
        self.allowed(self.edit(NESTED))

    def test_a_page_made_below_follows_its_rules_with_no_query(self):
        self.show(NESTED)
        self.refused(self.make({"page_id": NESTED}, TEXT + "\n" + AGENT_LINE)[0], "set Written by to Agent")
        self.refused(self.make({"page_id": NESTED}, "No sources.")[0], "Sources")
        verdict, note = self.make({"page_id": NESTED})
        self.allowed(verdict)
        self.assertIn('"Written by": "Agent"', note)
        self.set_mark(DEEP)
        self.allowed(self.edit(DEEP))
        self.refused(self.edit(NESTED), "Written by")  # the page above it is still nobody's to edit


class TestAPageTheSessionMakes(WikiCase):
    def setUp(self):
        super().setUp()
        self.show(NESTED)
        self.ask({NESTED: "Agent"})

    def test_its_text_has_no_line_and_its_property_is_set_after(self):
        self.refused(self.make({"page_id": NESTED}, TEXT + "\n" + AGENT_LINE)[0], "set Written by to Agent", "notion-update-page")
        self.refused(self.make({"page_id": NESTED}, TEXT + "\n" + PERSON_LINE)[0], "Written by")
        self.refused(self.make({"page_id": NESTED}, "No sources.")[0], "Sources")
        verdict, note = self.make({"page_id": NESTED})
        self.allowed(verdict)
        self.assertIn(url(DEEP), note)
        self.assertIn('"Written by": "Agent"', note)
        self.allowed(self.edit(DEEP))  # its own page: no query
        self.allowed(self.edit(DEEP, "replace_content", new_str=TEXT))
        self.refused(self.edit(DEEP, "insert_content", content=AGENT_LINE), "property Written by")
        self.refused(self.edit(DEEP, "replace_content", new_str=TEXT + "\n" + AGENT_LINE), "property Written by")
        self.refused(self.edit(DEEP, old="contract.pdf", new="contract.pdf\n" + AGENT_LINE), "Written by")
        self.refused(self.mark(DEEP, "Person"), "Person is a person's own mark")
        self.set_mark(DEEP)
        self.show(DEEP, title="Refunds", path="Example / Main wiki / Billing / Invoicing")
        self.allowed(self.edit(DEEP, "replace_content", new_str=TEXT))
        self.ask({DEEP: "Person"})  # a person made it theirs since
        self.refused(self.edit(DEEP), "notion-create-suggested-edit: the same page_id")

    def test_by_the_wikis_data_source_the_create_sets_it(self):
        for parent in ({"data_source_id": COMPANY_WIKI_DS}, {"type": "data_source_id", "data_source_id": COMPANY_WIKI_DS}):
            self.refused(self.make(parent)[0], "takes its properties in the create")
            self.refused(self.make(parent, **{"Written by": "Person"})[0], "Person")
            self.refused(self.make(parent, TEXT + "\n" + AGENT_LINE, **{"Written by": "Agent"})[0], "no line of its text does")
        verdict, note = self.make({"data_source_id": COMPANY_WIKI_DS}, Status="Draft", **{"Written by": "Agent"})
        self.allowed(verdict)
        self.assertEqual(note, "")
        self.allowed(self.edit(DEEP))

    def stop(self, active=False):
        code, out, err = self.run_hook("reply.py", {"hook_event_name": "Stop", "stop_hook_active": active, "last_assistant_message": "Done."})
        self.assertEqual(code, 0, err)
        return json.loads(out) if out.strip() else None

    def test_a_forgotten_property_is_said_once_at_the_end_of_the_turn(self):
        self.assertIsNone(self.stop())
        self.make({"page_id": NESTED})
        held = self.stop()
        self.assertEqual(held["decision"], "block")
        self.assertIn(url(DEEP), held["reason"])
        self.assertIn('"Written by": "Agent"', held["reason"])
        self.assertIsNone(self.stop())  # once per page

    def test_a_property_that_was_set_holds_nothing(self):
        self.make({"page_id": NESTED})
        self.set_mark(DEEP)
        self.assertIsNone(self.stop())

    def test_a_mark_still_being_written_is_not_counted(self):
        self.show(TOP, text=TEXT + "\n" + AGENT_LINE, path="Example / Main wiki", above=[("parent-database", url(WIKI_PAGE))])
        self.ask({TOP: None})
        sent = {"page_id": TOP, "command": "update_properties", "properties": {"Written by": "Agent"}, "allow_async": True}
        self.allowed(self.guard(COMPANY, "notion-update-page", sent))
        self.post(COMPANY, "notion-update-page", sent, test_hooks.as_mcp_content(json.dumps({"task_id": "t1", "status": "pending"})))
        self.refused(self.edit(TOP), "filter_properties")


class TestTheOldLineLeaves(WikiCase):
    def setUp(self):
        super().setUp()
        self.show(NESTED, text=TEXT + "\n" + AGENT_LINE)

    def drop(self, page=NESTED, old="contract.pdf\n" + AGENT_LINE, new="contract.pdf"):
        return self.edit(page, old=old, new=new)

    def test_once_the_property_says_the_same(self):
        self.refused(self.drop(), "filter_properties")  # not asked yet
        self.ask({NESTED: None})
        self.refused(self.drop(), "set Written by to Agent on this page first")
        self.refused(self.edit(NESTED, "replace_content", new_str=TEXT), "set Written by to Agent on this page first")
        self.set_mark(NESTED)
        self.allowed(self.drop())
        self.allowed(self.drop(old="\n" + AGENT_LINE, new=""))
        self.allowed(self.edit(NESTED, "replace_content", new_str=TEXT))
        self.refused(self.drop(new="contract.pdf\n" + PERSON_LINE), "Written by")
        self.refused(self.drop(old=SOURCES + "\n" + AGENT_LINE, new=""), "Sources")  # the sources stay

    def test_the_mark_read_from_the_wiki_is_enough(self):
        self.ask({NESTED: "Agent"})
        self.allowed(self.drop())

    def test_a_property_empty_on_a_page_without_the_line_stays_empty(self):
        self.show(TOP, path="Example / Main wiki", above=[("parent-database", url(WIKI_PAGE))])
        self.ask({TOP: None})
        self.refused(self.mark(TOP), "an empty one says that nobody said")

    def test_a_persons_line_stays(self):
        self.show(TOP, text=TEXT + "\n" + PERSON_LINE, path="Example / Main wiki", above=[("parent-database", url(WIKI_PAGE))])
        for author in (None, "Agent"):
            self.ask({TOP: author})
            self.refused(self.drop(TOP, "contract.pdf\n" + PERSON_LINE), "notion-create-suggested-edit: the same page_id")
            self.refused(self.guard(COMPANY, "notion-create-suggested-edit", {
                "page_id": TOP, "old_text": "contract.pdf\n" + PERSON_LINE, "new_text": "contract.pdf"}), "Written by")
        self.ask({TOP: None})
        self.refused(self.mark(TOP), "Written by")


class TestARowNeverTakesTheLine(WikiCase):
    def make_row(self, database, properties, text):
        return self.guard(COMPANY, "notion-create-pages", {"parent": {"data_source_id": self.company["databases"][database]["data_source_id"]},
                                                           "pages": [{"properties": properties, "content": text}]})

    def test_in_a_database_of_the_brain(self):
        self.allowed(self.make_row("Tasks", task(), "Call the supplier."))
        for line in (AGENT_LINE, "**Written by:** Agent", PERSON_LINE):
            self.refused(self.make_row("Tasks", task(), "Call the supplier.\n" + line), "property Written by")
        self.refused(self.make_row("Projects", project(), AGENT_LINE), "property Written by")

    def test_an_old_line_may_leave_a_row(self):
        page = new_id("ab0c")
        self.fetch(COMPANY, page, "Tasks", task())
        self.refused(self.edit(page, "insert_content", content=AGENT_LINE), "property Written by")
        self.refused(self.edit(page, old="supplier.", new="supplier.\n" + AGENT_LINE), "property Written by")
        self.allowed(self.edit(page, old="supplier.\n" + AGENT_LINE, new="supplier."))
        self.refused(self.edit(page, old="supplier.\n" + PERSON_LINE, new="supplier."), "Written by")


class TestTheQueryIsGivenAhead(WikiCase):
    """A session that writes has the query before it tries the edit, once a page: the refusal would cost it a turn."""

    def shown(self, page=NESTED, **more):
        noted = []
        post, self.post = self.post, lambda *a: noted.append(post(*a)) or noted[-1]
        try:
            self.show(page, **more)
        finally:
            del self.post
        return noted[-1]

    def the_query(self, note):
        return json.JSONDecoder().raw_decode(note[note.index('{"data"'):])[0]["data"]["data_source_url"]

    def test_as_the_skill_loads_for_a_page_read_before(self):
        self.assertEqual(self.shown(), "")  # a session that only reads is told nothing
        self.show_entity()
        self.show(UNDER_ENTITY, title="Notes", path="Example / Data / Projects / Example shop")
        note = self.skill("abrain:ingest")
        self.assertEqual(self.the_query(note), collection(COMPANY_WIKI_DS))
        self.assertEqual(note.count("Written by\"]"), 1)  # the page of the entity needs none
        self.assertNotIn("filter_properties", self.skill("abrain:ingest"))
        self.ask({NESTED: None})
        self.allowed(self.edit(NESTED))

    def test_after_a_fetch_once_a_skill_that_writes_is_loaded(self):
        self.skill("abrain:ingest")
        self.assertEqual(self.the_query(self.shown()), collection(COMPANY_WIKI_DS))
        self.assertEqual(self.shown(), "")
        self.ask({TOP: "Agent"})
        self.assertEqual(self.shown(TOP, path="Example / Main wiki", above=[("parent-database", url(WIKI_PAGE))]), "")  # known already
        self.assertEqual(self.shown(DEEP, title="Mine", text=TEXT + "\n" + PERSON_LINE), "")  # its text says it


class TestARowOfADatabaseOfNoPack(WikiCase):
    """A database a person made, with a property Written by of its own: the line would say it twice."""
    ROW, DATABASE, HELD = new_id("ab20"), new_id("ab21"), new_id("ab22")

    def show_row(self, text="Call them.", **properties):
        row = {"data_source_id": self.HELD, "database": "Suppliers", "database_id": self.DATABASE, "title": "Quillon", "path": "Example / Suppliers",
               "properties": dict({"Name": "Quillon"}, **properties), "content": text}
        self.post(COMPANY, "notion-fetch", {"id": url(self.ROW)}, fake_notion_mcp.row_text(self.ROW, row))

    def takes_no_line(self):
        self.allowed(self.edit(self.ROW, old="Call", new="Write to"))
        for edit in ({"command": "insert_content", "content": AGENT_LINE}, {"command": "replace_content", "new_str": "Call.\n" + AGENT_LINE},
                     {"old": "Call them.", "new": "Call them.\n" + AGENT_LINE}):
            self.refused(self.edit(self.ROW, **edit), "property Written by")
        self.allowed(self.edit(self.ROW, old="Call them.\n" + AGENT_LINE, new="Call them."))

    def test_its_row_showed_the_property(self):
        for value in ("Agent", ""):
            self.session_id += "-" + value
            self.show_row(**{"Written by": value})
            self.takes_no_line()

    def test_its_schema_showed_it(self):
        self.show_row()
        self.allowed(self.edit(self.ROW, "insert_content", content=AGENT_LINE))  # nothing showed it yet
        self.post(COMPANY, "notion-fetch", {"id": url(self.DATABASE)}, test_hooks.as_mcp_content(fake_notion_mcp.database_text(
            self.DATABASE, self.HELD, "Suppliers", {"Name": {"name": "Name", "type": "title"}, "Written by": {"name": "Written by", "type": "select"}}, views=[])))
        self.takes_no_line()

    def test_a_query_of_its_rows_showed_it(self):
        self.show_row()
        self.ask({self.ROW: "Agent"}, source=self.HELD)
        self.takes_no_line()

    def test_a_database_without_it_is_left_alone(self):
        self.show_row(Phone="1")
        for edit in ({"command": "insert_content", "content": AGENT_LINE}, {"old": "Call them.", "new": "Call them.\n" + AGENT_LINE}):
            self.allowed(self.edit(self.ROW, **edit))

    def test_a_workspace_not_rebuilt_yet(self):
        self.company["pack_version"] = "3.0.10"
        self.write_binding(self.company)
        self.show_row(**{"Written by": "Agent"})
        self.allowed(self.edit(self.ROW, "insert_content", content=AGENT_LINE))


class TestAWorkspaceNotRebuiltYet(WikiCase):
    """A binding that names an older pack, or none, is held to what 0.4.1 did: the line, and no query."""
    VERSION = "3.0.10"

    def test_the_line_as_before(self):
        self.show(NESTED)
        self.allowed(self.edit(NESTED))
        self.show(TOP, path="Example / Main wiki", above=[("parent-data-source", collection(COMPANY_WIKI_DS))])
        self.allowed(self.edit(TOP))
        self.refused(self.make({"page_id": TOP}, send=False)[0], "end it with the line")
        verdict, note = self.make({"page_id": TOP}, TEXT + "\n" + AGENT_LINE)
        self.allowed(verdict)
        self.assertEqual(note, "")
        self.allowed(self.make({"data_source_id": COMPANY_WIKI_DS}, TEXT + "\n" + AGENT_LINE)[0])
        self.refused(self.edit(TOP, old="contract.pdf\n" + AGENT_LINE, new="contract.pdf"), "Leave it as it is")
        row = {"parent": {"data_source_id": self.company["databases"]["Tasks"]["data_source_id"]}, "pages": [{"properties": task(), "content": AGENT_LINE}]}
        self.allowed(self.guard(COMPANY, "notion-create-pages", row))
        code, out, err = self.run_hook("reply.py", {"hook_event_name": "Stop", "stop_hook_active": False, "last_assistant_message": "Done."})
        self.assertEqual((code, out), (0, ""), err)

    def test_the_version_is_each_packs_own(self):
        packs = {name: checks.resolve_pack(PACKS[name], None, PACKS) for name in ("company", "personal")}
        for binding, name, versions in ((company_binding, "company", ("3.0.10", "3.0.11")), (personal_binding, "personal", ("3.0.11", "3.0.12"))):
            before, since = versions
            self.assertEqual(checks.marked_wikis(binding(pack_version=before), packs[name]), {})
            self.assertEqual(checks.marked_wikis(binding(pack_version=None), packs[name]), {})  # a binding older than that entry
            self.assertEqual(len(checks.marked_wikis(binding(pack_version=since), packs[name])), 1)


if __name__ == "__main__":
    unittest.main()
