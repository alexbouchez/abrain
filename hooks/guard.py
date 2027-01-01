#!/usr/bin/env python3
"""The guard of what is written to Notion. Six refusals, each with its fix in one sentence, and nothing else:

1. a secret, in anything a tool of Notion writes;
2. the text of a page replaced, or a relation written whole, when this session has not read the page in the last minutes;
3. an entity or a memory without a description, a memory without its entity;
4. a deletion without a person's yes: asked in Claude Code, in every permission mode; refused in Codex, where a hook cannot ask;
5. a change to the memory of another person, whose author is the « Created by » that Notion fills, but for « Access » alone;
6. a memory kept with a page that is open to some people, which does not say whether it is open to them, and a page opened to somebody that this session has not read.

    guard.py <host> write    before a tool known to write: when the guard cannot run, the host stops the call
    guard.py <host> other    before any other tool of Notion, so that a new one that writes is judged too
    guard.py <host> read     after a read or a creation: the ids of the pages now known and whose they are, all that 2, 5 and 6 need

In a repository without an abrain block, it holds the first alone. When it fails or is late, it refuses: Codex lets the call of a late hook through. What it cannot
know passes: in 2, without a folder of its own, a session or room on the disk, since a read would change nothing; in 3, a page made in a base that the conversation never showed,
while a Description emptied on a page it never showed is refused; in 4, options it never showed; in 5, a page whose author no answer showed, that a robot
made, or whose author Notion no longer finds, and, where nobody has said who the person is, a workspace where nobody else writes. It asks Notion nothing. Standard library only.
https://code.claude.com/docs/en/hooks#pretooluse-decision-control, https://learn.chatgpt.com/docs/hooks#pretooluse"""

import contextlib
import json
import re
import signal
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent / "lib"), str(Path(__file__).resolve().parent)]

import hosts  # noqa: E402
import repo_map  # noqa: E402
import start  # noqa: E402

SECONDS = 15  # then it refuses by itself, before the host's own limit (``hosts.HOOKS``)
# How long a page is taken to be as it was shown: a session lasts for days, others write in the same workspace, and a hook asks Notion nothing. A page is split
# within a minute of its reading, and two are merged, ten sub-memories one by one, within three.
SHOWN_MINUTES = 5
# A page keeps its author, however long the session waits: as long as Claude Code keeps a conversation to resume (https://code.claude.com/docs/en/settings-reference#cleanupperioddays).
KEPT_DAYS = 30
RELATIONS = ("links", "entity", "parent", "sub-memories")
CHANGES = "notion-(?:update-page|move-pages|delete-pages|restore-version|resolve-suggested-edit)"  # what changes or takes away a page that is there
BUILT = ("pages", "parent", "properties", "content_updates", "page_ids", "database_ids", "data", "rich_text")  # small models send these as text
NOT_WRITTEN = ("old_str", "old_text", "anchor", "selection_with_ellipsis", "source_url", "upload_token")  # already on the page, or for Notion's own use


class Late(Exception):
    """The guard's time is out. No OSError, as TimeoutError is: it would pass for a file that cannot be read."""


def built(value, name=""):
    """A call's input with its lists and objects as such, those sent as text included."""
    if isinstance(value, str) and name in BUILT and value.lstrip()[:1] in ("{", "["):
        try:
            value = json.loads(value)
        except ValueError:
            return value
    if isinstance(value, dict):
        return {key: built(inner, key) for key, inner in value.items()}
    return [built(inner, name) for inner in value] if isinstance(value, list) else value


def on(value):
    return value not in (None, False)  # « false » sent as text counts: what Notion makes of it is not known


def page_ids(value):
    """The ids of the pages a value names; the view an address opens, the comment or the block it goes to, is none."""
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return repo_map.notion_ids(re.sub(r"(?:[?&][dv]=|#)[0-9A-Fa-f-]+", "", text))


def parts(value):
    """Every object inside a value; what a text holds stays a text."""
    if isinstance(value, dict):
        yield value
    for inner in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        yield from parts(inner)


