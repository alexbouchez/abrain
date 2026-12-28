"""abrain settle: what a session leaves open, seen in what it read, wrote and called. No model call, no Notion call.

- **A replaced value** (``unsearched``). Ingest's step 4 (« A value that changes ») asks for a search of the wiki pages that restate a value once a fact or a
  decision is replaced. Whether it was made shows in the session's own calls, in Claude Code's transcript. ``hooks/observe.py`` says it is missing
  as the old row goes to Superseded, while the work goes on (https://code.claude.com/docs/en/hooks#add-context-for-claude);
  ``hooks/reply.py`` holds the end of the turn, once per value (https://code.claude.com/docs/en/hooks#stop-decision-control).
- **The pages in hand** (``standing``). The pages this session read or wrote may still say the old value too. Their texts are on this
  Mac already: a sentence that holds the exact old value is pointed at, with its page, at the same two moments. It is never changed
  here, no search is asked for, and history is left out (``LEFT_OUT``, ``CLOSED``, ``_PAST``).
- **An update an earlier session left unfinished** (``unasked_finish``): a timeline row, a decision or a fact whose Compiled? is unticked. Ingest carries it
  into the compiled truth unasked (reference/unfinished.md); on an entity page marked « Written by: Person » the guard has it proposed.

What cannot be known is not claimed: with no transcript, or one that is not Claude Code's, nothing is said. Standard library only.
"""

from __future__ import annotations

import datetime
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from . import checks, session, transcript  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import session  # type: ignore
    import transcript  # type: ignore

FACTS, DECISIONS = "Facts & Beliefs", "Decisions"
SEARCHES = ("notion-search", "notion-ai-search")
SHOWN = 160  # characters of a value given back


# ---------------------------------------------------------------------------------------------
# A replaced value

_WORD = re.compile(r"\d{1,3}(?:[ .,'’\u00a0\u202f]\d{3})+(?!\d)|\d+|[^\W\d_]{4,}")


def words(text: Any) -> Set[str]:
    """What tells one value from another in a sentence: its numbers (« 5,400 », « 5 400 » and « 5400 » are one) and its words of
    four letters or more, without case or accents."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", str(text or "").replace("\u202f", " ")) if not unicodedata.combining(c)).lower()
    return {re.sub(r"\D", "", w) if w[0].isdigit() else w for w in _WORD.findall(plain)}


def _capitals(text: Any) -> Set[str]:
    """The words a sentence writes with a capital elsewhere than at its start: names, whether or not their page was read."""
    return words(" ".join(w for w in str(text).split()[1:] if w[0].isupper()))


def _could_find(query: Any, old: str, new: str, names: Set[str]) -> bool:
    """Whether a search could find a page that restates ``old``: it holds a word of it that the new value has not, or two of its
    words, one of them at least no part of a name. A client's name alone is the search that finds its page, made in most ingests:
    a name is known by the entity pages the session read (``names``), or by its capital inside the sentence."""
    asked, had = words(query), words(old)
    named = names | _capitals(old)
    return not had or bool(asked & (had - words(new))) or (len(asked & had) >= 2 and bool(asked & had - named))


def _transcripts(path: Any) -> List[Path]:
    """The session's transcript, then its subagents' (https://code.claude.com/docs/en/sub-agents: ``subagents/agent-<id>.jsonl``)."""
    main = Path(str(path or "")).expanduser()
    return [main] + sorted((main.with_suffix("") / "subagents").glob("agent-*.jsonl"))


def searches(path: Any) -> Optional[List[Tuple[str, dict]]]:
    """(the tool's whole name, its input) of each Notion search of the session that did not fail; None when its calls cannot be read."""
    if not path:
        return None
    found: List[Tuple[str, dict]] = []
    read = False
    try:
        for file in _transcripts(path):
            failed: Set[str] = set()
            # From the end, a result comes before its call. Only the lines that can matter are parsed: a long session's log is large.
            for entry in transcript.entries_from_the_end(file, None, *(['"is_error"'] + list(SEARCHES) + ([] if read else ['"tool_use"']))):
                content = (entry.get("message") or {}).get("content")
                for block in content if isinstance(content, list) else []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "tool_result" and block.get("is_error") is True:
                        failed.add(str(block.get("tool_use_id")))
                    elif block.get("type") == "tool_use":
                        read = True
                        name = str(block.get("name") or "")
                        if checks.parse_tool_name(name)[1] in SEARCHES and str(block.get("id")) not in failed and isinstance(block.get("input"), dict):
                            found.append((name, block["input"]))
    except OSError:
        return None
    return found if read else None


def _of_the_wikis(name: str, tool_input: dict, connection: str, binding: dict, only: bool) -> bool:
    """Whether a search read this workspace's wikis: the whole of it, a wiki or a page, but not one of the brain's databases."""
    server = checks.parse_tool_name(name)[0]
    if server in checks.SEARCH_SERVER_NAMES:
        named = tool_input.get(checks.SEARCH_ARGUMENT)
        if (named and named != connection) or (not named and not only):
            return False
    elif server != connection:
        return False
    if tool_input.get("query_type") == "user":
        return False
    for key in ("data_source_url", "page_url"):
        ident = checks.normalize_id(str(tool_input.get(key) or ""))
        if ident and checks._target_in_binding(binding, ident)[1] == "database":
            return False
    return True


def _rows(session_id: str, connection: str, env: Optional[Dict[str, str]]) -> Dict[str, dict]:
    """The rows of the brain's databases this session read or wrote through that connection, by id."""
    folder, found = session.session_dir(session_id, env) / "pages", {}
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        entry = session._read_json(path)
        if isinstance(entry, dict) and entry.get("connection") == connection and entry.get("pack_row"):
            found[path.stem] = entry
    return found


def _names_read(rows: Dict[str, dict]) -> Set[str]:
    """The words of the names and aliases of the entity pages among those rows (a concept's name is its Term). A task's Name says
    what is to do, « Send the hosting invoice »: no entity's."""
    return {w for e in rows.values() if e.get("database") not in ("Tasks", "Agents registry", "Brand Kit") for k in ("Name", "Term", "Aliases") for w in words((e.get("properties") or {}).get(k))}


WITHDRAWN = ("Retracted", "Superseded", "Rejected")  # a row that replaced nothing in the end: a value to come that was wrong, a decision taken back


def _replaced(known: Dict[str, dict], connection: str, today: Optional[str] = None) -> List[dict]:
    """The values this session replaced: {"old", "was", "now", "by": the row that replaces it} for each fact or decision that the Supersedes of a row it created names, and for each
    fact it ended that the Why of a decision links (``session._replaces``: no relation goes from one register to the other); "until", the last day of
    one that still holds, its successor starting later: no session looks at the pages again that day. A decision counts
    once Accepted, here or at its creation: one that waits has replaced nothing, nor has a row since withdrawn (``WITHDRAWN``). A take, a bet or a hunch whose weight moves is no value a page
    restates; nor is a row whose sentence stayed."""
    said, out = {FACTS: "Statement", DECISIONS: "Title"}, []
    today = today or datetime.date.today().isoformat()

    def add(old: str, now: str, by: str) -> None:
        entry = known.get(old) or {}
        props = entry.get("properties") or {}
        was = str(props.get(said.get(entry.get("database"))) or "")
        end = str(checks._first(checks._normalize_properties(props).get("Valid to" if entry.get("database") == FACTS else "Valid until")) or "")[:10]
        if was.strip() != now.strip():
            later = {"until": end} if end >= today and checks._first(props.get("Status")) != "Superseded" else {}
            out.append(dict({"connection": connection, "old": old, "was": was, "now": now, "by": by}, **later))

    fact = lambda entry: entry.get("database") == FACTS and str(checks._first((entry.get("properties") or {}).get("Kind")) or "Fact") == "Fact"  # noqa: E731
    for ident, entry in known.items():
        props, database = entry.get("properties") or {}, entry.get("database")
        if checks._first(props.get("Status")) in WITHDRAWN:
            continue
        decided = database == DECISIONS and checks._first(props.get("Status")) == "Accepted" and (entry.get("created") or entry.get("accepted"))
        if not (decided or entry.get("created") and fact(entry)):
            continue
        now = str(props.get(said[database]) or "")
        for old in checks._refs(props.get(checks.pair_relation(database))):
            add(old, now, ident)
        for old in [i for i, e in known.items() if e.get("ended") and fact(e) and session._replaces(props, i)] if decided else ():
            add(old, now, ident)
    return out


def unsearched(session_id: str, bindings: Dict[str, dict], transcript: Any, stage: str, env: Optional[Dict[str, str]] = None) -> List[dict]:
    """The values this session replaced with no search for the pages that restate them, each given once per ``stage``: "told" as the old
    row is retired, "held" at the end of the turn. A value once settled is not looked at again."""
    if checks.WRITE_MARKER not in session.markers(session_id, env):
        return []
    path = session.session_dir(session_id, env) / "settled.json"
    state = session._read_json(path)
    state = state if isinstance(state, dict) else {}
    waiting = [v for connection, binding in bindings.items() if checks.wiki_entries(binding) or (binding.get("pages") or {}).get("wiki")
               for v in _replaced(_rows(session_id, connection, env), connection) if not {stage, "searched"} & set(state.get(v["old"]) or [])]
    if not waiting:
        return []
    made = searches(transcript)
    if made is None:
        return []
    out = []
    for value in waiting:
        connection = value["connection"]
        names = _names_read(_rows(session_id, connection, env))
        done = any(_could_find(i.get("query"), value["was"], value["now"], names) for n, i in made
                   if _of_the_wikis(n, i, connection, bindings[connection], len(bindings) == 1))
        state[value["old"]] = sorted(set(state.get(value["old"]) or []) | {"searched" if done else stage})
        if not done:
            out.append(value)
    session._write_json(path, state)
    return out


def _said(value: dict) -> str:
    """The old value, to find it by, and the row that replaces it by its address alone: a page links that row in place of the value (ingest, step 4),
    and more people may read the page than the row."""
    was = " ".join(value["was"].split()) or "https://app.notion.com/p/" + value["old"]
    return "« %s » (%s https://app.notion.com/p/%s, %s)" % (was if len(was) <= SHOWN else was[:SHOWN] + "…", "holds until %s, then" % value["until"] if value.get(
        "until") else "replaced by", value["by"], value["connection"])


def told(values: List[dict]) -> str:
    """The note, as the old value is retired."""
    return ("abrain: no search of this session could find the wiki pages that still say %s. ingest's step 4 has one made before the turn "
            "ends: notion-ai-search, or notion-search. What says it links the new row in place of the value." % "; ".join(_said(v) for v in values)) if values else ""


def held(values: List[dict]) -> str:
    """The reason that holds the end of the turn."""
    return ("abrain: this session replaced %s, and none of its searches could find the wiki pages that still say the old value (ingest, "
            "step 4). Search them (notion-ai-search, or notion-search) and fetch what restates it. After reading it whole, a page is given a link to "
            "the new row in place of the value; one marked `Written by: Person` takes it as a suggested edit (notion-create-suggested-edit). Then end the "
            "turn with a short message that reads alone: each page corrected or proposed, with its link, or that the search found none." % (
                "; ".join(_said(v) for v in values))) if values else ""


# ---------------------------------------------------------------------------------------------
# The old value on the pages in hand

IN_FORCE = {DECISIONS: "Accepted", FACTS: "Active"}  # the Status under which a row of the two registers holds
# What keeps the past as it was, or a person's words as they were said: no value is corrected there.
LEFT_OUT = checks.MEMORY_ARCHIVE_NAMES | {"Meetings", "Sources", "Inbox"}
CLOSED = {"Superseded", "Retracted", "Rejected", "Accepted", "Done", "Dropped", "Archived", "Retired", "Published", "Delivered", "Legacy"}
_MONTHS = {name: at for at, names in enumerate((
    "january janvier", "february fevrier", "march mars", "april avril", "may mai", "june juin", "july juillet", "august aout",
    "september septembre", "october octobre", "november novembre", "december decembre"), 1) for name in names.split()}
_MONTH = "(%s)" % "|".join(_MONTHS)
_DATES = ((re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"), "ymd"), (re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b"), "dmy"),
          (re.compile(r"\b(\d{1,2})(?:er|st|nd|rd|th)?\s+(?:of\s+)?%s\s+(\d{4})\b" % _MONTH), "dmy"),
          (re.compile(r"\b%s\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b" % _MONTH), "mdy"))