def answers(value):
    """The objects a tool of Notion answered with: each text of the answer that is JSON as a whole, and what is inside it. The text of a page or of a
    field stays a text, whatever it holds: a person wrote it, or a mail."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):  # words, or an answer that was cut
            return []
    if isinstance(value, list):
        return [one for inner in value if isinstance(inner, (dict, list)) for one in answers(inner)]
    if isinstance(value, dict) and (value.get("type") == "text" or "content" in value):  # as a server sends it
        return answers(value.get("content") or value.get("text"))
    return list(parts(value))


def worded(value):
    """The words of an answer that is no JSON, such as « the result is too long, it is in this file »: one the host keeps for the agent to read there."""
    if isinstance(value, dict):
        return worded(value.get("content") or value.get("text"))
    return "".join(map(worded, value)) if isinstance(value, list) else str(value or "")


SIGN = " (x): "  # sets a value apart from its name, as the shapes read it with all their exceptions: « Password: 1Password », with « : » alone, is refused


def plain(text):
    """A text as it reads on the page: without the escapes of Markdown and HTML, bold, the bar of a quote, the tags inside a line, and the characters nobody sees.
    An arrow, a dash, or a point under another, sets a value apart from its name."""
    import html
    import unicodedata
    text = re.sub(r"<br\b[^<>]*>", "\n", re.sub(r"\\(?=[^A-Za-z0-9\s])", "", text))
    text = html.unescape(re.sub(r"</?(?:span|u|summary|strong|b|em|i|code)\b[^<>]*>|\*\*|(?m:^[ \t]*> )", "", text))
    text = unicodedata.normalize("NFKC", re.sub("[\u00ad\u200b-\u200f\u2060\ufeff]", "", text))
    # A run of blanks is read from its first one alone: from each, a long run takes minutes.
    text = re.sub(r"(?:(?<![ \t])[ \t]+)?(?:[\u2192\u21d2]|[-=]>)[ \t]*|(?<![ \t])[ \t]+[-\u2013\u2014][ \t]+", SIGN, text)
    return re.sub(r"(?m)^([ \t]*)(?:[-*+]|\d{1,3}\.) (.{1,60})\n\1[ \t]+(?:[-*+]|\d{1,3}\.) ", r"\1- \2" + SIGN, text)


# ---------------------------------------------------------------- 1. a secret

def beside(name, value):
    """What a field, or a title, says with what follows it. Only for a value as short as a password: past three words, it is a sentence."""
    name, value = (str(name).strip().split("\n")[-1].strip(" :="), (str(value).strip().split("\n") or [""])[0])
    return [name + SIGN + value, "%s %s" % (name, value)] if name and 0 < len(value.split()) <= 3 else []


def tables(text):
    """What the tables of a text say, a line for each cell: under the head of its column, after the first cell of its row, and where the first cell names what
    has a code and the head says « code », after both."""
    html = [[re.findall(r"(?s)<t[dh][^>]*>(.*?)</t[dh]>", row) for row in table.split("</table>")[0].split("<tr")[1:]] for table in text.split("<table")[1:]]
    markdown = [[]]
    for line in text.split("\n") if "|" in text else ():
        if not line.strip().startswith("|"):
            markdown.append([])
        elif re.search(r"[^\s|:-]", line):
            markdown[-1].append(line.strip().strip("|").split("|"))
    lines = []
    for rows in html + markdown:
        for n, row in enumerate(rows):
            first = re.split(r"[,(:]", row[0])[0] if row else ""
            named = re.match(r"(?i)\W*(?:(wi-?fi)|alarme?\b|bo[îi]tes? [àa] cl[ée]s?|key ?(?:box|safe)|lockbox)", first)
            for column, cell in enumerate(row):
                head = rows[0][column] if n and column < len(rows[0]) else ""
                lines += beside(head, cell) + (beside(first, cell) if column else [])
                if column and named and re.search(r"(?i)\b(?:codes?|pin|acc[èe]s|access|password|mots? de passe)\b", head):
                    lines += beside(("password " if named.group(1) else "access code ") + first, cell)
    return "\n.\n".join(lines)


def written(value, where=""):
    """(where, text) of all that a call writes, and of what only shows together: a field under its name, a title with what follows it, a table's cell."""
    if isinstance(value, dict):
        for name, inner in value.items():
            if name not in NOT_WRITTEN or where.endswith(".properties"):  # a field may have any name
                yield from written(inner, "%s.%s" % (where, name))
        fields = value.get("properties") if isinstance(value.get("properties"), dict) else {}
        for name, inner in fields.items():
            for text in beside(name, ", ".join(map(str, inner)) if isinstance(inner, list) else inner):
                yield "%s.properties.%s" % (where, name), text
        heads = [inner for wanted in ("name", "title", "description") for name, inner in fields.items() if name.lower() == wanted] + [value.get("content") or ""]
        for n, head in enumerate(heads):
            yield from ((where, text) for after in heads[n + 1:] for text in beside(head, after))
        if isinstance(value.get("position"), dict):  # what the page has just before
            yield from ((where, text) for text in beside(value["position"].get("anchor") or "", value.get("content") or ""))
        if isinstance(value.get("rich_text"), list):
            pieces = [part["text"].get("content") for part in value["rich_text"] if isinstance(part, dict) and isinstance(part.get("text"), dict)]
            yield where + ".rich_text", "".join(map(str, pieces))
        if isinstance(value.get("content_updates"), list):
            yield where + ".content_updates", "\n".join(str(edit.get("new_str") or "") for edit in value["content_updates"] if isinstance(edit, dict))
    elif isinstance(value, list):
        for n, inner in enumerate(value):
            yield from written(inner, "%s[%d]" % (where, n))
    elif isinstance(value, str):
        yield where, value
        yield where, tables(value)
    elif isinstance(value, (int, float)):
        yield where, str(value)


def secret(given):
    from secret_shapes import find_secrets
    for where, text in written(given):
        for read in dict.fromkeys((text, plain(text))):
            for kind, near in find_secrets(read)[:1]:
                place = where.strip(".")
                place = " in %s" % place if place and not find_secrets(place) and not find_secrets(plain(place)) else ""
                return "this write holds a secret (%s%s%s): take it out and say where it is kept, as in « the password is in 1Password », and not « Password: 1Password », then send it again." % (kind, place, ", at " + near if near else "")
    return None


# ---------------------------------------------------------------- 2. an overwrite

def reads(host, payload):
    """The file of the pages this session was shown, made if need be: one line for each time, « <id> page <when> » (its text and fields), « <id> links
    <when> » (that relation alone), « <id> by:<user id> <when> » (a memory's author), « <id> open <when> » (its « Access » is filled) or « <user id> gone:<connection> <when> ». None when none can be kept, on a full disk as well: a line is added to know it. Subagents share it, and it outlives a
    compaction: both hosts give their hooks the same « session_id »."""
    folder, session = hosts.data_folder(host), re.sub(r"[^\w-]", "_", str(payload.get("session_id") or ""))[:100]
    if not folder or not session:
        return None
    file = Path(folder, "read", session)
    try:
        if not file.exists():
            file.parent.mkdir(parents=True, exist_ok=True)
            for old in file.parent.iterdir():
                with contextlib.suppress(OSError):  # cleared by another session at the same moment, or it cannot be: this one can still keep its own
                    if old.is_file() and old.stat().st_mtime < time.time() - KEPT_DAYS * 24 * 3600:
                        old.unlink()
        with open(file, "a", encoding="utf-8") as lines:
            lines.write("\n")
        return file
    except OSError:
        return None


def relation(name, value):
    """Whether a field is one of our relations, with its pages or none. Another base may have a field of that name that is no relation."""
    return name.lower() in RELATIONS and (isinstance(value, list) or not str(value or "").strip("[] ") or bool(repo_map.notion_ids(str(value))))