_MENTIONED_DATE = re.compile(r'<(?:mention-)?date\s[^>]*?start="(\d{4}-\d{2}-\d{2})[^>]*>')
_BREAKS = re.compile(r"\n|<br\s*/?>|</?(?:td|tr|li|p|callout|table|details|summary)\b[^>]*>|(?<=[.!?;])\s+")
# A sentence that tells the past, in the two languages the plugin's own files speak; dates tell it in any.
_PAST = re.compile(r"\b(?:until|previously|formerly|used to|was|were|had been|instead of|replac\w+|supersed\w+|no longer|jusqu\w*|ancien\w*|"
                   r"auparavant|etait|etaient|au lieu|remplac\w+)\b")


def _marks(text: Any) -> Set[str]:
    """``words``, with each whole date as one of them, « 2026-12-31 » however it is written, and nothing of a link's address."""
    plain = _MENTIONED_DATE.sub(r" \1 ", str(text or ""))
    plain = re.sub(r"<[^>]*>|\]\([^)]*\)|\b[a-z][a-z0-9+.-]*://\S+", " ", plain)
    plain = "".join(c for c in unicodedata.normalize("NFKD", plain) if not unicodedata.combining(c)).lower()
    found: Set[str] = set()

    def keep(match, order):
        part = {k: _MONTHS.get(v) or int(v) for k, v in zip(order, match.groups())}
        try:
            found.add(datetime.date(part["y"], part["m"], part["d"]).isoformat())
        except ValueError:
            return match.group(0)
        return " "

    for form, order in _DATES:
        plain = form.sub(lambda match, order=order: keep(match, order), plain)
    return found | words(plain)