def overwrite(host, tool, given, payload):
    fields = given.get("properties") if isinstance(given.get("properties"), dict) else {}
    if tool != "notion-update-page":
        return None
    replaced = given.get("command") == "replace_content"
    written = [name for name, value in fields.items() if relation(name, value)] if given.get("command") == "update_properties" else []
    file = reads(host, payload) if replaced or written else None
    if not file:
        return None
    lines, now = re.findall(r"(?m)^(\S{36}) (\S+) ([0-9]{1,12})$", file.read_text(encoding="utf-8", errors="replace")), time.time()  # one without its time is of a version before
    known = {what for page, what, when in lines if page in page_ids(given.get("page_id"))[-1:] and 0 <= now - int(when) <= SHOWN_MINUTES * 60}
    unseen = [name for name in written if name.lower() not in known]
    if "page" in known or not replaced and not unseen:
        return None
    if replaced:
        return ("this page has not been read whole in the last %d minutes and its whole text would be replaced, with what others may have changed since: fetch it, then send this again "
                "from the text it has now, or change one passage with update_content." % SHOWN_MINUTES)
    return ("%s %s written whole and no answer of the last %d minutes has shown what the page has there, so its present links would be lost: fetch the page, then send its present links "
            "and the new ones together." % (", ".join("« %s »" % name for name in unseen), "are" if unseen[1:] else "is", SHOWN_MINUTES))


def remember(host, tool, given, payload, found):
    """Keep what this call showed or made. A page's relation has been shown when an answer held it, never because a question named it."""
    if isinstance(payload.get("tool_response"), dict) and on(payload["tool_response"].get("isError")):
        return
    known, shown = [], answers(payload.get("tool_response"))
    if tool == "notion-fetch":
        if not (shown[0].get("text") if shown else re.search(r"\w \w", worded(payload.get("tool_response")))):  # an answer with nothing in it shows no page
            return
        cut = any(on(one.get("truncated")) or one.get("unknown_block_count") for one in shown)  # Notion says so itself: its fields are there, not all its text
        known = [(page, what) for named in [given.get("id")] + [one.get("url") for one in shown[:1]] for page in page_ids(named)[-1:] for what in (RELATIONS if cut else ("page",))]
    elif tool == "notion-query-data-sources":
        # The ready query shows no page's links whole: it leaves out those that this person cannot open.
        known = [(page, name.lower()) for row in shown for name, value in row.items() if relation(name, value) for page in page_ids(row.get("url"))]
        known += [(repo_map.notion_id(page), "open") for row in shown for page in re.findall(r"(?m)^Access \| .* \| ([0-9a-f]{32})$", str(row.get("around") or ""))]
    elif tool == "notion-get-users":  # one person asked for by their whole id, whom Notion does not find: they are in this workspace no more
        gone = repo_map.notion_ids(str(given.get("user_id")))[:1] if shown and shown[0].get("results") == [] and not on(shown[0].get("has_more")) else []
        known = [(who, "gone:" + hosts.connection(payload["tool_name"])) for who in gone]
    else:  # pages made; those of a background task are read first, since its answer may be asked for long after
        known = [(page, "page") for done in shown if isinstance(done.get("pages"), list) for one in parts(done["pages"]) for page in page_ids([one.get("id"), one.get("url")])]
    known += authors(tool, given, shown, found)
    file = reads(host, payload) if known else None
    if file:
        try:
            with open(file, "a", encoding="utf-8") as lines:  # added in one go: several reads may end at once
                lines.write("".join("\n%s %s %d" % (*one, time.time()) for one in dict.fromkeys(known)) + "\n")
        except OSError:
            pass


# ---------------------------------------------------------------- 5. another person's memory

def authors(tool, given, shown, found):
    """[(page, « by:<user id> »)] for the memories of our bases that this answer shows with their author; the end of the id in the ready query. Of a robot,
    a fetch and rows show nothing, and the ready query leaves it out."""
    bases, by = {workspace.memory for workspace in repo_map.workspaces(found)}, []
    if tool == "notion-fetch":
        for one in shown[:1]:
            head = re.search(r'<parent-data-source url="collection://([^"]+)"(?s:.*?)<properties>\n\{.*?"Created by":"user://([0-9a-f-]{36})"', str(one.get("text") or ""))
            by = [(page, head.group(2)) for page in page_ids(one.get("url"))[-1:]] if head and repo_map.notion_id(head.group(1)) in bases else []
    elif tool == "notion-query-data-sources":
        asked = given.get("data") if isinstance(given.get("data"), dict) else {}
        for row in shown:
            by += re.findall(r"(?m)^[^|\n]* by user ([0-9a-f]{12}) \| .* \| ([0-9a-f]{32})$", str(row.get("around") or ""))
        by = [(repo_map.notion_id(page), user) for user, page in by]
        if repo_map.notion_id(str(asked.get("data_source_url"))) in bases:
            by += [(page, user) for row in shown for user in re.findall(r"^user://([0-9a-f-]{36})", str(row.get("Created by") or "")) for page in page_ids(row.get("url"))]
    return [(page, "by:" + user) for page, user in by]


def signed_in(host, payload):
    """Keep who the person is, for good: whoever is signed in to this connection. The hooks ask Notion nothing, and a person alone is not made to ask."""
    folder, ids = hosts.data_folder(host), [one["user"].get("id") for one in answers(payload.get("tool_response")) if isinstance(one.get("user"), dict) and one["user"].get("type") == "person"]
    known = start.people(host)
    if folder and ids and known.get(hosts.connection(payload["tool_name"])) != ids[0]:
        with contextlib.suppress(OSError):
            Path(folder).mkdir(parents=True, exist_ok=True)
            Path(folder, "people.json").write_text(json.dumps(dict(known, **{hosts.connection(payload["tool_name"]): ids[0]})), encoding="utf-8")


def theirs(host, tool, given, payload, found):
    file = reads(host, payload) if re.fullmatch(CHANGES, tool) else None
    if not file:
        return None
    fields, seen, here = given.get("properties"), file.read_text(encoding="utf-8", errors="replace"), hosts.connection(payload["tool_name"])
    if tool == "notion-update-page" and given.get("command") == "update_properties" and isinstance(fields, dict) and [name.lower() for name in fields] == ["access"]:
        return None  # who may open it is no word of its author's; Notion says who may decide it
    known, gone = dict(re.findall(r"(?m)^(\S{36}) by:(\S+) ", seen)), [who for who, where in re.findall(r"(?m)^(\S{36}) gone:(\S+) ", seen) if where == here]
    pages = page_ids([given.get(name) for name in ("page_id", "page_ids", "page_or_database_ids", "page", "suggested_edit_url")])
    me, by = start.people(host).get(here, ""), [known[page] for page in pages if page in known and not any(who.endswith(known[page]) for who in gone)]
    shared = {hosts.tool_name(host, w.connection, ""): w.others for w in repo_map.workspaces(found)}
    if not me and by and shared.get(here, any(shared.values())):  # a connection that the block does not name, as a colleague may call theirs, is taken for a shared one
        return "colleagues write here too, and whose memory this is cannot be told yet: call notion-get-self, once on this machine, then send this again."
    other = next((user for user in by if me and not me.endswith(user)), None)
    return other and ("this is the memory of another person (user %s; notion-get-users names them), and its author alone changes it. Leave it as it is, and say what would change and why "
                      "in a comment on it that mentions them (notion-create-comment). They have left if notion-get-users, asked for their whole user_id, finds nobody: then send this again." % other)


# ---------------------------------------------------------------- 6. an open card

def opened(host, tool, given, payload, found):
    """A page that would be open to more people: read before, whatever its description says, since nobody forgets what they have read."""
    fields = given.get("properties") if tool == "notion-update-page" and isinstance(given.get("properties"), dict) else {}
    people = next((str(value or "") for name, value in fields.items() if name.lower() == "access"), "")
    file = reads(host, payload) if repo_map.notion_ids(people) else None
    if file and not re.findall(r"(?m)^%s page " % (page_ids(given.get("page_id")) or ["?"])[-1], file.read_text(encoding="utf-8", errors="replace")):
        return "this would open to somebody a page that this session has not read whole: its text may say what its description does not. Fetch it, and leave it closed, or split it, if something there is not for them. Then send this again."
    return None