def _exact(value: dict, names: Set[str]) -> Optional[Tuple[Set[str], Set[str], Set[str]]]:
    """(what the old value alone says, what the new one alone says, what both are about): its numbers and dates when they moved,
    else its words. None when nothing tells the two apart."""
    was, now = _marks(value["was"]), _marks(value["now"])
    gone, came = was - now, now - was
    if any(w[0].isdigit() for w in gone):
        gone, came = ({w for w in side if w[0].isdigit()} for side in (gone, came))
    return (gone, came, was - gone - names - _capitals(value["was"])) if gone else None


def _still_says(text: Any, exact: Tuple[Set[str], Set[str], Set[str]], today: str) -> str:
    """The first sentence of the text that states the old value as it stands: all of it, without the new one, telling no past, beside
    what it is about: a word of it for a number or a date, two for a short number or a year (« 30 days », « 2026 »), and half of it, two at
    least, for a value made of words, which many sentences share by chance."""
    gone, came, about = exact
    if any(w[0].isdigit() for w in gone):
        need = 1 if any(len(w) > 2 and not re.fullmatch(r"(?:19|20)\d\d", w) for w in gone) else 2
    else:
        need = max(2, (len(about) + 1) // 2)
    for sentence in _BREAKS.split(str(text or "")):
        said = _marks(sentence) if sentence and sentence.strip() else set()
        if not gone <= said or came & said or len(about & said) < need:
            continue
        if any(len(w) == 10 and w < today for w in said - gone if "-" in w) or _PAST.search(
                "".join(c for c in unicodedata.normalize("NFKD", sentence) if not unicodedata.combining(c)).lower()):
            continue
        return " ".join(str(checks.plain_text(sentence)).split())
    return ""


def _texts(path: Any, wanted: Set[str]) -> Tuple[Dict[str, str], Set[str]]:
    """(the text of each wanted page as its last fetch gave it, with this session's later edits made; the pages a suggestion was
    made on). A page whose edit cannot be followed has no text: what it says now is not known."""
    calls, failed = [], set()
    for file in _transcripts(path):
        if not file.is_file():
            continue
        for at, entry in enumerate(transcript.entries_from_the_end(file, None, "<page url", "notion-update-page", "notion-create-suggested-edit", '"is_error"')):
            content = (entry.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                when = (str(entry.get("timestamp") or ""), -at)
                if block.get("type") == "tool_result":
                    if block.get("is_error") is True:
                        failed.add(str(block.get("tool_use_id")))
                    elif "<page url" in json.dumps(block.get("content"), ensure_ascii=False).replace("\\", ""):
                        calls += [(when, "read", page, found.get("body") or "", "") for page, found in session.parse_fetch(block.get("content")) if page in wanted]
                elif block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
                    tool = checks.parse_tool_name(str(block.get("name") or ""))[1]
                    page = checks.normalize_id(str(block["input"].get("page_id") or ""))
                    if page and tool in ("notion-update-page", "notion-create-suggested-edit"):
                        calls.append((when, tool, page, block["input"], str(block.get("id"))))
    texts: Dict[str, Optional[str]] = {}
    proposed: Set[str] = set()
    for _when, kind, page, given, ident in sorted(calls, key=lambda call: call[0]):
        if kind == "read":
            texts[page] = given
        elif ident in failed:
            continue
        elif kind == "notion-create-suggested-edit":
            proposed.add(page)
        elif given.get("command") == "replace_content":
            texts[page] = None
        elif given.get("command") == "update_content" and texts.get(page) is not None:
            for update in given.get("content_updates") or []:
                old, new = (str((update or {}).get(k) or "") for k in ("old_str", "new_str"))
                if not old or old not in str(texts[page]):
                    texts[page] = None
                    break
                texts[page] = str(texts[page]).replace(old, new, -1 if update.get("replace_all_matches") else 1)
    return {page: text for page, text in texts.items() if text}, proposed


def standing(session_id: str, bindings: Dict[str, dict], path: Any, stage: str, message: str = "", env: Optional[Dict[str, str]] = None,
             today: Optional[str] = None) -> List[dict]:
    """The values this session replaced that a page it has in hand still says: [{"was", "now", "old", "connection", "pages": [{"id",
    "sentence", "person"}]}], each value once per ``stage`` (« told », « held »). A page already told
    of that the last ``message`` links has been dealt with."""
    if checks.WRITE_MARKER not in session.markers(session_id, env):
        return []
    file = session.session_dir(session_id, env) / "settled.json"
    state = session._read_json(file)
    state = state if isinstance(state, dict) else {}
    done = state.get("in hand") if isinstance(state.get("in hand"), dict) else {}
    known = {connection: _rows(session_id, connection, env) for connection in bindings}
    waiting = [v for connection, rows in known.items() for v in _replaced(rows, connection)
               if stage not in (done.get(v["old"]) or {})]
    if not waiting:
        return []
    folder, pages = session.session_dir(session_id, env) / "pages", {}
    for kept in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        entry = session._read_json(kept)
        props = (entry.get("properties") or {}) if isinstance(entry, dict) else {}
        if (isinstance(entry, dict) and not entry.get("deleted") and not entry.get("history") and entry.get("database") not in LEFT_OUT
                and checks._first(props.get("Status")) not in CLOSED):
            pages[kept.stem] = entry
    try:
        texts, proposed = _texts(path, {i for i, e in pages.items() if not isinstance(e.get("compiled_truth"), str)}) if path else ({}, set())
    except OSError:
        texts, proposed = {}, set()
    linked = {m.replace("-", "").lower() for m in re.findall(r"[0-9a-fA-F]{8}-?(?:[0-9a-fA-F]{4}-?){3}[0-9a-fA-F]{12}", message or "")}
    out = []
    for value in waiting:
        exact = _exact(value, _names_read(known[value["connection"]]))
        before, found = (done.get(value["old"]) or {}).get("told") or [], []
        for page, entry in pages.items() if exact else []:
            if entry.get("connection") != value["connection"] or page == value["old"] or page in proposed or (page in linked and page in before):
                continue
            props = entry.get("properties") or {}
            for text in [v for k, v in props.items() if isinstance(v, str) and not k.startswith("Imported")] + [entry.get("compiled_truth"), texts.get(page)]:
                sentence = _still_says(text, exact, today or datetime.date.today().isoformat())
                if sentence:
                    found.append({"id": page, "sentence": sentence, "person": "Person" in (entry.get("marks") or []) or entry.get("author") == "Person" or checks._first(props.get(checks.WRITTEN_BY)) == "Person"})
                    break
        done.setdefault(value["old"], {})[stage] = [p["id"] for p in found]
        if found:
            out.append(dict(value, pages=found))
    state["in hand"] = done
    session._write_json(file, state)
    return out


def pointed(values: List[dict], stage: str) -> str:
    """The note as the old value is retired (« told »), or the reason that holds the end of the turn (« held »): where the old value
    stands, and what is done with it."""
    lines = []
    for value in values:
        shown = ["https://app.notion.com/p/%s%s: « %s »" % (p["id"], " (Written by: Person)" if p["person"] else "",
                                                            p["sentence"] if len(p["sentence"]) <= SHOWN else p["sentence"][:SHOWN] + "…") for p in value["pages"][:5]]
        lines.append("%s: %s%s" % (_said(value), "; ".join(shown), "; and %d more" % (len(value["pages"]) - 5) if len(value["pages"]) > 5 else ""))
    if not lines:
        return ""
    return ("abrain: pages this session has in hand say a value that another row replaces. %s. Where the sentence is about that value, put a link to the new row "
            "in place of the value, in that sentence alone, also when it starts later; on a page marked `Written by: Person`, "
            "propose it (notion-create-suggested-edit). Where it is about something "
            "else, or tells the past, leave it. This asks for no search.%s" % (" | ".join(lines), {
                "held": " Then end the turn with a short message that reads alone: each page corrected or proposed, with its link."}.get(stage, "")))


# ---------------------------------------------------------------------------------------------
# An update an earlier session left unfinished

def left_open(entry: dict) -> bool:
    """Whether a row waits to be carried: Compiled? is seen unticked, on a timeline row whose Action is set, or on a decision or a fact in
    force that no timeline row follows for it (``review.not_followed_by_a_row``). Action came with Compiled? (packs 3.0.0), so a timeline
    row without one is older than the checkbox, or imported; an import may also say so in Written by or its Imported type or status."""
    props = entry.get("properties") or {}
    if (entry.get("deleted") or checks._checkbox(props.get("Compiled?")) is not False or checks._first(props.get(checks.WRITTEN_BY)) == "Import"
            or not all(checks._is_empty(props.get(p)) for p in ("Imported type", "Imported status"))):
        return False
    if entry.get("database") in checks.MEMORY_ARCHIVE_NAMES:
        return not checks._is_empty(props.get("Action"))
    return (entry.get("database") in IN_FORCE and checks._first(props.get("Status")) == IN_FORCE[entry["database"]]
            and (checks._is_empty(props.get("Evidence")) or not all(checks._is_empty(props.get(p)) for p in ("Evidence sources", "Evidence meeting"))))


def _names(entry: dict, page: str, db: dict) -> Optional[bool]:
    """Whether a timeline row is linked to the page: None when what was read of the row shows none of its links."""
    links = [v for k, v in (entry.get("properties") or {}).items() if k in (db.get("linked") or []) and not checks._is_empty(v)]
    return any(page in checks._refs(v) for v in links) if links else None


FINISH = ("abrain guard refused this write: %s is marked « Written by: Person », and this session records nothing new about it: what it "
          "finishes is an earlier session's update (%s), which nobody asked for. Propose the change with notion-create-suggested-edit "
          "(old_text copied exactly from the fetch, new_text); each row stays unticked until the person has accepted it, and the last message gives the page's link")


def unasked_finish(session_id: str, connection: str, tool_input: dict, binding: dict, packs: Dict[str, dict],
                   env: Optional[Dict[str, str]] = None) -> str:
    """Why an edit of an entity page's text is refused as the unasked finish of an update; "" when it goes on."""
    if tool_input.get("command") != "update_content":
        return ""
    page = checks.normalize_id(str(tool_input.get("page_id") or ""))
    known = session.known_row(session_id, connection, page, env) or {}
    props = known.get("properties") or {}
    if "compiled_truth" not in known or known.get("created") or checks._first(props.get(checks.WRITTEN_BY)) != "Person":
        return ""
    db = session._pack_database(packs, binding, "Timeline / Evidence") or {}
    every = _rows(session_id, connection, env)
    if any((e.get("created") or e.get("accepted")) and e.get("database") in checks.MEMORY_ARCHIVE_NAMES | {DECISIONS, FACTS} and _names(e, page, db) for e in every.values()):
        return ""  # the three registers name an entity by the same relations; a decision accepted here is the person's yes to the change
    # The timeline row each decision had before packs 3.1.0 waits for the person's yes, which is what asks for the change.
    waiting = [i for i, e in every.items() if left_open(e) and not e.get("created") and _names(e, page, db) is not False
               and checks._first((e.get("properties") or {}).get("Action")) != "Decision"]
    if not waiting:
        return ""
    title = session._title_of(packs, binding, known.get("database"))
    return FINISH % (str(props.get(title) or "this page"), ", ".join("https://app.notion.com/p/" + i for i in waiting[:3]))