def unsaid(host, tool, given, payload, found):
    file = reads(host, payload) if tool == "notion-create-pages" and {w.memory for w in repo_map.workspaces(found)}.intersection(page_ids(given.get("parent"))) else None
    if not file:
        return None
    cards = set(re.findall(r"(?m)^(\S{36}) open ", file.read_text(encoding="utf-8", errors="replace")))
    for page in given.get("pages") or []:
        fields = page.get("properties") if isinstance(page, dict) and isinstance(page.get("properties"), dict) else {}
        if cards.intersection(page_ids(fields.get("Entity"))) and not any(name.lower() == "access" for name in fields):
            return ("%s is kept with a page that is open to some people: say in « Access » whether they may read it. [] keeps it closed: for a price, a margin or a contract, for the pay, the health or the private life of somebody, "
                    "for what was told in confidence or is the client's to announce, and in doubt. Otherwise the list that the ready query gives. Then send this again." % (quoted(fields["Name"]) if fields.get("Name") else "a page"))
    return None


# ---------------------------------------------------------------- 3. a description, and the entity of a memory

def told(payload, *pages):
    """What the tools of Notion answered where one of these pages is named, in the conversation, a subagent's own last. The host keeps it, so that abrain
    has nothing of Notion to keep: a title, a base. It may lack the last seconds (https://code.claude.com/docs/en/hooks#common-input-fields)."""
    whole, ids, calls = str(payload.get("transcript_path") or ""), [form.encode() for page in pages for form in (page, page.replace("-", ""))], set()
    own = Path(re.sub(r"\.jsonl$", "", whole), "subagents", "agent-%s.jsonl" % payload["agent_id"]) if whole and payload.get("agent_id") else ""
    for file in (whole, own):
        try:
            with open(file, "rb") as lines:
                for line in lines:  # read once, whatever is asked: it may be of several hundred megabytes
                    if (b'"tool_use' in line or b"McpToolCall" in line) and (b'"tool_use"' in line and b"notion" in line or any(ident in line for ident in ids)):
                        try:
                            found = list(parts(json.loads(line)))
                        except (ValueError, RecursionError):
                            continue
                        calls.update(part.get("id") for part in found if part.get("type") == "tool_use" and hosts.notion_tool(str(part.get("name"))))
                        for part in found:  # Claude Code keeps the call and its answer apart, Codex together
                            if part.get("tool_use_id") in calls or part.get("type") == "McpToolCall" and re.match("notion[-_]", str(part.get("tool"))):
                                yield from answers(part.get("content") or part.get("result"))
        except OSError:
            pass


def home(payload, ident):
    """The base a page sits in, or a database holds, as the head of an answer last said it; None when none did."""
    bare = ident.replace("-", "")
    shape = (r'[^<]*(?:<page url="[^"]*%s[^"]*"[^>]*>\s*<ancestor-path>\s*<parent-data-source url="[^"]*?|(?s:<database url="[^"]*%s[^"]*".*?))collection://([0-9A-Fa-f-]+)') % (bare, bare)
    found = [seen for one in told(payload, ident) for seen in [re.match(shape, str(one.get("text") or one.get("result") or ""))] if seen]
    return repo_map.notion_id(found[-1].group(1)) if found else None


def said(value):
    return bool(re.search(r"[^\W_]", plain(re.sub(r"<[^>]*>", "", str(value or "")))))


def undescribed(tool, given, payload, found):
    bases = {base for workspace in repo_map.workspaces(found) for base in (workspace.entities, workspace.memory)}
    if tool == "notion-create-pages":
        parent = page_ids(given.get("parent"))
        if isinstance(given.get("parent"), dict) and given["parent"].get("database_id"):  # the block has the ids of the data sources alone
            parent += [home(payload, database) for database in parent]
        rows = [page for page in given.get("pages") or [] if isinstance(page, dict) and not on(page.get("as_template"))] if bases.intersection(parent) else []
        fields = [page.get("properties") if isinstance(page.get("properties"), dict) else {} for page in rows]
        bare = [one for one in fields if not any(name.lower() == "description" and said(value) for name, value in one.items())]
        if bare:
            return "%s has no Description%s: add one sentence that says what it is, since an entity and a memory are found by it, then send this again." % (
                quoted(bare[0]["Name"]) if bare[0].get("Name") else "a page", " (and %d more)" % (len(bare) - 1) if bare[1:] else "")
        alone = [one for one in fields if not any(name.lower() == "entity" and page_ids(value) for name, value in one.items())] if {workspace.memory for workspace in repo_map.workspaces(found)}.intersection(parent) else []
        if alone:
            return "%s is kept with no entity, and nothing would lead to it: give in « Entity » the id of the one it is about, then send this again." % (quoted(alone[0]["Name"]) if alone[0].get("Name") else "a memory")
    if tool == "notion-update-page" and bases and given.get("command") == "update_properties" and isinstance(given.get("properties"), dict):
        if any(name.lower() == "description" and not said(value) for name, value in given["properties"].items()):
            homes = [home(payload, page) for page in page_ids(given.get("page_id"))]
            if not any(homes) or bases.intersection(homes):  # not a row of another base
                return "this would empty the Description, by which an entity and a memory are found: put one sentence that says what it is in its place."
    return None


# ---------------------------------------------------------------- 4. a deletion

def quoted(title):
    """A title on one line that ends where it says: without the characters that turn the reading order, nor quotes that close these."""
    title = re.sub("[«»]", '"', re.sub("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", str(title)))
    title = " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", title).split())
    return "« %s »" % (title[:77] + "…" if len(title) > 78 else title)


def named(payload, pages):
    """The pages as a person knows them: the title of each, when Notion gave it in the conversation, and its address."""
    titles, lines = {}, {}
    for one in told(payload, *pages):
        fields = one.get("properties") if isinstance(one.get("properties"), dict) else one
        title = next((text for text in (one.get("title"), fields.get("Name"), fields.get("title")) if text and isinstance(text, str)), None)
        titles.update((page, title) for page in page_ids([one.get("id"), one.get("url")]) if title)
        lines.update((page, line) for line, ident in re.findall(r"(?m)^[^|\n]+ \| (.+?) \| .* \| ([0-9a-f]{32})$", str(one.get("around") or "")) for page in page_ids(ident))  # the ready query: type | name | description | id
    known = [(titles.get(page) or lines.get(page), "https://app.notion.com/p/" + page.replace("-", "")) for page in pages]
    return ", ".join("%s (%s)" % (quoted(title), link) if title else link for title, link in known)


def taken_away(tool, given, payload):
    """What the statements on a base take away: its fields, and the options a list leaves out, as far as the conversation has shown those there are:
    every page that holds one loses it."""
    if tool != "notion-update-data-source" or on(given.get("in_trash")):
        return []
    # Each name and each text gives its place to its number, both quotes in one go: neither « Date d'envoi » nor a comment is then read as a statement.
    texts, base = [], repo_map.notion_id(str(given.get("data_source_id")))
    bare = re.sub(r"\"[^\"]*\"|'(?:[^']|'')*'", lambda found: texts.append(found.group(0)[1:-1].replace("''", "'")) or "<%d>" % (len(texts) - 1), str(given.get("statements") or ""))
    away = ["the field " + quoted(texts[int(n)]) if n else "a field" for n in re.findall(r"(?i)\bdrop\b(?:\s+column)?(?:\s+if\s+exists)?(?:\s+<(\d+)>)?", bare)]
    lists = re.findall(r"(?i)\balter\s+column\s+<(\d+)>\s+set\s+(?:select|multi_select|status)\s*\(([^()]*)\)", bare) if base else []
    said = [str(one.get("text") or one.get("result") or "") for one in told(payload, base)] if lists else []
    for n, sent in lists:
        shape = r'CREATE TABLE IF NOT EXISTS "collection://%s" \((?:\n\t.*)*?\n\t"%s" TEXT.* -- (?:one of|JSON array with zero or more of) (\[".*\])' % (base, re.escape(texts[int(n)]))
        shown = [found for text in said for found in re.findall(shape, text)]
        kept = [texts[int(option)] for option in re.findall(r"<(\d+)>", sent)]
        gone = [quoted(option) for option in json.JSONDecoder().raw_decode(shown[-1])[0] if option not in kept] if shown else []
        away += ["the option%s %s of %s" % ("s" if gone[1:] else "", ", ".join(gone), quoted(texts[int(n)]))] if gone else []
    return away


def deletion(host, tool, given, payload):
    what = {key: value for key, value in given.items() if key != "workspace"}
    children = tool == "notion-update-page" and on(given.get("allow_deleting_content"))
    away = taken_away(tool, given, payload)
    if children:
        what = given.get("page_id")
    elif away:
        what = given.get("data_source_id")
    elif re.match(r"notion-(delete|trash)-(?!comment)", tool):
        if tool in ("notion-delete-pages", "notion-delete-databases") and not on(given.get("user_confirmed")):
            return None  # Notion deletes nothing then: it answers with the list of what would go
    elif not on(given.get("in_trash")):
        return None
    goes = named(payload, list(dict.fromkeys(page_ids(what)))) or "what this call names"
    if children:
        if host == "codex":
            return "this may send to the Trash the pages under %s, and Codex cannot ask a person: send it again without allow_deleting_content, with the tag of each page to keep; a page to delete, a person sends there in Notion (•••, Move to Trash)." % goes
        return "may this new text send to the Trash the pages and databases under %s? With nobody to say yes, send it again without allow_deleting_content, with the tag of each page to keep." % goes
    if away:
        if host == "codex":
            return "Codex cannot ask a person before a deletion: tell them what you would take away, with what every page holds in it, and they do it in Notion (name of the field, then Delete property, or Edit property for an option): %s of %s." % (", ".join(away), goes)
        return "take away %s of %s, with what every page holds in it? With nobody to say yes, a person does it in Notion (name of the field, then Delete property, or Edit property for an option)." % (", ".join(away), goes)
    if host == "codex":
        return "Codex cannot ask a person before a deletion: tell them what you would delete, and they do it in Notion (open it, ••• at the very top right, Move to Trash): %s." % goes
    return "send to the Trash, with all it holds, %s? With nobody to say yes, a person does it in Notion (open it, ••• at the very top right, Move to Trash)." % goes


# ----------------------------------------------------------------

def answer(reason, decision="deny"):
    if hasattr(signal, "SIGALRM"):
        signal.alarm(0)
    json.dump({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": "abrain: " + reason}}, sys.stdout)


def late(_signal, _frame):
    raise Late


def main():
    host, part = sys.argv[1:3]
    if part != "read" and hasattr(signal, "SIGALRM"):
        signal.signal(signal.SIGALRM, late)
        signal.alarm(SECONDS)
    tool = None
    try:
        payload = json.load(sys.stdin.buffer)
        tool = hosts.notion_tool(payload["tool_name"])
        if not tool or part == "other" and re.fullmatch(hosts.WRITES + "|" + hosts.READS, tool):
            return
        found = repo_map.maps(hosts.session_folder(host, payload))
        if part == "read" and tool == "notion-get-self":
            return signed_in(host, payload)
        if not found and part == "read":
            return
        given = payload.get("tool_input")
        given = built(given, "data")
        if not isinstance(given, dict):
            given = {"input": given}
        if part == "read":
            return remember(host, tool, given, payload, found)
        reason = secret(given) or found and (theirs(host, tool, given, payload, found) or opened(host, tool, given, payload, found) or unsaid(host, tool, given, payload, found) or undescribed(tool, given, payload, found) or overwrite(host, tool, given, payload))
        if reason:
            return answer(reason)
        reason = found and deletion(host, tool, given, payload)
        if reason:
            answer(reason, "deny" if host == "codex" else "ask")
    except Late:
        answer("this write is too long to be searched for secrets in time: send it in smaller parts.")
    except Exception as error:  # noqa: BLE001  (what could not be judged is not written)
        if part == "read":
            raise
        if part == "other" and not tool:
            return  # a read perhaps, on Codex; what is known to write is stopped by the line of its own
        answer("this call could not be read (%s), so it was not sent: send it in the form the tool describes; if every write is refused so, a person can update abrain, or turn it off." % type(error).__name__)


if __name__ == "__main__":
    main()
