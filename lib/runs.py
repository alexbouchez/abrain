"""abrain: a command's run, as the hooks see it.

A command is a skill the person types (``/abrain:connect`` ...). Its skill orchestrates the
Notion calls; its deterministic part runs here, in the hooks, never in the skill's text:

- ``on_expand``: the ``UserPromptExpansion`` hook, when the person types the command. It parses
  the arguments, records the run for the session, does the local part (bindings, the pack, the
  repository) and returns a text that Claude Code adds beside the command.
- ``on_tool``: the ``PostToolUse`` hook on Notion's read and schema tools, while a run is open in
  the session. It reads the tool's result (``lib/notionread.py``), records it, writes the local
  files the run produces (outside a dry run) and returns what the result means, with the next
  call the run needs.

Why hooks: a hook runs with no permission prompt and outside Bash's sandbox
(https://code.claude.com/docs/en/sandboxing: "The sandbox covers shell commands only. Claude's
file tools, MCP servers, and hooks run outside it"), so it can write a binding under the binding
folder and a repository's ``.claude/settings.json``, which a sandboxed command cannot; and it reads
the tool's result as Notion returned it, never retyped. Its text reaches the session as
``additionalContext`` (https://code.claude.com/docs/en/hooks#add-context-for-claude).

A run lasts until the next command typed in the session. Its state is one folder,
``<session>/run``, of one JSON file per fact, each replaced atomically. Standard library only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
import shutil
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    from . import checks, confirm, inbox, labels, notionread, pagetemplates, review, rights, session, starttext, viewdsl, workspace  # type: ignore
except ImportError:  # loaded as a top-level module, lib/ on sys.path
    import checks  # type: ignore
    import confirm  # type: ignore
    import inbox  # type: ignore
    import notionread  # type: ignore
    import labels  # type: ignore
    import pagetemplates  # type: ignore
    import review  # type: ignore
    import rights  # type: ignore
    import session  # type: ignore
    import starttext  # type: ignore
    import viewdsl  # type: ignore
    import workspace  # type: ignore

COMMANDS = ("build-workspace", "connect", "setup", "doctor", "add-entity-type", "module", "open", "digest")
DOCUMENTS, TIMELINE = "Documents", "Timeline / Evidence"
DIGEST_ROOM = 9900  # its first note holds no icon, which counts two: it goes nearer to the hook's 10,000 characters than LIMIT
# A hook's additionalContext above 10,000 characters reaches Claude as a file and a preview
# (https://code.claude.com/docs/en/hooks, "capped at 10,000 characters"); the notes keep 600 short
# of it, an emoji counting two there (the company pack's dry run, with its icons).
LIMIT = 9400
# The most statements one notion-update-data-source call of a build sends: the most one call carried, all accepted
# (measured on 03-12-2026). Packs 3.0.0 give a database up to 17 relations (Timeline / Evidence), sent in several calls.
BATCH = 12

USAGE = {
    "build-workspace": "/abrain:build-workspace --pack company|personal --connection <name> [--parent <page URL or id>] "
                       "--perimeter \"<one sentence>\" [--company \"<name>\"] [--modules <a,b>] [--company-group \"<group name>\"] "
                       "[--place \"<database>=<page URL or id>\"]... [--wiki \"<wiki>=<page URL or id>\"]... "
                       "[--container \"<container>=<page URL or id>\"]... [--finish] [--dry-run]",
    "connect": "/abrain:connect [--connection <name>] [--parent <page URL or id>] [--dry-run]",
    "setup": "/abrain:setup [--connection <name>] [--entity <entity page URL or name>]... [--untie <entity page URL or name>]... "
             "[--writes nothing|projects|keep|<field>] [--highest-level private|shared|internal] [--confirm <code>] [--dry-run]",
    "doctor": "/abrain:doctor [--connection <name>] [--dry-run]",
    "add-entity-type": "/abrain:add-entity-type <Name> [--connection <name>] [--parent <page>] [--apply]",
    "module": "/abrain:module <name> on|off [--connection <name>] [--parent <page>] [--dry-run]",
    "open": "/abrain:open <project name or URL> | --entities <database> [--to internal|<group name>] "
            "[--estimates <file>] [--except <id>,<id>] [--connection <name>] [--apply]",
    "digest": "/abrain:digest [--connection <name>] [--since <days, 1 to 90>] [--edits] [--dry-run]",
}

_VALUED = {
    "build-workspace": {"pack", "connection", "parent", "perimeter", "modules", "company-group", "company", "place", "wiki", "container"},
    "connect": {"connection", "parent"},
    "setup": {"connection", "entity", "untie", "highest-level", "writes", "confirm"},
    "doctor": {"connection"},
    "add-entity-type": {"connection", "parent"},
    "module": {"connection", "parent"},
    "open": {"connection", "entities", "to", "estimates", "except"},
    "digest": {"connection", "since"},
}
_POSITIONALS = {"add-entity-type": (1, 1), "module": (2, 2), "open": (0, 1)}
# A flag given once per value, kept as a list (--entity and --untie, one entity each; --place, one database
# placed outside the parent page each).
_REPEATED = {"setup": {"entity", "untie"}, "build-workspace": {"place", "wiki", "container"}}  # --wiki: one wiki recorded on the settings page each;
# --container (packs 3.0.5): one container page beside the parent page each, made by the admin in the app


# ---------------------------------------------------------------------------------------------
# Arguments

def parse_args(command: str, text: Optional[str]) -> Tuple[dict, List[str]]:
    """({"dry_run", "apply", "positionals", <flag>: value}, errors)."""
    opts: Dict[str, Any] = {"dry_run": False, "apply": False, "positionals": []}
    errors: List[str] = []
    try:
        words = shlex.split(text or "")
    except ValueError as error:
        return opts, ["the arguments cannot be read (%s)" % error]
    valued = _VALUED.get(command, set())
    i = 0
    while i < len(words):
        word = words[i]
        if word in ("--dry-run", "dry-run"):
            opts["dry_run"] = True
        elif word in ("--apply", "apply") and command in ("open", "add-entity-type"):
            opts["apply"] = True
        elif word == "--edits" and command == "digest":
            opts["edits"] = True
        elif word == "--finish" and command == "build-workspace":
            opts["finish"] = True
        elif word.startswith("--"):
            key, _, value = word[2:].partition("=")
            if key not in valued:
                errors.append("unknown argument %s" % word)
            elif value or i + 1 < len(words):
                if not value:
                    value = words[i + 1]
                    i += 1
                if key in _REPEATED.get(command, set()):
                    opts.setdefault(key, []).append(value)
                else:
                    opts[key] = value
            else:
                errors.append("%s needs a value" % word)
        else:
            opts["positionals"].append(word)
        i += 1
    low, high = _POSITIONALS.get(command, (0, 0))
    count = len(opts["positionals"])
    if count < low or count > high:
        errors.append("%s takes %s" % (command, "no word besides its flags" if high == 0 else
                                       ("%d word(s)" % low if low == high else "%d to %d word(s)" % (low, high))))
    if command == "build-workspace":
        if opts.get("pack") not in ("company", "personal"):
            errors.append("--pack is company or personal")
        if not opts.get("connection"):
            errors.append("--connection names the MCP entry that reaches the workspace")
    if command == "setup":
        if opts.get("highest-level") not in (None, "private", "shared", "internal"):
            errors.append("--highest-level is private, shared or internal")
    if command == "module" and count == 2 and opts["positionals"][1] not in ("on", "off"):
        errors.append("the second word is on or off")
    if command == "digest" and inbox.days(opts.get("since")) is None:
        errors.append("--since is a whole number of days, from 1 to 90")
    if command == "open" and bool(count) == bool(opts.get("entities")):
        errors.append("name a project, or --entities <database>, not both")
    return opts, errors


def applies(command: str, args_text: Optional[str]) -> bool:
    """Whether a typed command writes: never in a dry run, never for doctor; open and
    add-entity-type only with --apply (without it they show what they would do)."""
    opts, errors = parse_args(command, args_text)
    if errors or opts["dry_run"] or command == "doctor":
        return False
    if command in ("open", "add-entity-type"):
        return bool(opts["apply"])
    return True


# ---------------------------------------------------------------------------------------------
# The run's state

def run_dir(session_id: str, env: Optional[dict] = None) -> Path:
    return session.session_dir(session_id, env) / "run"


class Store:
    def __init__(self, folder: Path):
        self.folder = folder

    def get(self, key: str) -> Any:
        return session._read_json(self.folder / (session._SAFE.sub("_", key) + ".json"))

    def put(self, key: str, data: Any) -> None:
        session._write_json(self.folder / (session._SAFE.sub("_", key) + ".json"), data)

    def keys(self, prefix: str) -> List[str]:
        safe = session._SAFE.sub("_", prefix)
        if not self.folder.is_dir():
            return []
        return sorted(p.stem for p in self.folder.glob(safe + "*.json"))

    def clear(self) -> None:
        if self.folder.is_dir():
            for path in self.folder.glob("*.json"):
                try:
                    path.unlink()
                except OSError:
                    pass


def journal(connection: str, env: Optional[dict] = None) -> Store:
    """What a build, module or add-entity-type run created in a workspace and has not yet written
    to its settings page, kept per connection beyond the session: a run stopped midway and
    typed again continues from what exists instead of making it twice. Emptied once the
    settings page is written, which then holds every id. One an earlier version left in the temporary folder is brought along."""
    name = session._SAFE.sub("_", connection or "none")
    folder, before = session.journal_root(env) / "builds" / name, session.state_root(env) / "builds" / name
    if before != folder and before.is_dir() and not folder.exists():
        try:
            folder.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.move(str(before), str(folder))
        except OSError:
            return Store(before)
    return Store(folder)


def _journal_follows(book: Store, plan: dict, settings: dict) -> None:
    """Keep a journal only while the settings page is the one it was begun on. Kept for as long as it takes, it may be found again after
    another machine finished the build, or built anew: what it says then is old, and the parent page is read instead."""
    said = {n: checks.normalize_id(str((e or {}).get("data_source_id") or "")) for n, e in (settings.get("databases") or {}).items()}
    base = hashlib.sha256(json.dumps([settings.get("pack_version"), sorted(settings.get("modules") or []), said], sort_keys=True).encode("utf-8")).hexdigest()[:24]
    if book.get("base") not in (None, base) or (book.get("base") is None and (book.keys("created-") or book.keys("page-"))):
        book.clear()
        book.put("plan", _journal_head(plan))
    book.put("base", base)


def _journal_head(plan: dict) -> dict:
    """What a journal opens with, whose version is the one that made the databases it names: the present one's while it names none."""
    return {"pack": plan["pack"], "parent": plan.get("parent"), "version": (_packs().get(plan["pack"]) or {}).get("version")}


def _packs() -> Dict[str, dict]:
    return checks.load_packs()


def _cap(lines: List[str], room: int = LIMIT) -> str:
    out, used = [], 0
    for index, line in enumerate(lines):
        if used + len(line) + 1 > room:
            out.append("… %d more line(s) not shown." % (len(lines) - index))
            break
        out.append(line)
        used += len(line) + 1
    return "\n".join(out)


def _connections(connection: Optional[str], env: Optional[dict]) -> List[str]:
    """The connection names a pack select of ``values_from: connections`` offers: the one the
    command runs through, then those already bound on this machine. No name comes from the
    plugin."""
    names = [connection] if connection else []
    return names + [n for n in session.bound_connections(env) if n not in names]


def _id8(ident: Optional[str]) -> str:
    return (checks.normalize_id(str(ident or "")) or str(ident or "?"))[:8]


# ---------------------------------------------------------------------------------------------
# Entry points

def on_expand(command: str, args_text: Optional[str], session_id: str, project_dir: Optional[str],
              env: Optional[dict] = None) -> str:
    if command not in COMMANDS:
        return ""
    store = Store(run_dir(session_id, env))
    store.clear()
    opts, errors = parse_args(command, args_text)
    run = {"command": command, "args": args_text or "", "session_id": session_id, "opts": opts, "errors": errors,
           "apply": not errors and applies(command, args_text), "project_dir": project_dir,
           "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    if errors:
        store.put("run", run)
        return "abrain %s: %s. Usage: %s. Nothing was read or written." % (command, "; ".join(errors), USAGE[command])
    handler = globals()["_expand_" + command.replace("-", "_")]
    try:
        text = handler(run, store, env)
    except checks.PackError as error:
        run["errors"] = [str(error)]
        held = session.load_bindings(session.binding_folder(env))[0]
        named = [opts["connection"]] if opts.get("connection") else sorted(held)
        newer = next((n for n in (checks.newer_note(c, held.get(c), _packs()) for c in named) if n), "")
        text = "abrain %s: %s. Nothing was written." % (command, newer or error)
    store.put("run", run)
    return text


def _names_lost(hook_input: dict, env: Optional[dict]) -> str:
    """A query Notion refused because it no longer finds the database, with a command or without one: its list of names goes."""
    bindings, _errors = session.load_bindings(session.binding_folder(env))
    connection, _tool = session.connection_of(hook_input, bindings)
    if connection not in bindings:
        return ""
    gone = _reflex().lost(session.state_root(env), connection, hook_input.get("tool_input") or {}, str(hook_input.get("error") or ""))
    return ("abrain, %s: Notion no longer finds %s for this account, so its list of names was deleted from this machine: no pointer line "
            "names its pages. /abrain:doctor builds the list again once the access is back." % (connection, " and ".join(gone))) if gone else ""


# A result the doctor has compared whole comes back short: what the hook read of it is in its note, and the result itself, up to
# 100 rows or a database's whole description, would stay in the conversation for nothing. Only where a branch of
# ``_tool_doctor`` says what it compared (``_compared``) and what it left; anything else, and any failure, leaves the result as it is.
WHOLE_SWITCH = "ABRAIN_WHOLE_RESULTS"  # on: nothing is shortened; hooks/codex.py sets it, as Codex keeps a hook's note alone
SHORT_FROM = 1500  # characters: under it a result stays
SHORT = ("abrain doctor: the hook read this result whole (%s characters) and gives it back short. Its note holds the findings, with their counts. "
         "Compared: %s. Not covered: %s. Next: the next read the notes name. The same call sent again returns the whole result.")


def _compared(run: dict, what: str, left: str) -> None:
    run["compared"] = (what, left)


def _call_code(hook_input: dict) -> str:
    """One call: its tool and its arguments."""
    return hashlib.sha256(json.dumps([hook_input.get("tool_name"), hook_input.get("tool_input")], sort_keys=True).encode("utf-8")).hexdigest()[:24]


def shortened(run: dict, store: Store, hook_input: dict, note: str, response: Any, connection: str, env: Optional[dict]) -> Optional[str]:
    """The short text that takes a compared result's place, or None when it stays: nothing said it was compared whole, its note was cut,
    the model was given a file for it, the saving is small, or the same call was already answered short."""
    compared, ident = run.get("compared"), str(hook_input.get("tool_use_id") or "")
    size = notionread.result_characters(response)
    if (not compared or not note or not ident or "not shown." in note or size < SHORT_FROM or notionread.stubbed(response)
            or str((env if env is not None else os.environ).get(WHOLE_SWITCH) or "").strip().lower() in ("on", "1", "true", "yes")):
        return None
    call = "short-" + _call_code(hook_input)
    if store.get(call):
        return None
    text = SHORT % ("{:,}".format(size), compared[0], compared[1])
    if 2 * len(text) > size:
        return None
    store.put(call, {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
    session.mark_shortened(str(hook_input.get("session_id") or ""), connection, hook_input.get("tool_input") or {}, response, size, ident, env)
    return text


def on_tool(hook_input: dict, env: Optional[dict] = None, short: Optional[list] = None) -> str:
    """The note that answers a Notion call of an open command. ``short``: a list that receives the text to give in the result's
    place, when a compared result needs no second copy in the conversation (``shortened``)."""
    if hook_input.get("hook_event_name") == "PostToolUseFailure" and str(hook_input.get("tool_name") or "").endswith("notion-query-data-sources"):
        return _names_lost(hook_input, env)
    session_id = str(hook_input.get("session_id") or "")
    store = Store(run_dir(session_id, env))
    run = store.get("run")
    if not run or run.get("errors"):
        return ""
    server, _tool = checks.parse_tool_name(str(hook_input.get("tool_name") or ""))
    named = hook_input.get("mcp_server") if isinstance(hook_input.get("mcp_server"), dict) else {}
    if server in checks.SEARCH_SERVER_NAMES or named.get("name") in checks.SEARCH_SERVER_NAMES:
        return ""  # the plugin's search server is the session's own search: a command reads its connection's results only
    bindings, _errors = session.load_bindings(session.binding_folder(env))
    connection, tool = session.connection_of(hook_input, bindings)
    if not connection:
        return ""
    handler = globals().get("_tool_" + run["command"].replace("-", "_"))
    if handler is None:
        return ""
    tool_input = hook_input.get("tool_input") or {}
    if hook_input.get("hook_event_name") == "PostToolUseFailure":
        return _on_failure(run, store, env, connection, tool, tool_input, str(hook_input.get("error") or ""))
    response = hook_input.get("tool_response")
    big = notionread.oversize(response)
    response, problem = notionread.full_result(response, hook_input.get("transcript_path"))
    if problem:
        # Never read as an empty result: the call is made again smaller.
        call = "over-" + _call_code(hook_input)
        again = store.get(call) or (tool == "notion-fetch" and "a fetch gives one page whole")
        store.put(call, "it came back so already")
        return ("abrain %s, %s: this %s result was over Claude Code's output limit (%s) and was saved to a file the hook "
                "cannot read (%s). Nothing of it is taken as read, and it is not an empty result: %s." % (
                    run["command"], connection, tool, big["size"], problem,
                    "%s, so the same call would say the same: do not make it again, and report this step as unread" % again if again else
                    "make the call again smaller (a query with data.limit 25 in rows mode or page_size 25 in view mode, or a narrower filter)"))
    note = handler(run, store, env, connection, tool, tool_input, response, bindings) or ""
    text = shortened(run, store, hook_input, note, response, connection, env) if short is not None and not big else None
    if text:
        short.append(text)
    if big and note:
        note = "(Read from the file Claude Code saved: %s.) %s" % (big["size"], note)
    return note




# ---------------------------------------------------------------------------------------------
# /abrain:connect

def _connect_targets(run: dict, env: Optional[dict]) -> List[str]:
    if run["opts"].get("connection"):
        return [run["opts"]["connection"]]
    return session.bound_connections(env)


def _expand_connect(run: dict, store: Store, env: Optional[dict]) -> str:
    folder = session.binding_folder(env)
    bindings, errors = session.load_bindings(folder)
    targets = _connect_targets(run, env)
    run["targets"] = targets
    if run["opts"].get("connection"):
        what = "binds %s" % targets[0]
    else:
        what = ("binds every Notion connection this session holds (each server whose tools end in notion-get-self), "
                "whatever its name%s" % ("; bound here already: %s" % ", ".join(targets) if targets else ""))
    lines = ["abrain connect: %s on this machine; the binding folder is %s.%s" % (
        what, folder, " Dry run: no file is written." if not run["apply"] else "")]
    for name in targets:
        if name in errors:
            lines.append("- %s: its present binding file cannot be read (%s); connect replaces it." % (name, errors[name]))
        elif name in bindings:
            b = bindings[name]
            lines.append("- %s: bound now to the %s pack, %d databases, %d agents." % (
                name, b.get("pack"), len(b.get("databases") or {}), len(b.get("agents") or {})))
        else:
            lines.append("- %s: not bound yet." % name)
    if run["opts"].get("parent"):
        # Since packs 3.0.5 the settings page sits in « Agents », beside the parent page, where a search narrowed to the parent
        # page does not reach: the search runs on the whole workspace.
        lines.append("With --parent, the \"abrain settings\" page bound is the one whose settings name %s as their parent page: notion-search "
                     "for \"abrain settings\" with no page_url and page_size 50 (the settings page may sit beside that page, in « Agents »), then notion-fetch "
                     "of each page found until one names it. A settings page of a structure built under another page, or naming no parent "
                     "page, is not bound." % workspace.dashed(checks.normalize_id(str(run["opts"]["parent"])) or str(run["opts"]["parent"])))
    for name in targets:
        known = _structure(bindings.get(name), _parent_meant(run, bindings.get(name))).get("settings")
        if known:
            lines.append("- %s: its present binding names the settings page, %s: notion-fetch it first, and search only when Notion refuses it or a note says it is not bound." % (
                name, workspace.dashed(known)))
    lines.append("A connection's binding is written once its notion-get-self, the fetch of its \"abrain settings\" page "
                 "and the query of its Agents registry have been read. A connection whose tools are absent from this "
                 "session is not connected here and stays unbound.")
    return "\n".join(lines)


def _parent_meant(run: dict, binding: Optional[dict]) -> Optional[str]:
    """The parent page of the workspace to bind: --parent, else the one this machine is bound to, never swapped for another the search happens to list."""
    return checks.normalize_id(str(run["opts"].get("parent") or (binding or {}).get("parent_page_id") or ""))


def _tool_connect(run, store, env, connection, tool, tool_input, response, bindings) -> str:
    if connection not in run.get("targets", []):
        if run["opts"].get("connection"):
            return ""
        run.setdefault("targets", []).append(connection)  # no connection named: every one read is bound
    if tool == "notion-get-self":
        me = notionread.parse_self(response)
        if not me:
            return "abrain connect, %s: notion-get-self returned no user id; the binding cannot name this machine's Notion user." % connection
        store.put("self-" + connection, me)
        text = "abrain connect, %s: Notion user %s (%s, %s), workspace %s (%s)." % (
            connection, me.get("user_name") or "?", me["user_id"], me.get("user_type") or "type not stated",
            me.get("workspace_name") or "?", me.get("workspace_id") or "?")
        if me.get("user_type") == "bot":
            text += " This connection acts as a bot, not a person: page-level rules on Access never grant it rows."
        return text + _connect_finish(run, store, env, connection, bindings)
    wanted = _parent_meant(run, bindings.get(connection))
    bound = _structure(bindings.get(connection))
    known = bound if bound.get("parent") == wanted else {}
    if tool == "notion-search":
        if wanted:
            hits, _found = _settings_hits(response)
            if checks.normalize_id(str(tool_input.get("page_url") or "")):
                return ("abrain connect, %s: this search was narrowed to a page, and the settings page may sit beside it (in « Agents »), so "
                        "its results are not used. Next: notion-search for \"%s\" with no page_url." % (connection, workspace.SETTINGS_TITLE))
            tried = (store.get("candidates-" + connection) or {}).get("tried") or []
            hits = sorted((h for h in hits if h not in tried), key=lambda h: h != known.get("settings"))
            store.put("searched-" + connection, True)
            store.put("candidates-" + connection, {"hits": hits, "tried": tried})
            if not hits:
                return "abrain connect, %s: the search found no page titled \"%s\", and may miss one. %s" % (
                    connection, workspace.SETTINGS_TITLE, _connect_beside(run, store, connection, wanted, known))
            return "abrain connect, %s: %d page(s) titled \"%s\". Next: notion-fetch %s; the one whose settings name %s as their parent page is bound." % (
                connection, len(hits), workspace.SETTINGS_TITLE, ", then ".join(hits), workspace.dashed(wanted))
        hits, _found = _settings_hits(response)
        if not hits:
            return ("abrain connect, %s: the search found no page titled \"%s\", and may miss one. Nothing is bound. When this workspace carries abrain, the person types "
                    "/abrain:connect --connection %s --parent <its page « Data foundation »>, which reads the page itself; when it does not, its admin builds it with "
                    "/abrain:build-workspace." % (connection, workspace.SETTINGS_TITLE, connection))
        if len(hits) > 1:
            store.put("several-" + connection, hits)
            return ("abrain connect, %s: this workspace holds %d pages titled \"%s\", so %d structures. Without --parent the command cannot tell "
                    "which one to bind: type /abrain:connect --connection %s --parent <the page that structure was built under>. A connection already "
                    "bound keeps its structure when the settings page fetched is the one its binding names." % (
                        connection, len(hits), workspace.SETTINGS_TITLE, len(hits), connection))
        return ""
    if tool == "notion-fetch":
        settings = notionread.parse_settings(response)
        page_id = notionread.fetched_page_id(response)
        if not settings and (_titled_settings(response) or (page_id and page_id == known.get("settings"))) and not store.get("settings-" + connection):
            held = store.get("candidates-" + connection) or {"hits": [], "tried": []}
            store.put("candidates-" + connection, dict(held, tried=list(held.get("tried") or []) + [page_id]))
            left = [h for h in held.get("hits") or [] if h not in store.get("candidates-" + connection)["tried"]]
            return "abrain connect, %s: %s. %s" % (connection, SETTINGS_UNREAD % (workspace.SETTINGS_TITLE, workspace.dashed(page_id) or page_id), (
                "Next: notion-fetch %s." % left[0]) if left else _connect_beside(run, store, connection, wanted, known) if page_id and page_id == known.get("settings") else
                "Its binding is not written, and fetching that page again would say the same: the command is typed again after that.")
        if not settings:
            return (_connect_listed(run, store, connection, wanted, known, page_id, response)
                    or _connect_trashed(run, store, env, connection, notionread.parse_database(response)))
        theirs = checks.normalize_id(str(settings.get("parent_page_id") or ""))
        gone = _in_the_trash(response)
        if wanted and (theirs != wanted or gone):
            # A positive match only: a settings page naming no parent page is not bound under --parent either.
            held = store.get("candidates-" + connection) or {"hits": [], "tried": []}
            tried = list(dict.fromkeys(list(held.get("tried") or []) + [checks.normalize_id(str(page_id or ""))]))
            store.put("candidates-" + connection, dict(held, tried=tried))
            left = [h for h in held.get("hits") or [] if h not in tried]
            why = ("is this workspace's and is in Notion's trash" if theirs == wanted else
                   "belongs to a structure built under another page (%s), not %s" % (workspace.dashed(theirs), workspace.dashed(wanted)) if theirs else "names no parent page")
            if theirs == wanted:
                store.put("in-trash-" + connection, page_id)
            elif theirs:
                store.put("seen-" + connection, (store.get("seen-" + connection) or [bound]) + [_structure(settings)])
            return "abrain connect, %s: the settings page %s %s: it is not bound. %s" % (
                connection, page_id, why, ("Next: notion-fetch %s." % left[0]) if left else _connect_beside(run, store, connection, wanted, known))
        several = store.get("several-" + connection)
        if several and not wanted:
            bound = checks.normalize_id(str((((bindings.get(connection) or {}).get("pages") or {}).get("settings") or {}).get("page_id") or ""))
            if not bound or checks.normalize_id(str(page_id or "")) != bound:
                return ("abrain connect, %s: this workspace holds %d \"%s\" pages and this one is not the page the present binding names: "
                        "it is not bound. Type the command again with --parent <the page that structure was built under>." % (
                            connection, len(several), workspace.SETTINGS_TITLE))
        store.put("settings-" + connection, {"settings": settings, "page_id": page_id})
        registry = ((settings.get("databases") or {}).get("Agents registry") or {}).get("data_source_id")
        problems = workspace.settings_problems(settings, _packs())
        text = "abrain connect, %s: settings read from the page %s: the %s pack %s, modules %s, %d databases; the Agents registry is collection://%s." % (
            connection, page_id, settings.get("pack"), settings.get("pack_version") or "", ", ".join(settings.get("modules") or []) or "none",
            len(settings.get("databases") or {}), registry or "not named")
        if problems:
            text += " The settings page is incomplete: %s." % "; ".join(problems)
        end, newer = _connect_finish(run, store, env, connection, bindings), checks.newer_note(connection, settings, _packs())
        return text + (" %s." % checks._sentence(newer) if newer and newer not in end else "") + end
    if tool == "notion-query-data-sources":
        held = store.get("settings-" + connection)
        if not held:
            return ""
        registry = checks.normalize_id(str(((held["settings"].get("databases") or {}).get("Agents registry") or {}).get("data_source_id") or ""))
        source, _db = session._query_source(tool_input)
        if source and source != registry and store.get("done-" + connection) and connection in bindings:
            return _reflex_page("connect", env, connection, bindings[connection], source, tool_input, response)
        if not registry or source != registry:
            return ""
        rows, has_more = notionread.parse_rows(response)
        try:  # the entities each agent is tied to are read back from its row's relations, or the next binding would lose them
            relations = workspace.registry_relations(workspace.resolved_pack(str(held["settings"].get("pack")), held["settings"].get("modules"), _packs()))
        except checks.PackError:  # named by the settings page's own problems
            relations = []
        agents = workspace.agents_from_rows(rows, relations)
        offset, limit, mode = _reflex().query_window(tool_input)
        if mode == "sql":  # the pages of a registry over 100 rows, each added to the ones before
            agents = dict((store.get("registry-" + connection) or {}).get("agents") or {}, **agents)
            has_more = len(rows) >= limit > 0 or has_more
        store.put("registry-" + connection, {"agents": agents, "has_more": bool(has_more)})
        text = "abrain connect, %s: %d agent row(s) read from the Agents registry." % (connection, len(agents))
        if has_more:  # rows mode gives no cursor (28-12-2026): the whole registry is read again in SQL, in a fixed order
            url = "collection://%s" % workspace.dashed(registry)
            text += " More rows are left, and their agents are unregistered on this machine until they are read. Next: notion-query-data-sources with data %s." % json.dumps(
                {"mode": "sql", "data_source_urls": [url], "query": 'SELECT * FROM "%s" ORDER BY createdTime, url LIMIT 100 OFFSET %d' % (url, offset + limit if mode == "sql" else 0)})
        return text + _connect_finish(run, store, env, connection, bindings)
    return ""


def _connect_beside(run: dict, store: Store, connection: str, wanted: str, known: dict) -> str:
    """What follows a page that is not the settings page of the workspace to bind, when none is left to read: the search, then the pages that
    would list it, « Agents » as the present binding names it and the parent page; then the stop, with what the person does."""
    if not store.get("searched-" + connection):
        return "Next: notion-search through %s for \"%s\" with no page_url and page_size 50." % (connection, workspace.SETTINGS_TITLE)
    looked, dash = store.get("looked-" + connection) or {}, workspace.dashed
    seen = store.get("seen-" + connection) or [known]
    another = "" if run["opts"].get("parent") else " To bind this machine to another workspace: --parent %s." % (
        " or ".join(dict.fromkeys(dash(o["parent"]) for o in seen if o and o["parent"] != wanted)) or "<its page « %s »>" % HOME)
    if wanted not in looked:
        tried = (store.get("candidates-" + connection) or {}).get("tried") or []
        left = [(known.get("settings") if not looked and known.get("settings") not in tried else None, "the settings page of the present binding"),
                (known.get(AGENTS), "its page « %s »" % AGENTS), (wanted, "the parent page")]
        return ("Next: notion-fetch %s: the page a settings page sits on lists it, where a search may miss it. Should Notion refuse the last one, that page is gone or closed to "
                "this person: nothing is bound, and a binding this machine already has stays as it is.%s" % (", then ".join(
                    "%s (%s)" % (dash(p), w) for p, w in left if p and p not in looked), another))
    page, gone = looked[wanted], store.get("in-trash-" + connection)
    meant = _meant(wanted, page["listed"], bool(page["held"]), seen)
    if meant:
        what = "The page --parent names is not the parent page of the workspace it is part of: that one is %s. The same command is typed again with --parent %s." % (dash(meant), dash(meant))
    elif gone:
        what = "It is in Notion's trash (%s): a person restores it there, then the same command is typed again." % dash(gone)
    elif page["held"]:
        what = ("That page holds databases of the pack (%s). In use, the workspace has its settings page somewhere: a person looks for it in the app, in « %s », under that page and in "
                "Notion's trash, and gives its address: a notion-fetch of it goes on from here. One closed to this person is shared with them by the admin. A first build "
                "that stopped before it wrote that page is finished first: its admin types the /abrain:build-workspace line again, with --finish on another machine "
                "than the one that began it." % (", ".join(page["held"]), AGENTS))
    else:
        what = ("That page holds no database of the pack: it is another page than the one the workspace was built under, or the workspace is not set up yet, which its "
                "admin does with /abrain:build-workspace.")
    return ("The \"%s\" page of the workspace under %s was not found, by the search or on the pages read: no structure is bound, and a binding this machine already has "
            "stays as it is. %s%s" % (workspace.SETTINGS_TITLE, dash(wanted), what, another))


def _connect_listed(run: dict, store: Store, connection: str, wanted: Optional[str], known: dict, page: Optional[str], response: Any) -> str:
    """A page ``_connect_beside`` asked for: the settings page it lists, or the next page to read, or the stop. "" for any other page."""
    if not wanted or not page or page not in (wanted, known.get(AGENTS)) or not store.get("searched-" + connection) or store.get("settings-" + connection):
        return ""
    held, looked, children = store.get("candidates-" + connection), dict(store.get("looked-" + connection) or {}), notionread.parse_child_databases(response)
    names = {n for pack in _packs() for n in _pack_names(workspace.resolved_pack(pack, None, _packs()))}
    looked[page] = {"held": [c["name"] for c in children if c["name"] in names],
                    "listed": [c["database_id"] for c in children] + [i for _t, i in notionread.parse_child_pages(response)]}
    store.put("looked-" + connection, looked)
    found = [i for i in _settings_listed(response) if i not in (held.get("tried") or [])]
    if found:
        store.put("candidates-" + connection, dict(held, hits=list(held.get("hits") or []) + found))
        return "abrain connect, %s: this page lists an \"%s\" page the search missed. Next: notion-fetch %s." % (connection, workspace.SETTINGS_TITLE, ", then ".join(found))
    return "abrain connect, %s: this page lists no \"%s\" page to read. %s" % (connection, workspace.SETTINGS_TITLE, _connect_beside(run, store, connection, wanted, known))


def _connect_finish(run, store, env, connection, bindings) -> str:
    me = store.get("self-" + connection)
    held = store.get("settings-" + connection)
    registry = store.get("registry-" + connection)
    if not (me and held and registry is not None):
        waiting = [w for w, have in (("notion-get-self", me), ("the settings page", held), ("the Agents registry query", registry)) if not have and have != {}]
        return " Still to read for %s: %s." % (connection, ", ".join(waiting)) if waiting else ""
    binding = workspace.compose_binding(connection, held["settings"], me, registry.get("agents") or {}, held.get("page_id"))
    workspace.binding_icons(binding, _packs())
    workspace.binding_wikis(binding, _packs())
    problems = workspace.binding_problems(binding, _packs(), me)
    workspace_mismatch = [p for p in problems if p.startswith("the connection reaches workspace")]
    role_note = ""
    folder = session.binding_folder(env)
    old_bindings, _ = session.load_bindings(folder)
    changes = workspace.binding_changes(old_bindings.get(connection), binding)
    summary = "%d databases, %d agents, modules %s, bound user %s" % (
        len(binding["databases"]), len(binding["agents"]), ", ".join(binding["modules"]) or "none", binding["bound_user_id"])
    if workspace_mismatch:
        return " The binding of %s is not written: %s.%s" % (connection, workspace_mismatch[0], role_note)
    room = _perimeter_note(connection, binding, old_bindings, run) + _wiki_note(binding)
    if not run["apply"]:
        return " Dry run: the binding of %s is not written. It would hold %s; changes from the present file: %s.%s%s%s" % (
            connection, summary, "; ".join(changes) or "none", _problems_said(problems, checks.newer_note(connection, binding, _packs())), role_note, room)
    path = workspace.write_binding(folder, binding)
    store.put("done-" + connection, {"path": str(path)})
    return " The binding of %s is written to %s: %s; changes: %s.%s%s%s%s%s" % (
        connection, path, summary, "; ".join(changes) or "none",
        _problems_said(problems, checks.newer_note(connection, binding, _packs())), role_note, room,
        _beyond_note(binding), _reflex_calls(env, connection, binding, " Next, "))


def _problems_said(problems: List[str], newer: str) -> str:
    """The binding's problems for connect's note; that the workspace is newer than the plugin is a sentence of its own, no fault of the binding."""
    left = [p for p in problems if p != newer]
    return (" %s." % checks._sentence(newer) if newer else "") + (" Problems the guard will act on: %s." % "; ".join(left) if left else "")


def _beyond_note(binding: dict) -> str:
    """The fetches that tell whether a database the pack no longer declares is in Notion's trash."""
    try:
        resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())
    except checks.PackError:
        return ""
    beyond = workspace.beyond_pack(binding.get("databases"), resolved)
    return " Next, notion-fetch %s: beyond the pack; one in Notion's trash leaves the binding." % ", ".join(
        "%s (%s)" % (workspace.dashed(i), n) for n, i in beyond.items()) if beyond else ""


def _connect_trashed(run, store, env, connection, database) -> str:
    """A database beyond the pack, fetched after the binding was written: in the trash, it leaves the binding."""
    folder = session.binding_folder(env)
    binding = session.load_bindings(folder)[0].get(connection) if store.get("done-" + connection) else None
    if not binding or not database or not database.get("deleted"):
        return ""
    try:
        resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())
    except checks.PackError:
        return ""
    name = next((n for n, i in workspace.beyond_pack(binding.get("databases"), resolved).items() if i == database["database_id"]), None)
    if name is None:
        return ""
    workspace.write_binding(folder, dict(binding, databases={n: e for n, e in binding["databases"].items() if n != name}))
    return "abrain connect, %s: %s is in Notion's trash: taken out of the binding." % (connection, name)


def _wiki_note(binding: dict) -> str:
    """The wikis and the bootstrap page this binding records, for connect's note; nothing when the pack cannot be read."""
    try:
        resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())
    except checks.PackError:
        return ""
    return " " + workspace.wiki_summary(binding, resolved)


# Push-based context, GBrain's retrieval reflex (lib/reflex.py): the
# alias table that the prompt hook reads, built by /abrain:connect once the binding is written and refreshed
# by /abrain:doctor, one query per entity database, each answered here.

def _reflex():
    try:
        from . import reflex  # type: ignore
    except ImportError:  # loaded as a top-level module, lib/ on sys.path
        import reflex  # type: ignore
    return reflex


def _reflex_specs(binding: dict, resolved: dict) -> List[dict]:
    """The table's reading of each entity database the binding holds: its title, its Aliases and, where
    the pack declares it there, its Sensitive property and the value that means none, and People's Notion account."""
    sensitive = (resolved.get("levels") or {}).get("sensitive") or {}
    specs = []
    for name in workspace.build_order(resolved):
        db = resolved["databases"][name]
        ds = ((binding.get("databases") or {}).get(name) or {}).get("data_source_id")
        if db.get("kind") != "entity" or not ds:
            continue
        props = db.get("properties") or {}

        def has(prop):
            return prop if prop and prop in props and (props[prop] or {}).get("active", True) else None

        aliases = ((db.get("gbrain") or {}).get("fields") or {}).get("aliases") or "Aliases"
        specs.append({"database": name, "data_source_id": ds, "title": db.get("title") or "Name", "aliases": has(aliases),
                      "sensitive": has(sensitive.get("property")), "none": sensitive.get("none") or "None",
                      "account": has("Notion user")})
    return specs


def _reflex_resolved(binding: dict) -> Tuple[dict, Optional[dict]]:
    try:
        resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())
    except checks.PackError:
        return binding, None
    return _present(binding, resolved), resolved


def _reflex_calls(env: Optional[dict], connection: str, binding: dict, lead: str) -> str:
    binding, resolved = _reflex_resolved(binding)
    specs = _reflex_specs(binding, resolved) if resolved else []
    if not specs:
        return ""
    reflex = _reflex()
    return ("%sthe alias table for push-based context (the prompt hook's pointer lines; kept on this machine in %s): one "
            "notion-query-data-sources per entity database, each answered by the hook, which names the next page while one comes "
            "back full (a database whose result says a column does not exist is queried again without it): %s." % (
                lead, reflex.table_folder(session.state_root(env), connection), reflex.first_calls(specs)))


def _reflex_page(command: str, env: Optional[dict], connection: str, binding: dict, source: str, tool_input: dict, response: Any) -> str:
    binding, resolved = _reflex_resolved(binding)
    spec = next((s for s in (_reflex_specs(binding, resolved) if resolved else []) if checks.normalize_id(str(s["data_source_id"])) == source), None)
    if spec is None:
        return ""
    reflex = _reflex()
    if reflex.filtered(tool_input):
        return ("abrain %s, %s, the alias table, %s: this query reads only some rows (a filter, a WHERE or a view), so the table of %s "
                "is left as it is; the query the note named reads every row." % (command, connection, spec["database"], spec["database"]))
    rows, has_more = notionread.parse_rows(response)
    data = session._query_data(tool_input or {})
    kept = data.get("query") is None or session.sql_keeps_columns(data.get("query"))
    catch_all = ((binding.get("catch_all") or {}).get("page_id"),)
    root = session.state_root(env)
    found = reflex.record(root, connection, spec, rows, tool_input, skip_ids=[c for c in catch_all if c], columns_kept=kept, has_more=has_more,
                          me={"id": binding.get("bound_user_id"), "name": binding.get("bound_user_name")})
    text = "abrain %s, %s, the alias table, %s" % (command, connection, reflex.note(spec, found))
    specs = _reflex_specs(binding, resolved)
    done, stopped, total = reflex.status(root, connection, specs)
    if not found["next"] and len(done) + len(stopped) == len(specs):
        text += (" The alias table of %s is complete: %d entity page(s) from %d database(s)%s; the prompt hook adds a pointer line when a "
                 "prompt names one." % (connection, total, len(specs),
                                        " (%s: only the first rows, the server did not page)" % ", ".join(stopped) if stopped else ""))
    return text


def _perimeter_note(connection: str, binding: dict, old_bindings: Dict[str, dict], run: dict) -> str:
    """What the start-up text keeps of the perimeters once this binding is written: the room the
    session text (the tighter of the two) leaves them, and whether each is shown whole."""
    bindings = dict(old_bindings, **{connection: binding})
    found = starttext.perimeter_room(bindings, {}, session.agent_of(run.get("project_dir"), bindings))
    total = sum(found["lengths"].values())
    mine, kept = found["lengths"].get(connection, 0), found["kept"].get(connection, 0)
    text = (" Start-up text: the perimeter lines of this machine's bindings have %d characters in the session text (its limit is %d; "
            "the orders take the rest)" % (found["room"], starttext.LIMIT))
    if total <= found["room"]:
        return text + "; this binding's perimeter (%d characters) is shown whole, with the others (%d in all)." % (mine, total)
    return text + ("; together they take %d, so each is shortened at its end: this binding's perimeter to %d of its %d characters. "
                   "All are shown whole within that room, about %d characters each here; the admin shortens a perimeter on its "
                   "settings page with /abrain:build-workspace --perimeter." % (total, kept, mine, found["room"] // max(len(bindings), 1)))


# ---------------------------------------------------------------------------------------------
# /abrain:digest (lib/inbox.py): typed, or loaded by the Skill tool when a scheduled task asks for it (hooks/observe.py)

DIGEST_LEFT = "Not in this note, for its length: %s. Once these are digested, load abrain:digest again with --connection and one of these names."


def _expand_digest(run: dict, store: Store, env: Optional[dict]) -> str:
    bindings, errors = session.load_bindings(session.binding_folder(env))
    targets = _check_targets(run, bindings, errors)
    run["targets"] = targets
    count = inbox.days(run["opts"].get("since")) or inbox.SINCE
    agent = session.agent_of(run.get("project_dir"), bindings)
    edits, waiting = bool(run["opts"].get("edits")), []  # waiting: the workspaces to digest, with their pack
    lines = ["abrain digest: what waits to be ingested.%s Each read below is answered by the hook." % (
        " Dry run: list what waits, write nothing." if run["opts"].get("dry_run") else "")]
    if not targets:
        lines.append("No workspace is bound on this machine%s: /abrain:connect binds it. Nothing was read or written." % (
            " under that name" if run["opts"].get("connection") else ""))
    for name in targets:
        if name in errors:
            lines.append("%s: its binding file cannot be read (%s): /abrain:connect rewrites it. Leave this workspace." % (name, errors[name]))
            continue
        try:
            resolved = workspace.resolved_pack(str(bindings[name].get("pack")), bindings[name].get("modules"), _packs())
        except checks.PackError as error:  # the others are digested all the same
            lines.append("%s: left out: %s." % (name, checks.newer_note(name, bindings[name], _packs()) or error))
            continue
        rights = (bindings[name].get("agents") or {}).get(agent.get("agent_id"))
        if rights is not None and not (rights.get("enabled") and inbox.INBOX in (rights.get("may_write") or [])):
            # Said before the first write: the guard would refuse the drop after its evidence row was made, and the next digest make a second one.
            lines.append("%s: this repository's agent may not write the Inbox, so it could not close a drop: digest nothing here, and write no row "
                         "from a drop. A person ticks Enabled and adds Inbox to May write on its Agents registry row, then /abrain:connect reads it." % name)
            continue
        waiting.append((name, _present(bindings[name], resolved), resolved))
    whole = [line for at, (name, binding, resolved) in enumerate(waiting) for line in inbox.reads(name, binding, resolved, count, edits, again=bool(at))]
    if len("\n".join(lines + whole)) < DIGEST_ROOM:
        return "\n".join(lines + whole)
    # Too long with each query whole (three workspaces): one that an earlier workspace gave is given by its address alone, and a
    # workspace that still does not fit is left out whole and named, never cut among its queries.
    given: Set[str] = set()
    for at, (name, binding, resolved) in enumerate(waiting):
        own = inbox.reads(name, binding, resolved, count, edits, again=bool(at), given=given)
        rest = DIGEST_LEFT % ", ".join(n for n, _b, _r in waiting[at + 1:]) if waiting[at + 1:] else ""
        if at and len("\n".join(lines + own + [rest])) >= DIGEST_ROOM:
            lines.append(DIGEST_LEFT % ", ".join(n for n, _b, _r in waiting[at:]))
            break
        lines += own
    return _cap(lines, DIGEST_ROOM)


def _tool_digest(run, store, env, connection, tool, tool_input, response, bindings) -> str:
    ds = checks.normalize_id(str((((bindings.get(connection) or {}).get("databases") or {}).get(inbox.INBOX) or {}).get("data_source_id") or ""))
    if connection not in (run.get("targets") or []) or not ds:
        return ""
    if tool == "notion-query-data-sources" and session._query_source(tool_input)[0] == ds:
        rows, has_more = notionread.parse_rows(response)
        return _cap(inbox.drops_note(connection, rows, has_more, bool(run["opts"].get("dry_run"))).split("\n"))
    if tool == "notion-fetch":
        row = notionread.fetched_row(response)
        if row and checks.normalize_id(str(row.get("data_source_id") or "")) == ds:
            return inbox.drop_note(connection, checks._normalize_properties(row.get("properties"), "Title"))
    return ""


# ---------------------------------------------------------------------------------------------
# /abrain:doctor

def _present(binding: dict, resolved: dict) -> dict:
    """The binding with its databases under the pack's present names (an entry renamed carries
    ``formerly``), so that a workspace built with an earlier pack is compared, not reported empty."""
    databases, renamed = workspace.current_names(binding.get("databases"), resolved)
    return dict(binding, databases=databases) if renamed else binding


def _check_targets(run: dict, bindings: Dict[str, dict], errors: Dict[str, str]) -> List[str]:
    wanted = run["opts"].get("connection")
    names = sorted(set(bindings) | set(errors))
    return [n for n in names if not wanted or n == wanted]


def _expand_doctor(run: dict, store: Store, env: Optional[dict]) -> str:
    folder = session.binding_folder(env)
    bindings, errors = session.load_bindings(folder)
    packs = _packs()
    targets = _check_targets(run, bindings, errors)
    run["targets"] = targets
    lines = ["abrain doctor: compares each binding of %s with its pack and, through the reads below, with the live workspace. Doctor writes nothing in Notion; on this machine it refreshes only the alias table, and nothing in a dry run." % folder]
    if not targets:
        lines.append("No binding to compare: /abrain:connect binds this machine.")
    lines += _stopped_here(run["opts"].get("connection"), env)
    for name in targets:
        if name in errors:
            lines.append("- %s: its binding file cannot be read (%s): the guard refuses every write through it." % (name, errors[name]))
            continue
        binding = bindings[name]
        problems = workspace.binding_problems(binding, packs)
        lines.append("- %s: the %s pack, modules %s, %d databases, %d agents%s." % (
            name, binding.get("pack"), ", ".join(binding.get("modules") or []) or "none", len(binding.get("databases") or {}),
            len(binding.get("agents") or {}), (": " + "; ".join(problems)) if problems else ", no local problem"))
    lines += _doctor_repository(run, bindings, env)
    for name in targets:
        if name in errors:
            continue
        binding = bindings[name]
        try:
            resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), packs)
        except checks.PackError:
            continue
        binding = _present(binding, resolved)
        lines.append(_doctor_wikis(name, binding, resolved))
        settings_page = ((binding.get("pages") or {}).get("settings") or {}).get("page_id")
        reads = ["notion-get-self", "notion-fetch %s (the settings page)" % (settings_page or "of the settings page, found by searching \"abrain settings\"")]
        for db_name in workspace.build_order(resolved):
            entry = (binding.get("databases") or {}).get(db_name) or {}
            ds, db_id = entry.get("data_source_id"), entry.get("database_id")
            if db_id:
                # A database's fetch holds its data source's schema and its views.
                reads.append("notion-fetch %s (%s: schema, views)" % (db_id, db_name))
            elif ds:
                reads.append("notion-fetch collection://%s (%s: its schema; no database id in the binding, so its views are not compared)" % (ds, db_name))
            else:
                reads.append("%s: no id in the binding" % db_name)
        for db_name, db_id in workspace.beyond_pack(binding.get("databases"), resolved).items():
            reads.append("notion-fetch %s (%s, beyond the pack: whether it is in the trash)" % (workspace.dashed(db_id), db_name))
        wikis = {n: e for n, e in workspace.wiki_report(binding, resolved)[0] if e.get("page_id") and e.get("data_source_id")}
        reads += ["notion-fetch %s (the wiki %s: its properties)" % (workspace.dashed(e["page_id"]), n) for n, e in wikis.items()]
        for target in _check_icon_pages(binding, resolved):
            if checks.normalize_id(target["id"]) not in {checks.normalize_id(e["page_id"]) for e in wikis.values()}:  # read above
                reads.append("notion-fetch %s (%s: its icon)" % (target["id"], target["label"]))
        records = [n for n in workspace.build_order(resolved) if resolved["databases"][n]["kind"] == "record"]
        # One with no address in the binding (a pack later than the workspace adds it) is in the list above, « no id in the binding »: no read of it.
        rows = ["%s (collection://%s%s)" % (n, ds, ", sorted by Date, newest first" if n == review.TIMELINE else "")
                for n, ds in ((n, ((binding.get("databases") or {}).get(n) or {}).get("data_source_id")) for n in records) if ds]
        # One row of each other: a database whose rows answer is there, whatever its fetch said (skills/doctor, step 3). In few words: this note is near its limit.
        rows += ["%s (collection://%s, limit 1)" % (n, binding["databases"][n]["data_source_id"]) for n in workspace.build_order(resolved)
                 if resolved["databases"][n]["kind"] in ("registry", "catalogue") and ((binding.get("databases") or {}).get(n) or {}).get("data_source_id")]
        lines.append("Reads through %s, each answered by the hook: %s. Then the rows of each record database, with notion-query-data-sources "
                     "and data {mode rows, data_source_url, limit 100}: %s." % (name, "; ".join(reads), "; ".join(rows)))
        if not run["opts"].get("dry_run"):
            lines.append(_reflex_calls(env, name, bindings[name], "Then, for %s, " % name))
    return _cap([line for line in lines if line])


def _stopped_here(connection: Optional[str], env: Optional[dict]) -> List[str]:
    """A line for each build this machine began and did not finish, as its journal says (``journal``), bound or not."""
    folder = session.journal_root(env) / "builds"
    out = []
    for path in sorted(p for p in folder.glob("*") if p.is_dir()) if folder.is_dir() else []:
        book = Store(path)
        if (connection and path.name != session._SAFE.sub("_", connection)) or not any(book.keys(k) for k in ("created-", "altered-", "renamed-", "computed-", "page-")):
            continue
        made = [str((book.get(k) or {}).get("name")) for k in book.keys("created-")]
        out.append("- %s: a build stopped before its end on this machine%s. Nothing is lost: until it is finished, sessions follow what the settings page "
                   "says; /abrain:build-workspace typed again goes on from there and makes nothing twice." % (
                       path.name, " (it made %s)" % ", ".join(made) if made else ""))
    return out


def _halfway(store: Store, connection: str, binding: dict, resolved: dict, name: str, schema: dict) -> str:
    """A build another machine began and did not finish, told from the workspace alone: the settings page names an earlier pack, and a
    database already has what a later one adds. Said once."""
    version = store.get("pack-" + connection)
    built, props = checks._version(version), resolved["databases"][name]["properties"]
    if not built or built >= checks._version(resolved.get("version")) or store.get("halfway-" + connection):
        return ""
    newer = [p for p in schema.get("properties") or {} if (props.get(p) or {}).get("active") and checks._version((props.get(p) or {}).get("since")) > built]
    if not newer:
        return ""
    store.put("halfway-" + connection, True)
    return ("abrain doctor, %s: a build stopped halfway: the settings page still names the pack %s, and %s already has %s. Nothing is lost: until it is "
            "finished, sessions follow the earlier pack; /abrain:build-workspace typed again goes on from there." % (connection, version, name, ", ".join(newer)))


def _unlisted(connection: str, binding: dict, resolved: dict, response: Any) -> str:
    """The databases a page of the structure holds that bear the name of one of the pack's, and that the binding does not know."""
    page = notionread.fetched_page_id(response)
    ours = {checks.normalize_id(str(i or "")) for i in [binding.get("parent_page_id"), *[(e or {}).get("page_id") for e in (binding.get("containers") or {}).values()]]}
    if not page or page not in ours:
        return ""
    found = [c["name"] for c in notionread.parse_child_databases(response) if c["name"] in workspace.build_order(resolved) and c["name"] not in (binding.get("databases") or {})]
    return ("abrain doctor, %s: this page holds %s, which the settings page does not list: a build stopped after it made it. /abrain:build-workspace typed "
            "again takes it as it is, and makes no second one." % (connection, " and ".join(found))) if found else ""


def _check_wiki(connection: str, binding: dict, resolved: dict, database: dict, schema: Optional[dict]) -> Optional[str]:
    """A recorded wiki, fetched by its page: whether the next build can give it the pack's properties, and whether it will ask first. None
    when the database is no recorded wiki."""
    tied = {w["name"]: ((binding.get("pages") or {}).get(w["page"]) or {}).get("data_source_id") for w in workspace.pack_wikis(resolved) if w.get("page")}
    held = dict({n: e.get("data_source_id") for n, e in (binding.get("wikis") or {}).items() if isinstance(e, dict)}, **{n: s for n, s in tied.items() if s})
    name = next((n for n, s in held.items() if checks.normalize_id(str(s or "")) in (database.get("data_source_ids") or [])), None)
    if name is None:
        return None
    if ((binding.get("wikis") or {}).get(name) or {}).get(workspace.ASIDE):
        return "abrain doctor, %s, the wiki %s: left aside by its admin, so it is not compared." % (connection, name)
    if not schema:
        return "abrain doctor, %s, the wiki %s: its properties could not be read from this fetch." % (connection, name)
    ids = dict({n: {"data_source_id": "0" * 31 + "1"} for n in workspace.build_order(resolved)}, **(binding.get("databases") or {}))
    statements, blocked = workspace.wiki_columns(resolved, name, schema, ids)
    if blocked:
        return ("abrain doctor, %s, the wiki %s: it cannot take a property of the pack: %s: /abrain:build-workspace stops on it before its first write "
                "(fix: a person renames that property in the app%s)." % (
                    connection, name, "; ".join(blocked), "" if name in tied else "; or --wiki \"%s=none\" leaves this wiki aside" % name))
    if statements:
        ours = {checks.normalize_id(str(i or "")) for i in [binding.get("parent_page_id"), *[(e or {}).get("page_id") for e in (binding.get("containers") or {}).values()]]}
        named = name not in tied and not ours & set(database.get("above") or [])
        return "abrain doctor, %s, the wiki %s: it lacks %s (fix: /abrain:build-workspace typed again adds them%s)." % (
            connection, name, ", ".join(_column_of(s) for s in statements), ", with --wiki \"%s=%s\", since it sits outside the parent page" % (
                name, workspace.dashed(database["database_id"])) if named else "")
    return "abrain doctor, %s, the wiki %s: it has the properties the pack gives every wiki." % (connection, name)


def _doctor_repository(run: dict, bindings: Dict[str, dict], env: Optional[dict]) -> List[str]:
    """The doctor's repository section (GBrain's wiring check, "gbrain doctor warns when the block is missing, stale or damaged",
    https://github.com/garrytan/gbrain/blob/555ccfb/docs/guides/setup.md?plain=1#L343-L344), offline: the markers; whether Claude reads
    the file that holds them; the agent id against the origin; its registry row in this machine's binding, and Enabled; each entity
    line against the alias table; the settings keys setup writes; a disableClaudeAiConnectors true in this repository's settings."""
    root = _repo_root(run.get("project_dir"))
    if not root:
        return ["- This folder is in no Git repository: it holds no abrain lines and has no agent; its writes are its person's."]
    lines = []
    agent = session.agent_of(str(root), bindings)
    target = workspace.instruction_file(root)
    text = _read(target) or ""
    shown = workspace.shown(root, target)
    state, what = workspace.block_state(text)
    if state == "none":
        lines.append("- This repository holds no abrain lines (%s has none): /abrain:setup writes them." % shown)
    elif state == "damaged":
        lines.append("- %s: damaged markers (%s): /abrain:setup leaves the file as it is; mend or remove them, then run it again." % (shown, what))
    elif state == "older":
        lines.append("- %s: the abrain lines' start marker has no end marker (an older block): /abrain:setup run again rewrites it." % shown)
    else:
        lines.append("- %s holds the abrain lines, %s, both markers." % (shown, "format 2" if workspace.FORMAT_COMMENT in text else
                                                                       "format 1 (with a connection name): /abrain:setup run again rewrites them in format 2"))
    if state != "none":
        unread = workspace.outside(root, target) or workspace.unread_reason(root, target)
        if unread:
            lines.append("- %s." % unread)
    ident = agent.get("agent_id")
    if ident and not agent.get("mismatch"):
        connection = agent.get("connection")
        row = ((bindings.get(connection) or {}).get("agents") or {}).get(ident) if connection else None
        line = "- This folder's agent: %s, which its lines name and its origin gives; " % ident
        if row is None:
            line += ("registered in no binding of this machine: its writes are an unregistered agent's, private only, until its registry row "
                     "exists (/abrain:setup creates it) and /abrain:connect reads it.")
        elif not row.get("enabled"):
            line += "its registry row in %s is not Enabled: the guard refuses its writes (a person ticks Enabled on the row in Notion)." % connection
        else:
            held = rights.of(bindings, connection, agent)
            line += "registered in %s (row %s), Enabled; it writes alone: %s." % (
                connection, workspace.dashed(row.get("page_id")) or "?",
                "what its May write allows (nobody chose its rights)" if held is None else held.get("stale") or rights.scope(
                    held, workspace.resolved_pack(str((bindings.get(connection) or {}).get("pack")), (bindings.get(connection) or {}).get("modules"), _packs())))
        lines.append(line)
    elif agent.get("mismatch"):
        lines.append("- The abrain lines name %s, another repository's id%s, so its writes are an unregistered agent's: private only, until "
                     "/abrain:setup rewrites the lines. A repository renamed or moved: its old address gives the old id." % (
                         agent["mismatch"], "; the origin gives %s" % agent["origin_id"] if agent.get("origin_id") else " in a folder with no origin address"))
    elif agent.get("origin_id"):
        lines.append("- This folder is its person's: no abrain lines name an agent here, so its writes are its person's; its origin "
                     "gives %s, which /abrain:setup would name." % agent["origin_id"])
    else:
        lines.append("- This folder has no agent id (no origin address): its writes are its person's.")
    tables: Dict[str, Optional[dict]] = {}
    unbuilt, checked = [], 0
    pack = agent.get("side") or "company"
    for entity in workspace.entities_in_lines(text) if state in ("whole", "older") else []:
        connection = (agent.get("connection") if entity["side"] == pack else None) or session._connection_for(None, entity["side"], None, bindings)
        if not connection:
            continue
        if connection not in tables:
            tables[connection] = _reflex().table_pages(session.state_root(env), connection)
        pages = tables[connection]
        if pages is None:
            if connection not in unbuilt:
                unbuilt.append(connection)
            continue
        checked += 1
        page = pages.get(checks.normalize_id(entity["url"]) or "")
        label = "« %s » (%s)" % (entity.get("title") or entity["url"], entity["database"])
        if page is None:
            lines.append("- Entity line %s: absent from the alias table of %s: Sensitive, in the trash or removed (one notion-fetch of %s tells "
                         "which), or made since the table was built." % (label, connection, entity["url"]))
        elif page["name"] != entity.get("title"):
            lines.append("- Entity line %s: its page is now titled « %s »: /abrain:setup run again refreshes the line." % (label, page["name"]))
    for connection in unbuilt:
        lines.append("- The alias table of %s is not built on this machine, so the entity lines are not compared (/abrain:connect builds it, "
                     "and this doctor run refreshes it)." % connection)
    settings_text = _read(root / ".claude" / "settings.json")
    try:
        settings = json.loads(settings_text) if settings_text and settings_text.strip() else {}
    except ValueError:
        settings = None
    if not isinstance(settings, dict):
        lines.append("- .claude/settings.json cannot be read as a JSON object: Claude Code skips it, and /abrain:setup leaves it as it is.")
        settings = {}
    elif settings.get("autoMemoryEnabled") is not False:
        lines.append("- .claude/settings.json does not turn Claude Code's automatic memory off (autoMemoryEnabled false): /abrain:setup writes it "
                     "in every repository.")
    marketplace = workspace.marketplace(bindings.get(agent.get("connection") or ""))
    if marketplace and state != "none":
        key = "%s@%s" % (workspace.plugin_name(), marketplace)
        if ((settings.get("enabledPlugins") or {}) if isinstance(settings.get("enabledPlugins"), dict) else {}).get(key) is not True:
            lines.append("- .claude/settings.json does not enable %s (enabledPlugins): /abrain:setup writes it." % key)
    for name in (".claude/settings.json", ".claude/settings.local.json"):
        try:
            data = json.loads(_read(root / name) or "{}")
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("disableClaudeAiConnectors") is True:
            lines.append("- %s sets disableClaudeAiConnectors true: claude.ai connectors are off in this repository, for everyone whose sessions "
                         "load this file (a true in any settings file applies, https://code.claude.com/docs/en/settings-reference#disableclaudeaiconnectors); "
                         "a person whose Notion connection is a claude.ai connector has none here." % name)
    return lines


def _doctor_wikis(connection: str, binding: dict, resolved: dict) -> str:
    """The wikis and the bootstrap page the binding records, and what it lacks with its fix."""
    recorded, missing, boot = workspace.wiki_report(binding, resolved)
    if not missing and boot:
        return "abrain doctor, %s: the binding records every wiki of the pack and the Brain manual's bootstrap page." % connection
    lacks = ", ".join(missing)
    if not boot:
        lacks = (lacks + ", nor " if lacks else "") + "the Brain manual's bootstrap page"
    return "abrain doctor, %s: the binding records the wikis %s; not %s: %s." % (
        connection, ", ".join(n for n, _e in recorded) or "none", lacks, workspace.WIKI_FIX)


def _tool_doctor(run, store, env, connection, tool, tool_input, response, bindings) -> str:
    if connection not in run.get("targets", []) or connection not in bindings:
        return ""
    binding = bindings[connection]
    packs = _packs()
    try:
        resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), packs)
    except checks.PackError as error:
        return "abrain doctor, %s: %s." % (connection, checks.newer_note(connection, binding, packs) or "the binding's pack cannot be resolved (%s)" % error)
    binding = _present(binding, resolved)
    if tool == "notion-get-self":
        me = notionread.parse_self(response)
        if not me:
            return ""
        problems = []
        if checks.normalize_id(str(binding.get("bound_user_id") or "")) != me["user_id"]:
            problems.append("the binding names the Notion user %s, the connection signs in as %s" % (binding.get("bound_user_id"), me["user_id"]))
        if binding.get("workspace_id") and checks.normalize_id(str(binding["workspace_id"])) != me.get("workspace_id"):
            problems.append("the binding is for workspace %s, the connection reaches %s" % (binding["workspace_id"], me.get("workspace_id")))
        told = "abrain doctor, %s: %s." % (connection, "; ".join(problems) if problems else "the connection reaches the bound workspace as the bound user")
        return told + "\n" + review.reads(connection, binding, resolved)  # here, not in the first note: that one is near its limit
    if tool == "notion-fetch":
        settings = notionread.parse_settings(response)
        if settings:
            settings = session.with_import(settings)
            store.put("pack-" + connection, settings.get("pack_version"))
            newer = checks.newer_note(connection, settings, packs)
            if newer:  # compared with an earlier pack, its settings would only send to /abrain:connect or to the build
                return "abrain doctor, %s: %s." % (connection, newer)
            return "\n".join(p for p in (_check_settings(connection, binding, settings, resolved), _check_version(connection, resolved, settings),
                                          _check_containers(connection, resolved, settings),
                                          _check_page_icon(connection, binding, resolved, response, settings)) if p)
        database = notionread.parse_database(response)
        schema = notionread.parse_schema(response)
        parts = []
        gone = next((n for n, i in workspace.beyond_pack(binding.get("databases"), resolved).items()
                     if database and database.get("deleted") and i == database["database_id"]), None)
        if gone:
            return "abrain doctor, %s: %s is in Notion's trash and still listed: the admin's /abrain:build-workspace, then /abrain:connect, take it off." % (connection, gone)
        wiki = _check_wiki(connection, binding, resolved, database, schema) if database else None
        if wiki is not None:
            return wiki
        if database:
            parts.append(_check_views(connection, binding, database))
            parts.append(_check_database_icon(connection, binding, resolved, database))
            parts.append(_check_database_container(connection, binding, resolved, database))
            name, kind = checks._target_in_binding(binding, database["database_id"])
            lacking = pagetemplates.missing_line(resolved, name if kind == "database" else None, database)
            parts.append("abrain doctor, %s, %s: %s" % (connection, name, lacking) if lacking else "")
            unsaid = labels.missing_line(resolved, name if kind == "database" else None, database)
            parts.append("abrain doctor, %s, %s: %s" % (connection, name, unsaid) if unsaid else "")
        elif not schema:
            found = (_check_page_icon(connection, binding, resolved, response) or _check_row_icon(store, connection, binding, resolved, response),
                     review.fetched(store, connection, response), _unlisted(connection, binding, resolved, response))
            if notionread.fetched_page_id(response) in (store.get("sample-" + connection) or []) and found[0]:  # a row named for its icon alone
                _compared(run, "whether this row has an icon", "its properties and its text")
            return "\n".join(p for p in found if p)
        if schema:
            parts.append(_check_schema(connection, binding, resolved, schema))
            name, kind = checks._target_in_binding(binding, schema.get("data_source_id") or "")
            if kind == "database" and name in resolved["databases"]:
                parts.append(_halfway(store, connection, binding, resolved, name, schema))
                parts.append(review.schema_line(connection, name, resolved["databases"][name], schema))
                if resolved["databases"][name]["active"]:
                    _compared(run, "its properties with the pack's%s" % (
                        ", its list of views with the binding's, its icon, place, page templates and description" if database else ""),
                              "its views' own settings, and whatever else it holds" if database else "its views, and whatever else it holds")
        elif database:
            name, kind = checks._target_in_binding(binding, database["database_id"])
            ds = ((binding.get("databases") or {}).get(name) or {}).get("data_source_id") if kind == "database" else None
            if ds:
                parts.append("abrain doctor, %s, %s: this result holds no schema; notion-fetch collection://%s for it." % (connection, name, ds))
        return _cap([p for p in parts if p])
    if tool == "notion-query-data-sources":
        source, _db = session._query_source(tool_input)
        name, kind = checks._target_in_binding(binding, source) if source else (None, None)
        node = (session._query_data(tool_input or {}).get("filter") or {})
        conditions = [str(f.get("property")) for f in node.get("filters") or [] if isinstance(f, dict)] if isinstance(node, dict) else []
        if name and conditions and (kind == "wiki" or name in resolved["databases"]):  # what waits for a person: never a row audit
            rows, has_more = notionread.parse_rows(response)
            told = review.answer(store, connection, resolved, name, kind, rows, has_more, conditions,
                                 _reflex().table_pages(session.state_root(env), connection))
            if told is not None:
                return told
        if kind != "database" or name not in resolved["databases"]:
            return ""
        if resolved["databases"][name]["kind"] == "entity" and _reflex().query_window(tool_input)[2] == "sql":
            # The alias table's query (SQL mode, three columns): never a row audit. A dry run refreshes nothing.
            return "" if run["opts"].get("dry_run") else _reflex_page("doctor", env, connection, bindings[connection], source, tool_input, response)
        if resolved["databases"][name]["kind"] in ("registry", "catalogue"):
            return "abrain doctor, %s, %s: its rows answer, so the database is there; one whose fetch was refused is closed to this person." % (connection, name)
        rows, has_more = notionread.parse_rows(response)
        if name == review.TIMELINE:
            review.keep_dates(store, connection, resolved, rows)
        found = workspace.audit_rows(resolved, name, rows, binding)
        lines = ["abrain doctor, %s, %s: %d row(s) read%s." % (connection, name, len(rows), ", the first ones only" if has_more else "")]
        if rows:
            store.put("sample-" + connection, sorted(set(store.get("sample-" + connection) or []) | {p for p, _props in rows[:3]}))
            lines.append("Their icons: no query returns a row's icon (rows, view and SQL modes, as recorded on 03-12-2026), so doctor counts "
                         "them on a sample: notion-fetch %s." % ", ".join(workspace.dashed(p) or p for p, _props in rows[:3]))
        words = {"required": "missing a required field", "sensitive_open": "Sensitive and open to a group",
                  "catch_all": "filed under the catch-all (a pattern there is the sign the pack needs a type)",
                  "no_original": "with no Original link (a query shows no page text: an « Original: » line there answers for it)"}
        for key in ("required", "sensitive_open", "catch_all", "no_original"):
            if found[key]:
                lines.append("- %d %s: %s." % (len(found[key]), words[key], "; ".join(found[key][:25])))
        if len(lines) == 1:
            lines[0] += " No row misses a required field or is Sensitive and open to a group."
        if rows and all(len(found[key]) <= 25 for key in words):  # each row found is named in the note, not the first ones alone
            _compared(run, "each of the %d rows for its required fields, a Sensitive one open to a group, the catch-all, a source with no original" % len(rows),
                      "what else the rows say%s" % ("; and the rows after these: has_more is true, only the first ones were read" if has_more else ""))
        return _cap(lines)
    return ""


# What /abrain:doctor reads of the icons. A database's icon
# is in its fetch (<database ... icon="...">), a page's in its fetch's "icon"; no query returns a
# row's icon, so rows are counted on a sample the note names.

def _check_icon_pages(binding: dict, resolved: dict) -> List[dict]:
    """The pages of a binding whose icon the pack gives, but the settings page (read anyway):
    the parent page, the wiki and README pages, the catch-all row; each with its id."""
    out = []
    parent = binding.get("parent_page_id")
    if parent and (resolved.get("parent_page") or {}).get("icon"):
        out.append({"id": workspace.dashed(parent), "label": "the parent page", "icon": resolved["parent_page"]["icon"]})
    for container in workspace.containers(resolved):  # packs 3.0.5: « Hubs » and « Agents », as the binding records them
        made = ((binding.get("containers") or {}).get(container["name"]) or {}).get("page_id")
        if container.get("role") != "parent" and made and container.get("icon"):
            out.append({"id": workspace.dashed(made), "label": "the container « %s »" % container["name"], "icon": container["icon"]})
    on = {"core"} | set(resolved["modules_on"])
    for name in ("wiki", "readme"):
        page = resolved["pages"].get(name)
        made = ((binding.get("pages") or {}).get(name) or {}).get("page_id")
        if page and page["module"] in on and made and page.get("icon"):
            out.append({"id": workspace.dashed(made), "label": "the %s page" % ("README" if name == "readme" else name), "icon": page["icon"]})
    catch = resolved.get("catch_all") or {}
    made = (binding.get("catch_all") or {}).get("page_id")
    if catch and made:
        out.append({"id": workspace.dashed(made), "label": "the catch-all row %s" % catch["row"], "icon": checks.row_icon(resolved, catch["database"], catch["row"])})
    return out


def _icon_line(connection: str, label: str, have: Optional[str], want: Optional[str], how: str, fix: Optional[str] = None) -> str:
    if checks.same_icon(have, want):
        return "abrain doctor, %s, %s: its icon is the pack's, %s." % (connection, label, want)
    if have:
        return "abrain doctor, %s, %s: its icon is %s, the pack's is %s: no command changes an icon already there." % (connection, label, have, want)
    return "abrain doctor, %s, %s: its icon is %s; the pack gives %s (fix: %s)." % (
        connection, label, have or "none", want, fix or "/abrain:build-workspace typed again sets it, %s" % how)


def _check_containers(connection: str, resolved: dict, settings: dict) -> str:
    """Packs 3.0.5: the containers the settings page records. One with no page leaves its databases under the parent
    page (a structure built before 3.0.5 keeps working), named with its fix; the locks are not read, no hosted tool exposing them."""
    found = workspace.containers(resolved)
    if not found:
        return ""
    held = workspace.recorded_containers(settings, settings.get("parent_page_id"), resolved)
    missing = [c["name"] for c in found if c["name"] not in held]
    text = ("abrain doctor, %s: the containers %s." % (connection, ", ".join("%s %s" % (n, workspace.dashed(i)) for n, i in held.items()))
            if held else "abrain doctor, %s: the settings page records no container." % connection)
    if missing:
        text += (" No page is recorded for %s, so its databases sit under the parent page (fix: the admin makes the page beside the "
                 "parent page in the app, moves its databases into it, then types /abrain:build-workspace --container "
                 "\"<container>=<page>\")." % ", ".join("« %s »" % m for m in missing))
    return text + (" Whether each is locked (Lock page, and Lock database on its bases) is not read: no hosted tool exposes it; it is "
                   "checked in the app.")


def _check_database_container(connection: str, binding: dict, resolved: dict, database: dict) -> str:
    """Packs 3.0.5: a database whose container the binding records sits under that container's page; one moved elsewhere is named."""
    name, kind = checks._target_in_binding(binding, database.get("database_id") or "")
    container = workspace.container_of(resolved, name) if kind == "database" and name in resolved["databases"] else None
    page = checks.normalize_id(str(((binding.get("containers") or {}).get(container) or {}).get("page_id") or "")) if container else None
    parent = checks.normalize_id(str(database.get("parent_page_id") or ""))
    if not page or not parent:
        return ""
    if parent == page:
        return "abrain doctor, %s, %s: it sits in its container « %s »." % (connection, name, container)
    return ("abrain doctor, %s, %s: its parent is the page %s, not its container « %s » (fix: move it back under « %s », ••• › Move to; "
            "its ids, rows, relations and views stay)." % (connection, name, workspace.dashed(parent), container, container))


def _check_database_icon(connection: str, binding: dict, resolved: dict, database: dict) -> str:
    """A database's icon is read from its fetch; a missing one is set by the admin, in the app or through Notion's REST API,
    never by a hosted tool (which keeps none: seen 03-12-2026)."""
    name, kind = checks._target_in_binding(binding, database.get("database_id") or "")
    db = resolved["databases"].get(name) if kind == "database" else None
    if not db or not db.get("icon"):
        return ""
    return _icon_line(connection, name, database.get("icon"), db["icon"], "",
                      fix="the admin sets it, in the app or through Notion's REST API; /abrain:build-workspace does not")


def _check_page_icon(connection: str, binding: dict, resolved: dict, response: Any, settings: Optional[dict] = None) -> str:
    page_id = notionread.fetched_page_id(response)
    if settings is not None:
        target = {"label": "the settings page", "icon": (resolved["pages"].get("settings") or {}).get("icon")}
    else:
        target = next((t for t in _check_icon_pages(binding, resolved) if checks.normalize_id(t["id"]) == page_id), None)
    if not target or not target.get("icon"):
        return ""
    known, icon = notionread.page_icon(response)
    if not known:
        return "abrain doctor, %s, %s: its fetch names no icon (not even null), so it is not compared." % (connection, target["label"])
    how = "in the settings page's rewrite" if settings is not None else "with notion-update-page, icon only"
    text = _icon_line(connection, target["label"], icon, target["icon"], how)
    if settings is not None and not binding.get("parent_page_id") and settings.get("parent_page_id") and (resolved.get("parent_page") or {}).get("icon"):
        text += ("\nabrain doctor, %s: the binding names no parent page (written before the plugin kept it; /abrain:connect adds it): "
                 "notion-fetch %s (the parent page: its icon)." % (connection, workspace.dashed(settings["parent_page_id"])))
    return text


def _check_row_icon(store: Store, connection: str, binding: dict, resolved: dict, response: Any) -> str:
    """A row fetched on the query note's sample: counted with or without its icon."""
    row = notionread.fetched_row(response)
    if not row or not row.get("data_source_id"):
        if checks.normalize_id(str(binding.get("parent_page_id") or "")) == notionread.fetched_page_id(response) and (resolved.get("parent_page") or {}).get("icon"):
            known, icon = notionread.page_icon(response)
            return _icon_line(connection, "the parent page", icon, resolved["parent_page"]["icon"], "with notion-update-page, icon only") if known else ""
        return ""
    name, kind = checks._target_in_binding(binding, row["data_source_id"])
    if kind != "database" or name not in resolved["databases"]:
        return ""
    known, icon = notionread.page_icon(response)
    seen = store.get("rowicons-" + name) or {"rows": [], "none": []}
    if row["page_id"] not in seen["rows"]:
        seen["rows"].append(row["page_id"])
        if known and not icon:
            seen["none"].append(row["page_id"])
        store.put("rowicons-" + name, seen)
    want = (resolved["databases"].get(name) or {}).get("icon")
    return ("abrain doctor, %s, %s: %d of the %d row(s) fetched have no icon (a sample: no query returns a row's icon). A row made "
            "from now on takes %s; one made before keeps none until a person or the import sets it." % (
                connection, name, len(seen["none"]), len(seen["rows"]), want))


def _check_version(connection: str, resolved: dict, settings: dict) -> str:
    if not settings.get("pack_version") or str(settings["pack_version"]) == str(resolved.get("version")):
        return ""
    return ("abrain doctor, %s: the settings page names the %s pack %s; this plugin carries %s. /abrain:build-workspace typed again brings the "
            "workspace to it: what it would send is what the other notes list as a fix, and the settings page's rewrite." % (
                connection, settings.get("pack"), settings["pack_version"], resolved.get("version")))


def _check_settings(connection: str, binding: dict, settings: dict, resolved: dict) -> str:
    stale = []
    live = dict(settings.get("databases") or {})
    # Beyond the pack and not in the binding: connect took it out, being in the trash; the admin's build takes it off the page.
    off = [n for n in workspace.beyond_pack(live, resolved) if n not in (binding.get("databases") or {})]
    live = {n: e for n, e in live.items() if n not in off}
    bound = binding.get("databases") or {}
    for name in sorted(set(live) | set(bound)):
        a = checks.normalize_id(str((live.get(name) or {}).get("data_source_id") or ""))
        b = checks.normalize_id(str((bound.get(name) or {}).get("data_source_id") or ""))
        if a != b:
            stale.append("%s (settings page %s, binding %s)" % (name, a or "none", b or "none"))
    others = [key for key in ("pack", "pack_version", "perimeter", "owner_user_id", "company_group_id")
              if settings.get(key) and settings.get(key) != binding.get(key)]
    for wiki, entry in sorted((settings.get("wikis") or {}).items()):  # a wiki the settings page records and the binding lacks
        bound = ((binding.get("wikis") or {}).get(wiki) or {})
        if any(v and checks.normalize_id(str(v)) != checks.normalize_id(str(bound.get(k) or "")) for k, v in (entry or {}).items()) or bool(
                (entry or {}).get(workspace.ASIDE)) != bool(bound.get(workspace.ASIDE)):
            others.append("the wiki %s" % wiki)
    boot = (((settings.get("pages") or {}).get(workspace.BOOTSTRAP) or {}).get("page_id"))
    if boot and checks.normalize_id(str(boot)) != checks.normalize_id(str((((binding.get("pages") or {}).get(workspace.BOOTSTRAP) or {}).get("page_id")) or "")):
        others.append("the bootstrap page")
    if sorted(settings.get("modules") or []) != sorted(binding.get("modules") or []):
        others.append("modules")
    tail = (" The settings page still lists %s, beyond the pack and not in the binding: the admin's /abrain:build-workspace takes it off when "
            "it is in Notion's trash." % ", ".join(off)) if off else ""
    if not stale and not others:
        return "abrain doctor, %s: the binding matches the settings page.%s" % (connection, tail)
    text = "abrain doctor, %s: the binding is stale, /abrain:connect rebuilds it.%s" % (connection, tail)
    if stale:
        text += " Pack databases whose id differs from the binding: %s; until then the guard reads their rows as plain pages." % "; ".join(stale)
    if others:
        text += " Settings that differ: %s." % ", ".join(others)
    return text


def _check_views(connection: str, binding: dict, database: dict) -> str:
    """The views of a fetched pack database against the binding's ``view_ids``: a view the
    binding does not list (its rows are not kept for the guard), a view it lists that is gone,
    and a database in the trash."""
    name, kind = checks._target_in_binding(binding, database.get("database_id") or "")
    if kind != "database":
        return ""
    entry = (binding.get("databases") or {}).get(name) or {}
    live = notionread.own_view_ids(database, entry.get("data_source_id"))
    listed = workspace.view_list(entry.get("view_ids"))
    unlisted = [v for v in live if v not in listed]
    gone = [v for v in listed if v not in live]
    lines = []
    if database.get("deleted"):
        lines.append("abrain doctor, %s, %s: this database is in the trash in Notion: restore it, or the admin rebuilds it with /abrain:build-workspace." % (connection, name))
    if unlisted:
        lines.append("abrain doctor, %s, %s: %d view(s) the binding does not list: %s. A query of one of them keeps nothing for the guard, "
                     "which then asks for a fetch. The admin's /abrain:build-workspace run again records them on the settings page; "
                     "each person's /abrain:connect then reads them." % (connection, name, len(unlisted), ", ".join("view://%s" % workspace.dashed(v) for v in unlisted)))
    if gone:
        lines.append("abrain doctor, %s, %s: the binding lists %d view(s) the database no longer has: %s; /abrain:connect after the settings page is rewritten drops them." % (
            connection, name, len(gone), ", ".join("view://%s" % workspace.dashed(v) for v in gone)))
    if not lines:
        lines.append("abrain doctor, %s, %s: its %d view(s) are the binding's." % (connection, name, len(live)))
    return "\n".join(lines)


def _check_schema(connection: str, binding: dict, resolved: dict, schema: dict) -> str:
    ds = schema.get("data_source_id")
    name = None
    if ds:
        found, kind = checks._target_in_binding(binding, ds)
        name = found if kind == "database" else None
    if name is None:
        titled = [n for n, db in resolved["databases"].items() if n == schema.get("title")]
        if titled:
            return "abrain doctor, %s: the data source %s is titled %s, and the binding names another id for %s: /abrain:connect, or the settings page is wrong." % (
                connection, ds, titled[0], titled[0])
        return ""
    db = resolved["databases"].get(name)
    if db is None or not db["active"]:
        return "abrain doctor, %s: %s is in the binding, and its module is off or the pack does not declare it (an earlier pack's database stays in Notion until the admin decides)." % (connection, name)
    findings = workspace.diff_database(db, schema, binding.get("databases") or {}, binding.get("pages") or {})
    former = ((binding.get("databases") or {}).get(name) or {}).get("formerly")
    if former:
        findings.insert(0, {"kind": "rename", "property": name, "statement": None,
                            "detail": "the database is named %s, as an earlier pack named it; the pack names it %s (/abrain:build-workspace typed again renames it)" % (former, name)})
    if not findings:
        return "abrain doctor, %s, %s: the live database matches the pack." % (connection, name)
    lines = ["abrain doctor, %s, %s: %d difference(s) from the pack:" % (connection, name, len(findings))]
    for f in findings:
        lines.append("- %s%s" % (f["detail"], " (fix: %s)" % f["statement"] if f.get("statement") else ""))
    return _cap(lines)


# ---------------------------------------------------------------------------------------------
# /abrain:setup

def _read(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _repo_root(project_dir: Optional[str]) -> Optional[Path]:
    if not project_dir or not Path(project_dir).exists():
        return None
    root, _git = session._git_dir(Path(project_dir))
    return root


def _fold(text: Any) -> str:
    return " ".join(str(text or "").split()).casefold()


def _same_entity(name: str, entity: dict) -> bool:
    """Whether a name given to --entity or --untie is this entity: its link (or page id), else its title, case and spaces aside."""
    ident = checks.normalize_id(name)
    if ident:
        return ident == checks.normalize_id(str(entity.get("url") or ""))
    return bool(_fold(name)) and _fold(name) == _fold(entity.get("title"))


def _side_connection(side: str, run: dict, bindings: Dict[str, dict]) -> Optional[str]:
    """This machine's connection to the workspace of an entity's side: the run's own, else the only binding of that pack."""
    if side == run.get("pack"):
        return run.get("connection")
    same = sorted(n for n, b in bindings.items() if str((b or {}).get("pack") or "") == side)
    return same[0] if len(same) == 1 else None


def _table_title(env: Optional[dict], connection: Optional[str], url: str) -> Optional[str]:
    """An entity page's name in the alias table of its connection (lib/reflex.py), by page id; None when the table lacks it."""
    if not connection:
        return None
    pages = _reflex().table_pages(session.state_root(env), connection) or {}
    return (pages.get(checks.normalize_id(url) or "") or {}).get("name")


def _expand_setup(run: dict, store: Store, env: Optional[dict]) -> str:
    """The first note of /abrain:setup, which writes nothing: what is known of the repository, and the registry query. Then the
    questions (what the agent works on, what it writes alone), the fetch of each entity named, and a summary; on the person's yes
    to it, and not before, the registry row, then the lines and the settings (``_setup_progress``)."""
    opts = run["opts"]
    project_dir = run.get("project_dir")
    root, git_dir = (session._git_dir(Path(project_dir)) if project_dir and Path(project_dir).exists() else (None, None))
    if not root:
        run["errors"] = ["no repository"]
        return ("abrain setup: %s is in no Git repository: setup writes at a repository's root. Nothing was written." % (project_dir or "this folder"))
    origin = session.origin_url(git_dir)
    agent_id = session.agent_id_for(origin or "")
    bindings, errors = session.load_bindings(session.binding_folder(env))
    present = session.agent_of(str(root), bindings)
    connection = opts.get("connection") or present.get("connection")  # this machine's own connection, found, never committed
    if not connection:
        if len(bindings) == 1:
            connection = next(iter(bindings))
        else:
            run["errors"] = ["no connection"]
            return ("abrain setup: this machine has %s; name the workspace this repository belongs to with --connection %s. Nothing was written." % (
                "no binding (run /abrain:connect first)" if not bindings else "several bindings",
                " or --connection ".join(sorted(bindings)) or "<name>"))
    if connection not in bindings:
        run["errors"] = ["unbound connection"]
        return "abrain setup: %s has no binding on this machine%s: /abrain:connect binds it first. Nothing was written." % (
            connection, " (its file cannot be read: %s)" % errors[connection] if connection in errors else "")
    binding = bindings[connection]
    packs = _packs()
    resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), packs)
    target = workspace.instruction_file(Path(root))
    old = _read(target)
    state, what = workspace.block_state(old or "")
    if state == "damaged":
        run["errors"] = ["damaged markers"]
        return "abrain setup: %s: %s (%s). Nothing was written; /abrain:doctor reports it too." % (target.name, workspace.DAMAGED, what)
    marketplace = workspace.marketplace(binding)
    pack = "company" if binding.get("pack") == "company" else "personal"
    run.update(root=str(root), connection=connection, agent_id=agent_id, pack=pack, side=pack,
               agent_name=(session.normalize_origin(origin) or root.name).rsplit("/", 1)[-1], repository=workspace.repository_url(origin or ""),
               plugin_key="%s@%s" % (workspace.plugin_name(), marketplace) if marketplace else None, marketplace=marketplace,
               no_block=not session._AGENT_LINE.search(old or ""))  # no lines naming an agent: none, or the template's empty slot
    recorded = workspace.entities_in_lines(old) if state != "none" else []
    for entity in recorded:  # titles refreshed from the alias table (an entity may have been renamed)
        entity["title"] = _table_title(env, _side_connection(entity["side"], run, bindings), entity["url"]) or entity["title"]
    untie = [str(n).strip() for n in opts.get("untie") or [] if str(n).strip()]
    unknown = [n for n in untie if not any(_same_entity(n, e) for e in recorded)]
    if unknown:
        run["errors"] = ["untie"]
        return ("abrain setup: %s: the lines name no such entity (they name: %s). Nothing was written." % (
            "; ".join("--untie %s" % n for n in unknown), "; ".join(e.get("title") or e["url"] for e in recorded) or "none"))
    untied = [e for e in recorded if any(_same_entity(n, e) for n in untie)]
    kept = [e for e in recorded if e not in untied]
    named = [str(n).strip() for n in opts.get("entity") or [] if str(n).strip()]
    held = [n for n in named if any(_same_entity(n, e) for e in kept)]
    added = [n for n in named if n not in held]
    run.update(entities_kept=kept, entities_named=added, untied=[e.get("title") or e["url"] for e in untied])
    if agent_id and not _registry_ds(binding):
        run["errors"] = ["no registry"]
        return ("abrain setup: the binding of %s names no Agents registry, where an agent is recorded: /abrain:connect first, then /abrain:setup "
                "again. Nothing was written." % connection)
    lines = ["abrain setup: repository %s, origin %s, %s; workspace %s (the %s pack)." % (
        root, session.normalize_origin(origin) or "none",
        "agent id %s" % agent_id if agent_id else "no agent id: no origin address, so no agent and no registry row; what is written from it "
        "stays its person's, and the entity pointers serve it all the same", connection, binding.get("pack"))]
    if present.get("mismatch"):
        lines.append("The present abrain lines name %s, another repository's id: they are replaced." % present["mismatch"])
    known = (binding.get("agents") or {}).get(agent_id or "")
    if known and not known.get("enabled"):
        lines.append("This machine's binding records agent %s as not Enabled in the Agents registry: setup does not tick it again; the "
                     "registry query confirms it." % agent_id)
    lines.append("Entities: kept: %s; added: %s; untied: %s." % (
        "; ".join(e.get("title") or e["url"] for e in kept) or "none", "; ".join(added) or "none", "; ".join(run["untied"]) or "none"))
    if added:
        # The entities this agent is tied to, any entity type, each found in its database by name or address; an
        # entity of the other workspace is fetched through that workspace's connection.
        lines.append("Each entity named waits for its fetch (%s): a row of one of the entity databases of %s (%s), or of the other "
                     "workspace's through its own connection." % ("; ".join(added), connection, ", ".join(_entity_databases(binding, resolved))))
    lines.append(_setup_progress(run, store, env, bindings))
    if not run["apply"]:
        lines.append("Dry run: nothing is written to Notion or to the repository.")
    return "\n".join(l for l in lines if l)


def _registry_ds(binding: dict) -> Optional[str]:
    return ((binding.get("databases") or {}).get("Agents registry") or {}).get("data_source_id")


def _entity_databases(binding: dict, resolved: dict) -> Dict[str, str]:
    """The workspace's entity databases, by pack name, with the data source id the binding records."""
    found = {}
    for name in workspace.build_order(resolved):
        if resolved["databases"][name]["kind"] != "entity":
            continue
        ds = checks.normalize_id(str(((binding.get("databases") or {}).get(name) or {}).get("data_source_id") or ""))
        if ds:
            found[name] = ds
    return found


def _final_entities(run: dict, store: Store) -> Tuple[List[dict], List[str]]:
    """(the entities the lines will hold, what still waits for a fetch): those kept, those of the registry row (a run that found no
    block; one whose title the alias table lacks waits for its fetch, by page id), then those added (each waits by the name given)."""
    found = store.get("entities") or {}
    titles = store.get("titles") or {}
    entities, waiting, seen = [], [], set()
    for entity, from_row in [(e, False) for e in run.get("entities_kept") or []] + [(e, True) for e in run.get("entities_row") or []]:
        ident = checks.normalize_id(entity["url"])
        if ident in seen:
            continue
        seen.add(ident)
        entity = dict(entity, title=titles.get(ident) or entity.get("title"))
        if from_row and not entity["title"]:
            waiting.append(ident)
        entities.append(entity)
    for name in run.get("entities_named") or []:
        if name not in found:
            waiting.append(name)
            continue
        ident = checks.normalize_id(found[name]["url"])
        if ident not in seen:
            seen.add(ident)
            entities.append(found[name])
    return entities, waiting


# What setup asks, before the summary. The texts are the hook's own, so that the answers are told by them.
WORKS = "What does this repository's agent work on? Pick the pages of its clients and projects, or type their names."
WORKS_ELSE = "What else does this repository's agent work on? Now: %s. Pick pages, or type their names."
NONE_YET, NOTHING_ELSE = "Nothing for now", "Nothing else"
WRITES = "What may this agent write alone, without asking you each time?"
FIELD = "Which field may this agent write alone?"
CHOICES = (  # (label, choice, what it says under the label)
    ("The memory of its projects (Recommended)", "projects", "What is recorded about the pages it works on. The rest is put to you first."),
    ("Nothing", "nothing", "Each write is put to you first. Work goes on meanwhile."),
    ("A whole field", "field", "Every page of a field, such as sales. You pick it next."),
    ("As it is today", "keep", "Nothing changes in what it writes alone."),
)


def _dialog(asked: List[dict]) -> str:
    return ("Ask the person with AskUserQuestion, in one call, each question and option label word for word (say first in their language what they "
            "mean, when it is not English): %s\nWith no AskUserQuestion here, ask them in the chat: the person types /abrain:setup again with --entity <page> for "
            "each page and --writes nothing, projects, keep or \"field <name>\"." % json.dumps(asked, ensure_ascii=False))


def _setup_questions(run: dict, store: Store, resolved: dict, row: Optional[dict]) -> List[dict]:
    """The questions still to ask, as AskUserQuestion takes them. A flag that answers one skips it; a dry run asks none."""
    opts, said = run["opts"], store.get("answers") or {}
    disabled = _row_disabled(store)
    if not run["apply"]:
        return []
    asked = []
    if "works" not in said and not any(opts.get(k) for k in ("entity", "untie", "writes", "confirm")):
        now = [e.get("title") or e["url"] for e in (run.get("entities_kept") or []) + (run.get("entities_row") or [])]
        asked.append({"question": WORKS_ELSE % ", ".join(now) if now else WORKS, "header": "Works on", "multiSelect": True, "options": [
            {"label": "<up to three exact page titles, found with notion-search from what this repository is about>", "description": "<Project, client, …>"},
            {"label": NOTHING_ELSE if now else NONE_YET, "description": "You can add pages later: /abrain:setup --entity <name>."}]})
    if run.get("agent_id") and not disabled and rights.built(run["binding"], resolved) and "writes" not in said and not opts.get("writes"):
        asked.append({"question": WRITES, "header": "Writes alone", "multiSelect": False, "options": [
            {"label": label, "description": says} for label, choice, says in CHOICES if row or choice != "keep"]})
    if asked:
        store.put("asked", {"works": next((q["question"] for q in asked if q["header"] == "Works on"), None),
                            "writes": WRITES if asked[-1]["header"] == "Writes alone" else None})
        return asked
    if _choice(run, store, row) == "field" and len(resolved["fields"]) > 1 and not said.get("field") and not _field_named(opts.get("writes"), resolved):
        store.put("asked", {"field": FIELD})
        return [{"question": FIELD, "header": "Field", "multiSelect": False,
                 "options": [{"label": n, "description": f["says"]} for n, f in list(resolved["fields"].items())[:4]]}]
    return []


def _row_disabled(store: Store) -> bool:
    return checks._checkbox(((store.get("registry") or {}).get("raw") or {}).get("Enabled")) is False


def _field_named(given: Any, resolved: dict) -> Optional[str]:
    """The field ``--writes`` names: « Sales », or « field Projects » for the one that has the name of another choice."""
    name = re.sub(r"^field[:\s]\s*", "", _fold(given or ""))
    return next((n for n in resolved["fields"] if _fold(n) == name and _fold(given) not in ("nothing", "projects", "keep")), None)


def _choice(run: dict, store: Store, row: Optional[dict]) -> str:
    """nothing, projects, field or keep: the flag, else the answer; without either, a registered agent keeps what it has."""
    given = str(run["opts"].get("writes") or (store.get("answers") or {}).get("writes") or "").strip()
    if not run.get("agent_id") or _row_disabled(store) or not rights.built(run["binding"], run["resolved"]):
        return "keep"
    if _fold(given) in ("nothing", "projects", "keep", "field"):
        return _fold(given)
    return "field" if given else ("keep" if row else "projects")


def _setup_rights(run: dict, store: Store, resolved: dict, row: Optional[dict], entities: List[dict]) -> Tuple[Optional[dict], bool]:
    """(the rights the row will hold, None when nobody chose any; whether this run changes them). The pages are those of this
    workspace the agent works on; the row's relations are written beside them and give nothing."""
    present, choice = (row or {}).get("rights"), _choice(run, store, row)
    if choice == "keep":
        return present, False
    pages = {checks.normalize_id(e["url"]): e.get("title") or "" for e in entities if (e.get("side") or run["pack"]) == run["pack"]}
    if choice == "projects" and not pages or choice == "nothing":
        held: Dict[str, Any] = {"alone": "nothing", "pages": {}, "fields": []}
    else:
        said = (store.get("answers") or {}).get("field")
        fields = [n for n in resolved["fields"] if said and _fold(n) == _fold(said) or n == _field_named(run["opts"].get("writes"), resolved)][:1]
        fields = fields or list(resolved["fields"])[:1]
        held = {"alone": choice, "pages": pages, "fields": fields if choice == "field" else []}
    if present and rights.properties(dict(held, chosen="")) == rights.properties(dict(present, chosen="")):
        return present, False
    return dict(held, chosen=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())), True


def _setup_summary(run: dict, store: Store, resolved: dict, row: Optional[dict], entities: List[dict], held: Optional[dict], changed: bool) -> str:
    """What the person says yes to, in plain words: what the agent works on, what it writes alone, what is asked, what it reads."""
    named = ["%s (%s)" % (e.get("title") or e["url"], e["database"]) for e in entities]
    others = [e.get("title") or e["url"] for e in entities if (e.get("side") or run["pack"]) != run["pack"]]
    files = "%s, its lines; .claude/settings.json, Claude Code's automatic memory off%s" % (
        workspace.shown(Path(run["root"]), workspace.instruction_file(Path(run["root"]))), " and abrain on, from the marketplace « %s » the settings page names" % run["marketplace"] if run.get("plugin_key") else "")
    if not run.get("agent_id"):
        return ("This repository has no origin address, so it is no agent: what is written from it stays yours. Its lines will point to: %s. "
                "On your yes, two files of the repository change: %s." % (", ".join(named) or "no page", files))
    says = ["%s « %s » in the workspace %s." % ("This changes the agent" if row else "This repository becomes the agent", run.get("agent_name") or run["agent_id"], run["connection"]),
            "It works on: %s." % ", ".join(named) if named else "It works on no page yet."]
    if others:
        says.append("%s: of the other workspace, a link only, with no right to write there." % ", ".join(others))
    own = "their pages, timeline, decisions, facts, tasks and wiki pages"
    if _row_disabled(store):
        says.append("It stays disabled: it writes nothing until a person ticks Enabled on its row in Notion.")
    elif held is None:
        says.append("What it writes alone stays as it is today: every database its row allows (May write), whatever the project.")
    elif held["alone"] == "nothing":
        says.append("It writes nothing alone%s: each write is put to you first." % (", since it works on no page yet" if _choice(run, store, row) == "projects" else ""))
    else:
        fields = [resolved["fields"][f]["says"] for f in held["fields"] if f in resolved["fields"]]
        pages = [title or "a page" for title in held["pages"].values()]
        what = (["%s, with what is recorded about them" % " and ".join(fields)] if fields else []) + (["the memory of %s (%s)" % (", ".join(pages), own)] if pages else [])
        says.append("It writes alone: %s, and new people it meets." % "; ".join(what))
        says.append("Everything else is put to you first: another project, a contact that already exists, a new project, a decision for the whole company.")
        limit = [n for n in workspace.build_order(resolved) if resolved["databases"][n]["kind"] in ("record", "entity") and n not in (row or {}).get("may_write", [n])]
        if limit:
            says.append("Its row still refuses it %s (May write)." % ", ".join(limit))
    level = run["opts"].get("highest-level") or ("internal" if not row else None)
    if level and resolved["levels"].get("access_property"):
        says.append("What it writes is marked for %s at most." % {"private": "you alone", "shared": "the people of a project"}.get(level, "everyone in the company"))
    says.append("It can still read everything your Notion account can read.")
    says.append("Only a person changes this, by typing /abrain:setup here.")
    says.append("On your yes: %stwo files of this repository, %s." % ("" if _row_disabled(store) else "its row in the Agents registry; ", files))
    return " ".join(says)


def _setup_progress(run: dict, store: Store, env: Optional[dict], bindings: Dict[str, dict]) -> str:
    """The next step of the run, which writes nothing before the person's yes: the registry query, the questions, the entities'
    fetches, the summary. Then ``_setup_apply``."""
    binding = bindings.get(run["connection"]) or {}
    resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())
    run = dict(run, binding=binding, resolved=resolved)  # for the helpers, never stored
    registry = store.get("registry")
    if run.get("agent_id") and registry is None:
        return ("Next: notion-query-data-sources in rows mode on the Agents registry data source collection://%s, filtered on Agent id equal to %s: "
                "whether this agent has a row, and what it holds." % (_registry_ds(binding), run["agent_id"]))
    row = (registry or {}).get("row")
    if run.get("agent_id") and not rights.built(binding, resolved) and (not row or run["opts"].get("writes") not in (None, "keep")):
        stored = store.get("run") or {}
        store.put("run", dict(stored, errors=["not built"]))
        return ("abrain setup: this workspace was built with the pack %s, whose Agents registry has no place for what an agent writes alone: its admin "
                "types /abrain:build-workspace, everyone /abrain:connect, then /abrain:setup again. Nothing was written." % binding.get("pack_version"))
    given = run["opts"].get("writes") if run.get("agent_id") else None
    if given and _fold(given) not in ["nothing", "projects"] + (["keep"] if row else []) and not _field_named(given, resolved):
        store.put("run", dict(store.get("run") or {}, errors=["writes"]))
        return "abrain setup: --writes is nothing, projects, %sor a field: %s. Nothing was written." % ("keep, " if row else "", ", ".join(resolved["fields"]))
    asked = _setup_questions(run, store, resolved, row)
    if asked:
        return _dialog(asked)
    entities, waiting = _final_entities(run, store)
    if waiting:
        names = [w for w in waiting if w in (run.get("entities_named") or [])]
        ids = [w for w in waiting if w not in names]
        return "abrain setup: %s." % "; ".join(
            (["still to read, each found by notion-search in the entity databases then fetched with notion-fetch: %s" % "; ".join(names)] if names else [])
            + (["the registry row's entities absent from the alias table wait for their titles: notion-fetch %s" % ", ".join(ids)] if ids else []))
    held, changed = _setup_rights(run, store, resolved, row, entities)
    summary = _setup_summary(run, store, resolved, row, entities, held, changed)
    if not run["apply"]:
        return "\n".join(["The person would be asked to confirm: %s" % summary, _setup_settings(run), _setup_lines(run, entities, env, (held or {}).get("chosen"))])
    code = hashlib.sha256(json.dumps([run["root"], run["connection"], summary], ensure_ascii=False).encode("utf-8")).hexdigest()[:10]
    store.put("plan", {"rights": held, "changed": changed, "code": code})
    if run["opts"].get("confirm") == code:
        return _setup_apply(run, store, env, bindings)
    question = confirm.ask(str(run["session_id"]), code, summary, env)
    store.put("asked", {"confirm": question})
    return ("%sNothing is written yet. Ask the person with AskUserQuestion: this question word for word (say first in their language what it means, when "
            "it is not English), header \"Set up\", with the options \"%s\" and \"%s\":\n%s\nWith no AskUserQuestion here (Codex, a run with no one there), "
            "show them this text: the person types the same /abrain:setup line again with --confirm %s." % (
                "The code given with --confirm is another summary's. " if run["opts"].get("confirm") else "", confirm.YES, confirm.NO, question, code))


def on_answer(session_id: str, response: Any, env: Optional[dict] = None) -> str:
    """The person's answers to setup's questions, read from AskUserQuestion's own result; "" when they are to something else."""
    store = Store(run_dir(session_id, env))
    run, asked = store.get("run"), store.get("asked")
    answers = response.get("answers") if isinstance(response, dict) else None
    if not run or run.get("command") != "setup" or run.get("errors") or not asked or not isinstance(answers, dict) or response.get("afkTimeoutMs"):
        return ""
    notes = response.get("annotations") if isinstance(response.get("annotations"), dict) else {}
    found = {confirm._same(q): str(a or "").strip() for q, a in answers.items() if not (notes.get(q) or {}).get("unanswered")}
    found = {key: found[confirm._same(text)] for key, text in asked.items() if text and found.get(confirm._same(text))}
    if not found:
        return ""
    bindings, _errors = session.load_bindings(session.binding_folder(env))
    if "confirm" in found:
        plan = store.get("plan") or {}
        if confirm.given(session_id, plan.get("code") or "", env):
            return _setup_apply(run, store, env, bindings)
        return ("abrain setup: not confirmed: nothing was written, in Notion or in the repository. What the person wants changed is a new "
                "/abrain:setup line, which they type.")
    said = dict(store.get("answers") or {})
    if "works" in found:
        said["works"] = found["works"]
        names = [n.strip() for n in found["works"].split(",") if n.strip() and _fold(n) not in (_fold(NONE_YET), _fold(NOTHING_ELSE))]
        kept = run.get("entities_kept") or []
        run["entities_named"] = (run.get("entities_named") or []) + [n for n in names if not any(_same_entity(n, e) for e in kept)]
        store.put("run", run)
    if "writes" in found:
        choice = next((c for label, c, _says in CHOICES if _fold(label) == _fold(found["writes"]) and (c != "keep" or (store.get("registry") or {}).get("row"))), None)
        if choice is None:
            return ("abrain setup: « %s » is none of the answers to « %s », so nothing is chosen. Ask that question again." % (found["writes"], WRITES))
        said["writes"] = choice
    if "field" in found:
        said["field"] = found["field"]
        binding = bindings.get(run["connection"]) or {}
        fields = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())["fields"]
        if _fold(said["field"]) not in [_fold(n) for n in fields]:
            return "abrain setup: « %s » is no field of this workspace (%s). Ask « %s » again." % (said["field"], ", ".join(fields), FIELD)
    store.put("answers", said)
    return _setup_progress(run, store, env, bindings)


def _setup_apply(run: dict, store: Store, env: Optional[dict], bindings: Dict[str, dict]) -> str:
    """After the yes: the registry row first, by the one call the guard then lets through; the lines and the settings once it is
    written, so that no repository is stamped with rights its row does not hold. A disabled agent, or a repository that is none,
    has no row to write: its files are written now."""
    entities, _waiting = _final_entities(run, store)
    plan = store.get("plan") or {}
    store.put("asked", None)
    if run.get("agent_id") and not _row_disabled(store):
        return "\n".join(["abrain setup: confirmed."] + _registry_note(run, store, bindings, entities, plan, env))
    notes = [_setup_files(run, store, env)]
    if run.get("agent_id"):
        row = (store.get("registry") or {}).get("row")
        _bind_agent(run, run["connection"], row, env)
        notes.append("agent %s is not Enabled in the Agents registry of %s (row %s): setup does not tick it again, and the guard refuses its writes. A "
                     "person ticks Enabled on the row in Notion to bring it back (the registry's Disabled view lists it). This machine's binding "
                     "knows it disabled." % (run["agent_id"], run["connection"], row.get("page_id")))
    return "\n".join(notes)


def _setup_files(run: dict, store: Store, env: Optional[dict]) -> str:
    """The settings and the lines, written once."""
    if store.get("written"):
        return ""
    entities, _waiting = _final_entities(run, store)
    store.put("written", True)
    chosen = ((store.get("plan") or {}).get("rights") or {}).get("chosen")
    return "\n".join([_setup_lines(run, entities, env, chosen), _setup_settings(run)])


def _registry_note(run: dict, store: Store, bindings: Dict[str, dict], entities: List[dict], plan: dict, env: Optional[dict] = None) -> List[str]:
    """The Agents registry row of this agent, once confirmed: the create's properties when the query found no row, the update's
    when it found one (what setup owns, Person and Workspaces merged; never Enabled, May write nor Access; Highest level when the
    flag names it), with its rights when this run chose them. The guard lets this very call through, and no other."""
    connection = run["connection"]
    binding = bindings[connection]
    resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())
    registry = store.get("registry") or {}
    row = registry.get("row")
    relations = not run.get("no_block") or bool(run.get("entities_named")) or not row
    props = workspace.registry_row(name=run.get("agent_name") or "", agent_id=run["agent_id"], kind="Repository agent",
                                   person_id=str(binding.get("bound_user_id")), connection=connection, resolved=resolved,
                                   highest_level=run["opts"].get("highest-level"), repository=run.get("repository"),
                                   company_group_id=binding.get("company_group_id"), entities=entities, existing=row, relations=relations)
    if plan.get("changed"):
        props.update(rights.properties(plan["rights"]))
    context: Dict[str, Any] = {"agent_id": run["agent_id"], "confirmed": True}
    lines = []
    if row:
        page = row.get("page_id")
        rights.allow_row(str(run["session_id"]), connection, "notion-update-page", page, props, env)
        lines.append("Next: notion-update-page on %s, command update_properties, \"allow_async\": false, properties: %s." % (
            workspace.dashed(page) or page, json.dumps(props, ensure_ascii=False)))
        context["pages"] = {page: {"database": "Agents registry", "properties": registry.get("raw") or {}, "complete": False}}
        verdict = checks.check_page_write(connection, "Agents registry", props, "", bindings, _packs(), op="update", page_id=page, context=context)
    else:
        rights.allow_row(str(run["session_id"]), connection, "notion-create-pages", None, props, env)
        lines.append("Next: the Agents registry row of this agent, as notion-create-pages properties (with \"allow_async\": false and the icon \"%s\") "
                     "under the data source collection://%s: %s." % (checks.row_icon(resolved, "Agents registry"), _registry_ds(binding),
                                                                     json.dumps(props, ensure_ascii=False)))
        verdict = checks.check_page_write(connection, "Agents registry", props, "", bindings, _packs(), context=context)
    if verdict.outcome != checks.ALLOW:
        lines.append("The guard would answer this row: %s" % verdict.reason)
    lines.append("Once it is written, the hook writes the lines and the settings, and adds this agent to the binding of %s." % connection)
    return lines


def _bind_agent(run: dict, connection: str, entry: dict, env: Optional[dict]) -> Optional[Path]:
    """Add the agent's registry row to this machine's binding of the connection, as the guard reads it."""
    folder = session.binding_folder(env)
    fresh, _errors = session.load_bindings(folder)
    if connection not in fresh or entry is None or not run.get("apply"):
        return None
    updated = dict(fresh[connection])
    updated["agents"] = dict(updated.get("agents") or {}, **{run["agent_id"]: entry})
    return workspace.write_binding(folder, updated)


def _entity_named(named: List[str], found: Dict[str, dict], page_id: str, title: str) -> Optional[str]:
    """Which entity still waiting this fetched row is: the one named by its address, else by its exact name (case and
    spaces aside), else the one whose name the title holds when only one does."""
    waiting = [n for n in named if n not in found]
    for name in waiting:
        if checks.normalize_id(name) == page_id:
            return name
    by_name = [n for n in waiting if not checks.normalize_id(n)]
    exact = [n for n in by_name if _fold(n) == _fold(title)]
    if exact:
        return exact[0]
    held = [n for n in by_name if _fold(n) and _fold(n) in _fold(title)]
    return held[0] if len(held) == 1 else None


def _setup_settings(run: dict) -> str:
    """The repository's committed settings: automatic memory off in every repository, and
    abrain enabled when its marketplace's name is known; one write, every other key kept, never through a link out of the repository."""
    root = Path(run["root"])
    settings_path = root / ".claude" / "settings.json"
    plugin_key = run.get("plugin_key")
    written = {"autoMemoryEnabled": "autoMemoryEnabled false (Claude Code's automatic memory off in this repository)",
               "enabledPlugins": "enabledPlugins %s true (the plugin on for everyone in this repository; each person still installs it)" % plugin_key}
    parts = []
    outside = workspace.outside(root, settings_path)
    settings_new, settings_changed, settings_error = None, [], None
    try:
        settings_new, settings_changed = workspace.repository_settings(_read(settings_path), plugin_key)
    except ValueError as error:
        settings_error = str(error)
    if outside:
        parts.append(".claude/settings.json: %s" % outside)
    elif settings_error:
        parts.append(".claude/settings.json cannot be read as JSON (%s): it is left as it is, so automatic memory stays on%s until it is fixed and "
                     "/abrain:setup runs again." % (settings_error, " and abrain is not enabled there" if plugin_key else ""))
    elif not settings_changed:
        parts.append(".claude/settings.json already holds autoMemoryEnabled false%s." % (" and enabledPlugins %s true" % plugin_key if plugin_key else ""))
    elif not run["apply"]:
        parts.append("Dry run: .claude/settings.json would get %s." % "; ".join(written[k] for k in settings_changed))
    else:
        workspace.write_text(settings_path, settings_new)
        parts.append(".claude/settings.json: %s written." % "; ".join(written[k] for k in settings_changed))
    if not plugin_key:
        parts.append("enabledPlugins is not written: the binding and the settings page (its key marketplace) give no name of the marketplace abrain is "
                     "installed from, or one that is not made of letters, digits, « . », « _ » and « - », so .claude/settings.json does not turn the plugin on for this repository.")
    return " ".join(parts)


def _setup_lines(run: dict, entities: List[dict], env: Optional[dict], chosen: Optional[str] = None) -> str:
    """Write the abrain lines in the file Claude Code reads, in format 2, and say what to commit, what each collaborator
    does, and what the lines cost each session."""
    root = Path(run["root"])
    target = workspace.instruction_file(root)
    parts = []
    outside = workspace.outside(root, target)
    if outside:
        return "abrain setup: %s." % outside
    old = _read(target) or ""
    bullets = workspace.abrain_block(run["pack"], run.get("agent_id"), entities)
    new, how = workspace.place_block(old, bullets, chosen)
    shown = workspace.shown(root, target)
    if how.startswith(workspace.DAMAGED):
        return "abrain setup: %s: %s." % (shown, how)
    if not run["apply"]:
        parts.append("Dry run: %s would be %s (%s)." % (shown, "unchanged" if new == old else "rewritten", how))
        parts.append("Its lines would read:\n%s\n" % "\n".join(bullets))
    elif new != old:
        workspace.write_text(target, new)
        parts.append("%s: %s." % (shown, how))
    else:
        parts.append("%s already holds these lines." % shown)
    unread = workspace.unread_reason(root, target)
    if unread:
        parts.append(unread + ".")
    tokens = (len("\n".join(bullets)) + 3) // 4
    parts.append("These lines load in every session in this repository: about %d tokens (four characters a token, an estimate)%s." % (
        tokens, "; GBrain caps its pushed context pack at 4 entities, and %d are tied here" % len(entities) if len(entities) > 4 else ""))
    if run["apply"]:
        install = ("claude plugin marketplace add %s, then claude plugin install %s --scope project" % (
            workspace.marketplace_source(run["marketplace"]), run["plugin_key"])) if run.get("plugin_key") else "abrain from its marketplace"
        parts.append("To commit: %s and .claude/settings.json. Each collaborator installs abrain and runs /abrain:connect, never setup: %s, "
                     "then /abrain:connect on their machine. Everything takes effect from the next session." % (shown, install))
    return "abrain setup: " + " ".join(parts)


def _tool_setup(run, store, env, connection, tool, tool_input, response, bindings) -> str:
    if run.get("connection") not in bindings or connection not in bindings:
        return ""
    binding = bindings[run["connection"]]
    registry_ds = checks.normalize_id(str(_registry_ds(binding) or ""))
    if tool == "notion-fetch":
        if not run.get("entities_named") and not run.get("entities_row") or (store.get("asked") or {}).get("confirm") or store.get("written"):
            return ""  # nothing waits for a fetch
        return _setup_fetch(run, store, env, connection, response, bindings)
    if connection != run["connection"] or not run.get("agent_id"):
        return ""
    packs = _packs()
    resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), packs)
    relations = workspace.registry_relations(resolved)
    if tool == "notion-query-data-sources":
        source, _db = session._query_source(tool_input)
        if not registry_ds or source != registry_ds or store.get("registry") is not None:
            return ""
        rows, _more = notionread.parse_rows(response)
        raw = next((props for _p, props in rows if str(checks._first(props.get("Agent id")) or "").strip() == run["agent_id"]), None)
        entry = workspace.agents_from_rows(rows, relations).get(run["agent_id"])
        store.put("registry", {"row": entry, "raw": raw})
        head = ("abrain setup: the Agents registry has a row for %s (page %s)." % (run["agent_id"], workspace.dashed(entry.get("page_id"))) if entry else
                "abrain setup: the Agents registry has no row for %s yet." % run["agent_id"])
        if entry and run.get("no_block"):
            # No block in the repository, a row in the registry: its entities are the ones recorded; their titles come from the alias
            # table, else from a fetch; and the update sends no relation back unless the run adds an entity.
            row_entities = []
            for prop, ids in (entry.get("entities") or {}).items():
                database = resolved["databases"]["Agents registry"]["properties"][prop]["to"]
                for ident in ids:
                    url = "https://app.notion.com/p/%s" % ident
                    row_entities.append({"database": database, "title": _table_title(env, run["connection"], url), "url": url, "wiki": None,
                                         "side": run["pack"]})
            run["entities_row"] = row_entities
            store.put("run", run)
            if row_entities:
                head += " Its entities are this agent's: %s." % "; ".join(e["title"] or e["url"] for e in row_entities)
        progress = _setup_progress(run, store, env, bindings)
        return "\n".join(p for p in (head, progress, "Dry run: nothing is written." if not run["apply"] else "") if p)
    if tool in ("notion-create-pages", "notion-update-page") and store.get("plan") and not store.get("written"):
        props = None
        page_id = None
        held = (store.get("registry") or {})
        if tool == "notion-create-pages":
            parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
            if checks.normalize_id(str(parent.get("data_source_id") or parent.get("database_id") or "")) != registry_ds:
                return ""
            for index, page in enumerate(tool_input.get("pages") or []):
                p = (page or {}).get("properties") or {}
                if str(p.get("Agent id") or "").strip() == run["agent_id"]:
                    props = p
                    ids = session.created_ids(tool_input, response)
                    page_id = ids[index] if index < len(ids) else None
        else:
            row = held.get("row") or {}
            if not row.get("page_id") or checks.normalize_id(str(tool_input.get("page_id") or "")) != checks.normalize_id(row["page_id"]):
                return ""
            # The binding's entry is the row as it was, overlaid with what the update sent; never the update alone, which carries no
            # Enabled nor May write and would read as a disabled agent.
            props = dict(held.get("raw") or {}, **(tool_input.get("properties") or {}))
            page_id = row["page_id"]
        if props is None:
            return ""
        rights.row_done(str(run["session_id"]), env)
        files = _setup_files(run, store, env) + "\n"
        if checks._checkbox(props.get("Enabled")) is None:
            return files + ("abrain setup: the row is written; its Enabled was not in the query's result, so this machine's binding is left as it "
                    "is rather than guessed: /abrain:connect reads the row into the binding.")
        if notionread.is_async_task(tool_input, response):
            return files + ("abrain setup: this %s ran in the background (\"allow_async\": true): its result names a task, not the row, "
                    "so the binding is left as it is. Do not make the call again, which would write the row twice: once "
                    "notion-get-async-task reports it succeeded, /abrain:connect reads the row into the binding." % tool)
        entry = workspace.agents_from_rows([(page_id or "", props)], relations).get(run["agent_id"])
        path = _bind_agent(run, connection, entry, env)
        if path is None:
            return files
        return files + "abrain setup: agent %s is in the binding of %s (%s): Enabled %s, May write %s." % (
            run["agent_id"], connection, path, entry["enabled"], ", ".join(entry["may_write"]) or "none")
    return ""


def _setup_fetch(run, store, env, connection, response, bindings) -> str:
    """A fetched entity row: one named with --entity (by address or name), or one of the registry row's whose title the alias table
    lacked; an entity of the other workspace comes through that workspace's own connection."""
    row = notionread.fetched_row(response)
    if not row:
        return ""
    binding = bindings[connection]
    side = "company" if binding.get("pack") == "company" else "personal"
    if connection != run["connection"] and (side == run["pack"] or _side_connection(side, run, bindings) != connection):
        return ("abrain setup: this row is of %s, not of %s, the workspace this repository belongs to, nor of the other workspace's one "
                "connection on this machine; the entity links wait for rows of those." % (connection, run["connection"]))
    resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())
    databases = _entity_databases(binding, resolved)
    database = next((n for n, ds in databases.items() if ds == row["data_source_id"]), None)
    if database is None:
        return "abrain setup: the page fetched is not a row of an entity database (%s); the entity links wait for a row of one." % ", ".join(databases)
    if row.get("deleted"):
        return ("abrain setup: this %s row is in the trash: restore it in Notion, or name another; the entity links wait for a row "
                "that is not in the trash." % database)
    title_prop = resolved["databases"][database].get("title")
    title = checks.plain_text(checks._first(checks._normalize_properties(row.get("properties") or {}, title_prop).get(title_prop))) or ""
    _entities, waiting = _final_entities(run, store)
    if row["page_id"] in waiting:  # one of the registry row's entities: its title
        titles = dict(store.get("titles") or {}, **{row["page_id"]: title})
        store.put("titles", titles)
        name = title
    else:
        found = dict(store.get("entities") or {})
        said = _fold((store.get("answers") or {}).get("works"))
        if "," in title and _fold(title) in said:  # a title that holds a comma, cut in pieces where the answer was split
            pieces = {_fold(p) for p in title.split(",")}
            run["entities_named"] = [n for n in run.get("entities_named") or [] if _fold(n) not in pieces] + [title]
            store.put("run", run)
        name = _entity_named(run.get("entities_named") or [], found, row["page_id"], title)
        if name is None:
            return ("abrain setup: the %s row « %s » is none of the entities still waiting (%s): fetch the row of each, by its address "
                    "when its title is not the name given." % (database, title, "; ".join(waiting)))
        found[name] = {"database": database, "title": title, "url": "https://app.notion.com/p/%s" % row["page_id"], "wiki": None, "side": side}
        store.put("entities", found)
    _entities, waiting = _final_entities(run, store)
    head = "abrain setup: %s is the %s row « %s »%s." % (name, database, title, ", of the %s workspace" % side if side != run["pack"] else "")
    return "\n".join(p for p in (head, _setup_progress(run, store, env, bindings)) if p)


# ---------------------------------------------------------------------------------------------
# /abrain:build-workspace, /abrain:module, /abrain:add-entity-type: one plan

def _expand_build_workspace(run: dict, store: Store, env: Optional[dict]) -> str:
    opts = run["opts"]
    packs = _packs()
    chosen = [m.strip() for m in opts["modules"].split(",") if m.strip()] if opts.get("modules") else None
    modules = _bound_modules(opts, env) if chosen is None else chosen
    resolved = workspace.resolved_pack(opts["pack"], modules, packs)
    modules = [m for m in modules if m not in resolved["retired_modules"]]  # a retired module is not built, nor written to the settings page
    parent, said = checks.normalize_id(str(opts.get("parent") or "")) or opts.get("parent"), ""
    if not parent:
        held = session.load_bindings(session.binding_folder(env))[0].get(opts["connection"]) or {}
        parent = checks.normalize_id(str(held.get("parent_page_id") or "")) if held.get("pack") == opts["pack"] else None
        said = " No --parent: the workspace this machine is bound to, under %s." % workspace.dashed(parent) if parent else ""
    places, problems = _places(opts.get("place"), resolved)
    wikis, bootstrap, wiki_problems = _wikis(opts.get("wiki"), resolved)
    problems += wiki_problems
    given, container_problems = _containers_given(opts.get("container"), resolved, checks.normalize_id(str(parent or "")))
    problems += container_problems
    if problems:
        run["errors"] = ["container" if container_problems else "place" if not wiki_problems else "wiki"]
        return "abrain build-workspace: %s. Usage: %s. Nothing was read or written." % ("; ".join(problems), USAGE["build-workspace"])
    run.update(plan={"pack": opts["pack"], "modules": modules, "chosen": chosen, "connection": opts["connection"],
                     "parent": parent,
                     "perimeter": opts.get("perimeter"), "group_name": opts.get("company-group"), "company": opts.get("company"),
                     "kind": "build", "places": places, "wikis": {n: i for n, i in wikis.items() if i != NO_WIKI},
                     "wikis_off": [n for n, i in wikis.items() if i == NO_WIKI], "bootstrap": bootstrap, "containers": given,
                     "finish": bool(opts.get("finish"))})
    lines = ["abrain build-workspace: the %s pack %s with the modules %s, through %s.%s" % (
        opts["pack"], resolved.get("version"), ", ".join(modules) or "none", opts["connection"],
        said + ("" if chosen is not None else " A workspace already built keeps the modules its settings page names."))]
    lines += _plan_summary(resolved, full_views=not run["apply"], places=places)
    if wikis or bootstrap:
        lines.append("Recorded on the settings page, each wiki's data source read from its fetch: %s." % "; ".join(
            ["the wiki %s, %s" % (n, workspace.dashed(i)) if i != NO_WIKI else "the wiki %s left aside: nothing is written in it, and no list asks for it again" % n for n, i in wikis.items()] + (["the Brain manual's bootstrap page, %s" % workspace.dashed(bootstrap)] if bootstrap else [])))
    if _containers_line(resolved, given):
        lines.append(_containers_line(resolved, given))
    if not run["apply"]:
        lines.append("Dry run: nothing is created in Notion and no file is written.")
        return _cap(lines)
    _plan_journal(run, env)
    nxt = _next_step(run, store, env)
    return _cap(lines, LIMIT - len(nxt) - 1) + "\n" + nxt  # the next call is never cut


def _bound_modules(opts: dict, env: Optional[dict]) -> List[str]:
    """The modules of a build typed without --modules, before its settings page is read: those of the structure this machine is bound to,
    when it is the one --parent names, else the pack's defaults, a new workspace's."""
    binding = session.load_bindings(session.binding_folder(env))[0].get(str(opts.get("connection"))) or {}
    parent = checks.normalize_id(str(opts.get("parent") or ""))
    same = binding.get("pack") == opts["pack"] and (not parent or parent == checks.normalize_id(str(binding.get("parent_page_id") or "")))
    return list(binding["modules"]) if same and isinstance(binding.get("modules"), list) else workspace.default_modules(opts["pack"], _packs())


def _modules_of(plan: dict, settings: dict) -> List[str]:
    """The modules a run leaves on in a workspace that has a settings page: the page's, with the one /abrain:module switches, or those
    --modules lists. A build never turns a module on or off by itself, and --modules never turns ``import`` off: its columns are there."""
    held = [m for m in settings.get("modules") or [] if m not in ((_packs().get(plan["pack"]) or {}).get("retired_modules") or {})]
    if plan.get("switch"):
        name, state = plan["switch"]
        return sorted(set(held) | {name}) if state == "on" else sorted(set(held) - {name})
    if plan.get("chosen") is not None:
        return list(plan["modules"]) + [m for m in held if m == session.IMPORT and m not in plan["modules"]]
    return held


def _keep_modules(run: dict, store: Store, modules: List[str]) -> str:
    """Set the run's modules, and say so when they change."""
    before = run["plan"]["modules"]
    if sorted(modules) == sorted(before):
        return ""
    run["plan"] = dict(run["plan"], modules=modules)
    store.put("run", run)
    return " Its modules are %s." % (", ".join(modules) or "none")


def _import_columns(resolved: dict, name: str, live: Optional[dict], version: Any) -> List[str]:
    """The « Imported … » columns a live database holds; before packs 3.0.6, which gave them that name, under their earlier one. A column
    whose name a person may have given (« Folder », and « Owner » since) says nothing."""
    have, built = set((live or {}).get("properties") or {}), checks._version(version)
    return [p for p, s in ((resolved["databases"].get(name) or {}).get("properties") or {}).items()
            if s.get("carried") and (p in have or (built and built < checks._version("3.0.6") and have & set(s.get("formerly") or [])))]


def _import_step(run: dict, store: Store, state: dict) -> bool:
    """Whether the live databases, all read, change the run's modules. The columns of an old import were part of every workspace until
    packs 3.2.0, and no page says so: one whose databases hold some keeps them, its module written down; one whose person deleted them all
    does not get them back. Asked of the databases, never of the person; a choice written since is a person's, and stands."""
    plan, settings = run["plan"], state["settings"]
    if session.IMPORT not in ((_packs().get(plan["pack"]) or {}).get("modules") or {}) or plan.get("switch", [None])[0] == session.IMPORT:
        return False
    if settings and session.with_import(dict(settings, modules=[])).get("modules") == []:
        return False  # written since the module exists
    live = {n: _live_schema(state, store, n) for n in state["ids"]}
    held = [n for n, schema in live.items() if schema and _import_columns(state["resolved"], n, schema, (settings or {}).get("pack_version"))]
    on = session.IMPORT in plan["modules"]
    if bool(held) == on or (not held and (not settings or session.IMPORT in (plan.get("chosen") or []))):
        return False
    _keep_modules(run, store, [m for m in plan["modules"] if m != session.IMPORT] + ([session.IMPORT] if held else []))
    return True


def _places(given: Any, resolved: dict) -> Tuple[Dict[str, str], List[str]]:
    """({database: page id}, problems) of the ``--place "<database>=<page>"`` values: each names a
    database the pack places outside the parent page (``workspace.placed_elsewhere``) and the page,
    made by the admin in the app where the pack places it, that the database is built under."""
    places, problems = {}, []
    for value in given or []:
        name, _sep, page = str(value).partition("=")  # the first sign: a page's URL may hold more
        name = next((n for n in resolved["databases"] if n.lower() == name.strip().lower()), name.strip())
        ident = checks.normalize_id(page.strip())
        if name not in resolved["databases"] or not resolved["databases"][name]["active"]:
            problems.append("--place names %r, which is no database of the %s pack built with these modules" % (name, resolved["name"]))
        elif not workspace.placed_elsewhere(resolved, name):
            problems.append("--place names %s, which the pack places under the parent page (--parent)" % name)
        elif not ident:
            problems.append("--place %s needs the page's URL or id after the equals sign" % name)
        else:
            places[name] = ident
    return places, problems


NO_WIKI = "none"  # --wiki "<wiki>=none": left aside (``workspace.ASIDE``)


def _wikis(given: Any, resolved: dict) -> Tuple[Dict[str, str], Optional[str], List[str]]:
    """({wiki: page id}, the bootstrap page's id or None, problems) of the ``--wiki "<wiki>=<page>"`` values: each
    names a wiki of the pack, made in the app (« Turn into wiki »), whose page the admin gives (``none``: this one is left aside: the
    settings page keeps it so, with what it knows of it, and it is not touched), or ``bootstrap``, the Brain manual's « Bootstrap index and schema » page. A wiki the pack ties to one of its pages (the company's main wiki, its wiki
    page) is recorded as that page already. The settings page then records them; never found by a title."""
    wikis: Dict[str, str] = {}
    bootstrap, problems = None, []
    known = {w["name"].lower(): w for w in resolved.get("wikis") or []}
    for value in given or []:
        name, _sep, page = str(value).partition("=")  # the first sign: a page's URL may hold more
        name, ident = name.strip(), checks.normalize_id(page.strip())
        wiki = known.get(name.lower())
        if name.lower() != workspace.BOOTSTRAP and wiki is None:
            problems.append("--wiki names %r, which is no wiki of the %s pack (its wikis: %s; or bootstrap, the Brain manual's bootstrap page)" % (
                name, resolved["name"], ", ".join(w["name"] for w in workspace.pack_wikis(resolved))))
        elif wiki is not None and wiki.get("fate") not in ("new", "kept"):
            problems.append("--wiki names %s, which is not created by the %s pack (%s)" % (wiki["name"], resolved["name"], wiki.get("why") or wiki.get("fate")))
        elif wiki is not None and wiki.get("page"):
            problems.append("--wiki names %s, which is the wiki page the build makes: its data source is recorded from its fetch" % wiki["name"])
        elif wiki is not None and page.strip().lower() == NO_WIKI:
            wikis[wiki["name"]] = NO_WIKI
        elif not ident:
            problems.append("--wiki %s needs the page's URL or id after the equals sign" % name)
        elif wiki is None:
            bootstrap = ident
        else:
            wikis[wiki["name"]] = ident
    return wikis, bootstrap, problems + _one_page_each("--wiki", "wiki", {n: i for n, i in wikis.items() if i != NO_WIKI})


def _one_page_each(flag: str, what: str, given: Dict[str, str]) -> List[str]:
    """The problem of an argument that names one page for several wikis, or several containers."""
    return ["%s names the page %s for %s, and each %s is a page of its own" % (flag, workspace.dashed(page), " and ".join(n for n, i in given.items() if i == page), what)
            for page in dict.fromkeys(given.values()) if list(given.values()).count(page) > 1]


def _containers_given(given: Any, resolved: dict, parent: Optional[str] = None) -> Tuple[Dict[str, str], List[str]]:
    """({container: page id}, problems) of the ``--container "<container>=<page>"`` values (packs 3.0.5): each names a
    container of the pack beside the parent page (« Hubs », « Agents »), a page the admin made in the app; the parent container is
    the page --parent names. The settings page then records them; never found by a title."""
    held: Dict[str, str] = {}
    problems: List[str] = []
    known = {c["name"].lower(): c for c in workspace.containers(resolved)}
    for value in given or []:
        name, _sep, page = str(value).partition("=")  # the first sign: a page's URL may hold more
        name, ident = name.strip(), checks.normalize_id(page.strip())
        container = known.get(name.lower())
        if container is None:
            problems.append("--container names %r, which is no container of the %s pack (its containers: %s)" % (
                name, resolved["name"], ", ".join(c["name"] for c in workspace.containers(resolved)) or "none"))
        elif container.get("role") == "parent":
            problems.append("--container names %s, which is the page --parent names" % container["name"])
        elif not ident:
            problems.append("--container %s needs the page's URL or id after the equals sign" % container["name"])
        elif ident == parent:
            problems.append("--container names for %s the page --parent names, and each container is a page of its own" % container["name"])
        else:
            held[container["name"]] = ident
    return held, problems + _one_page_each("--container", "container", held)


def _containers_line(resolved: dict, given: Dict[str, str]) -> str:
    """Where the bases go, in the plan's words (short: the company's dry run is near the note's limit). A container with no page
    given (--container) or recorded leaves its databases under the parent page."""
    found = workspace.containers(resolved)
    if not found:
        return ""
    return "Containers: %s." % ", ".join("%s %d%s" % (c["name"], len([n for n in workspace.build_order(resolved) if workspace.container_of(resolved, n) == c["name"]]),
                                                     " (%s)" % workspace.dashed(given[c["name"]]) if c["name"] in given else "") for c in found)


def _missing_containers(state: dict) -> List[str]:
    """The pack's containers this structure has no page for (built before 3.0.5, or with no --container)."""
    return [c["name"] for c in workspace.containers(state["resolved"]) if c["name"] not in state["containers"]]


def _unplaced(resolved: dict, names: List[str], places: Optional[Dict[str, str]]) -> List[str]:
    """Of ``names``, the databases the pack places outside the parent page that no --place names."""
    return [n for n in names if workspace.placed_elsewhere(resolved, n) and n not in (places or {})]


def _unplaced_act(resolved: dict, names: List[str]) -> str:
    return ("these databases, which the pack places outside the parent page, were not built: the build never makes them under --parent, "
            "and no Notion tool makes a teamspace: %s. Make each page in the app, a plain page and not a wiki itself, where the pack places the database, then type "
            "/abrain:build-workspace again with --place \"<database>=<that page's URL or id>\"; the relations that point to them wait until then" % (
                "; ".join("%s, %s" % (n, workspace.placed_elsewhere(resolved, n)) for n in names)))


def _plan_summary(resolved: dict, full_views: bool = True, places: Optional[Dict[str, str]] = None) -> List[str]:
    """The build's plan in words. The dry run lists every view's configure; the build's first note
    counts them, since each database's views note gives them (the company pack's full list would
    push that note past the room a hook's text has)."""
    lines = ["Databases, in the order they are built:"]
    for name in workspace.build_order(resolved):
        db = resolved["databases"][name]
        props = [s for s in db["properties"].values() if s.get("active") and not s.get("generated")]
        relations = [s for s in props if s["type"] == "relation"]
        lines.append("- %s (%s%s): %d properties, %d relations, %d views." % (
            name, db["kind"], "" if db["module"] == "core" else ", module " + db["module"], len(props), len(relations),
            len(workspace.views_of(db, resolved))))
    pages = [p["name"] for p in resolved["pages"].values() if p["module"] in {"core"} | set(resolved["modules_on"])]
    lines.append("Pages: %s; the catch-all row %s in %s." % (", ".join(pages), (resolved.get("catch_all") or {}).get("row"),
                                                          (resolved.get("catch_all") or {}).get("database")))
    order = workspace.build_order(resolved)
    calls = _relation_calls(resolved)
    split = ["%s: %d in %d calls" % (n, c, _calls_for(c)) for n, c in calls.items() if c > BATCH]
    lines.append("Relations: %d update call(s), %d statement(s) in all, at most %d in one call%s; one to a page's data source "
                 "(the wiki's) waits for it." % (sum(_calls_for(c) for c in calls.values()), sum(calls.values()), BATCH,
                                                  (" (%s)" % ", ".join(split)) if split else ""))
    computed = ["%s.%s" % (n, prop) for n in order for prop, _statement in workspace.computed_statements(resolved["databases"][n])]
    lines.append("Made by statement after every relation, one call each: %s." % (", ".join(computed) or "nothing"))
    count = sum(len(workspace.view_specs(resolved["databases"][n], resolved)) for n in order)
    if not full_views:
        lines.append("Views: %d, each made with the exact configure of the pack (packs/%s.yaml), given database by database in its own "
                     "note; the hook compares what Notion returns with what was sent." % (count, resolved["name"]))
    else:
        lines.append("Views, %d, each made with the exact configure of the pack (packs/%s.yaml); the hook compares what Notion returns "
                     "with what was sent:" % (count, resolved["name"]))
    for name in order if full_views else []:
        specs = workspace.view_specs(resolved["databases"][name], resolved)
        if specs:
            lines.append("- %s: %s." % (name, "; ".join("%s [%s%s]" % (v["name"], v["type"], (": " + v["dsl"]) if v["dsl"] else "") for v in specs)))
    lines.append("Icons: %s; the databases' icons are the admin's, in the app or by REST, listed in the closing note (the hosted tool keeps "
                 "none)." % _icon_summary(resolved, databases=False))
    elsewhere = [n for n in order if workspace.placed_elsewhere(resolved, n)]
    if elsewhere:
        lines.append("Outside the parent page: %s%s." % ("; ".join(
            "%s, %s: %s" % (n, workspace.placed_elsewhere(resolved, n), ("built under %s (--place)" % workspace.dashed((places or {})[n]))
                           if n in (places or {}) else "not built in this run") for n in elsewhere),
            " (the admin makes its page in the app, then --place \"<database>=<page>\" builds it)" if _unplaced(resolved, order, places) else ""))
    lines.append("Left to the admin in the app, after the build: %s." % "; ".join(_brief_acts(resolved, order)))
    problems = workspace.option_problems(resolved)
    if problems:
        lines.append("Pack values Notion's DDL refuses: %s." % "; ".join(problems))
    wiki_relation = any(s.get("to_page") and s.get("active") for n in order for s in resolved["databases"][n]["properties"].values())
    lines.append("Before the build: a parent page (the MCP makes no teamspace)%s. The most statements one call sends: %d (%d measured "
                 "on 03-12-2026; a database with more gets several calls)%s." % (
                     "; the company group, made in the app" if resolved["levels"].get("access_property") else "",
                     _largest_batch(resolved), BATCH, "; a relation to a wiki's data source was never sent" if wiki_relation else ""))
    return lines


def _icon_summary(resolved: dict, databases: bool = True) -> str:
    out = []
    for target in checks.icon_targets(resolved):
        if target["kind"] == "database" and not databases:
            continue
        label = {"database": target["name"], "parent": "parent page", "page": target["name"]}.get(target["kind"], "row %s" % target["name"])
        if target["kind"] == "row" and target["name"] != (resolved.get("catch_all") or {}).get("row"):
            continue  # a starting row other than the catch-all is the import's
        out.append("%s %s" % (label, _native_words(target["icon"]) if checks.native_icon(target["icon"]) else target["icon"]))
    return ", ".join(out)


def _relation_calls(resolved: dict) -> Dict[str, int]:
    """Database -> the relation statements its one update call sends, in a build from nothing (a
    target page's data source counted as known)."""
    ids = {n: {"data_source_id": "0" * 32} for n in resolved["databases"]}
    pages = {p: {"data_source_id": "0" * 32} for p in resolved["pages"]}
    out = {}
    for name in workspace.build_order(resolved):
        statements = workspace.relation_statements(resolved["databases"][name], ids, pages)[0]
        if statements:
            out[name] = len(statements)
    return out


def _calls_for(count: int) -> int:
    """The update calls that send ``count`` statements, at most BATCH in one call."""
    return -(-count // BATCH) if count > 0 else 0


def _largest_batch(resolved: dict) -> int:
    """The most relation statements one update call of a build from nothing sends: a database's own
    statements, cut into calls of at most BATCH."""
    ids = {n: {"data_source_id": "0" * 32} for n in resolved["databases"]}
    pages = {p: {"data_source_id": "0" * 32} for p in resolved["pages"]}
    return min(BATCH, max([len(workspace.relation_statements(resolved["databases"][n], ids, pages)[0]) for n in workspace.build_order(resolved)] or [0]))


def _split_statements(text: Any) -> List[str]:
    """The statements of an update call, split on the semicolons outside quotes, spaces folded."""
    out, part, quote = [], [], None
    for char in str(text or ""):
        if quote:
            quote = None if char == quote else quote
        elif char in ("'", '"'):
            quote = char
        elif char == ";":
            out.append("".join(part))
            part = []
            continue
        part.append(char)
    out.append("".join(part))
    return [" ".join(s.split()) for s in out if s.strip()]


def _statement_key(statement: str) -> str:
    """How the journal knows a statement was sent: an ADD COLUMN by its column's name (a session that
    retypes the statement's spacing or quotes sends the same column), any other by its text."""
    match = re.match(r'\s*ADD COLUMN\s+"((?:[^"]|"")+)"', statement or "", re.IGNORECASE)
    return "column:" + match.group(1).replace('""', '"') if match else " ".join(str(statement or "").split())


def _altered(book: Store, name: str) -> Tuple[bool, set]:
    """(whether every statement of ``name`` was sent, the statements sent so far) from the journal's
    ``altered-<name>``: True there (a journal of an earlier build) reads as complete."""
    held = book.get("altered-" + name)
    if held is True:
        return True, set()
    if isinstance(held, dict):
        return bool(held.get("done")), set(held.get("sent") or [])
    return False, set()


# The label of No access with « Can also create pages » on, on the Business and Enterprise plans alone: https://www.notion.com/help/sharing-and-permissions
CREATE_ONLY = "« Can only create »"
HIDE_ROWS = "https://github.com/alexbouchez/abrain/blob/main/docs/workspace.md#hide-the-private-rows"


def _with_access(resolved: dict, names: List[str]) -> List[str]:
    prop = resolved["levels"].get("access_property")
    return [n for n in names if prop and (resolved["databases"][n]["properties"].get(prop) or {}).get("active")]


def _rights_act(resolved: dict, names: List[str], first: bool) -> Optional[str]:
    """What hides a row, in the order it is set. A page-level rule only gives access, and « Notion respects the broadest level of access given to
    a user » (https://www.notion.com/help/sharing-and-permissions): a group that keeps the database's own access reads every row."""
    held = _with_access(resolved, names)
    if not held:
        return None
    return ("%swho reads a row, before anything private is written: Access alone hides nothing. On a Business or Enterprise plan: colleagues out of the "
            "teamspace that holds the databases, whose members open every one; they come in through the company group, added to %s with %s; then the rule on "
            "Access; then a way in, « abrain settings » and a page of linked views shared with the group; then a look with a second account. On a smaller plan, "
            "which has no such rule, the databases are shared whole with the group, or colleagues read nothing, and nothing private is kept there. Each step, as "
            "it was tried: %s" % ("the teamspace and its members, then " if first else "", "each of %s" % ", ".join(held) if len(held) > 1 else held[0], CREATE_ONLY,
                                  HIDE_ROWS))


def _wikis_to_make(state: dict) -> Optional[str]:
    """The wikis the pack counts on and no one recorded: made in the app, a tool making none."""
    resolved = state["resolved"]
    missing = [w for w in workspace.pack_wikis(resolved) if not w.get("page") and not (state["wikis"].get(w["name"]) or {}).get("data_source_id")
               and not (state["wikis"].get(w["name"]) or {}).get(workspace.ASIDE)]
    boot = not ((state["pages"].get(workspace.BOOTSTRAP) or {}).get("page_id") or state["plan"].get("bootstrap"))
    if not missing and not boot:
        return None
    said = []
    if missing:
        private = [w["name"] for w in missing if any(s.get("name") == w.get("teamspace") and s.get("kind") == "Private" for s in resolved.get("teamspaces") or [])]
        said.append("these wikis, which no tool makes: %s. Each is a page at the top of its teamspace, then ••• › Turn into wiki%s" % (
            ", ".join(w["name"] for w in missing), " (%s in a private teamspace)" % " and ".join(private) if private else ""))
    if boot:
        said.append("in the Brain manual, a page « Bootstrap index and schema » that lists every database")
    said.append("then /abrain:build-workspace again with %s, which records them%s; until then no session knows them" % (
        " ".join(['--wiki "%s=<its page>"' % w["name"] for w in missing] + (['--wiki "bootstrap=<its page>"'] if boot else [])),
        " and gives each wiki the properties every wiki has" if missing else ""))
    own = ["%s: %s" % (w["name"], ", ".join(p for p, s in w["properties"].items() if not s.get("since"))) for w in missing]
    if own:
        said.append("their other properties are added by hand (docs/workspace.md, « Wikis »): %s" % "; ".join(own))
    return ". ".join(s if i == 0 else s[0].upper() + s[1:] for i, s in enumerate(said))


def _containers_act(state: dict) -> Optional[str]:
    missing = _missing_containers(state)
    if not missing:
        return None
    return ("the containers %s: no page was given for them (--container), so their databases sit under the parent page; make each "
            "page in the app beside the parent page, move its databases into it (••• › Move to: the ids, rows, relations and views "
            "stay), then type /abrain:build-workspace again with --container \"<container>=<page>\" so that the settings page "
            "records it" % ", ".join("« %s »" % m for m in missing))


def _brief_acts(resolved: dict, names: List[str]) -> List[str]:
    """What the first note says of the hand steps, near its limit: the closing note says them whole."""
    acts = []
    if _with_access(resolved, names):
        acts.append("the teamspace and its members, then on each database its access, « No access » first, and its page-level rule (both on a Business or Enterprise plan alone)")
    if (resolved["pages"].get("wiki") or {}).get("module") in {"core"} | set(resolved["modules_on"]):
        acts.append("\"Turn into wiki\" on the wiki page, then /abrain:module wiki on")
    made = [w["name"] for w in workspace.pack_wikis(resolved) if not w.get("page")]
    if made:
        acts.append("the wikis %s, made in the app then recorded with --wiki" % ", ".join(made))
    hand = workspace.hand_summary(resolved, names)
    if hand:
        acts.append("these properties: %s" % "; ".join(hand))
    if review.closing_act(resolved, names):
        acts.append("the review periods (Verification)")
    views = workspace.view_hand_steps(resolved, names)
    if views:
        acts.append("in these views: %s" % "; ".join(views))
    if workspace.templated_databases(resolved):
        acts.append("the page templates' button and default")
    return ["(%d) %s" % (i + 1, a) for i, a in enumerate(acts)]


def _admin_acts(state: dict, facts: dict) -> List[str]:
    """The admin's acts in the app, numbered, in the order they are done: where each page sits, then who reads what, then the wikis and
    databases still to make, then what completes the databases, the locks last since Lock database refuses a page layout.
    ``facts``: what the run left (``_left``), and of which kind it was: ``first``, a workspace from nothing; ``same``, one where nothing
    was left to add, whose whole list is given again; ``more``, one this run completed: what it added, and what is seen to be missing."""
    resolved, plan, run = state["resolved"], state["plan"], facts.get("run")
    built, whole = list(facts.get("built") or []), run in ("first", "same")
    build, order = plan["kind"] == "build", workspace.build_order(resolved)
    names = [n for n in order if n not in (facts.get("unplaced") or [])] if run == "same" else built
    there, types = facts.get("there") or {}, facts.get("types") or {}
    wiki = state["pages"].get("wiki") or {}
    has_wiki = (resolved["pages"].get("wiki") or {}).get("module") in {"core"} | set(resolved["modules_on"])
    acts: List[Optional[str]] = []
    acts.append(_containers_act(state))
    if build and has_wiki and whole:
        acts.append("the main wiki's page moved beside the containers, at the top level (••• › Move to)")
    acts.append(_rights_act(resolved, [n for n in names if n != inbox.INBOX], first=whole))  # the Inbox has its own, next
    if inbox.INBOX in names and resolved["levels"].get("access_property"):
        acts.append("the Inbox's rights, before the first drop, which may hold anything: its access restricted, one inherited from Hubs included, and full "
                    "access for the people who digest. On a Business or Enterprise plan, %s for the company group, then a page-level rule on Access; on a smaller "
                    "plan, which has neither, nobody else is given access, and the others drop through a form (docs/feed-the-inbox.md)" % CREATE_ONLY)
    if build and has_wiki and not wiki.get("data_source_id"):
        acts.append("\"Turn into wiki\" on the wiki page, then /abrain:module wiki on")
    if build:
        acts.append(_wikis_to_make(state))
    if facts.get("unplaced"):
        acts.append(_unplaced_act(resolved, facts["unplaced"]))
    if facts.get("conflicts"):
        acts.append("these properties bear a name of the pack's with another type, and were left as they are: %s. Rename each in the app, then type "
                    "the command again, which adds the pack's" % "; ".join(facts["conflicts"]))
    if facts.get("refused"):
        acts.append("these statements Notion refused, each made in the app: %s" % "; ".join(facts["refused"]))
    hand = workspace.hand_summary(resolved, names, facts.get("gained"), there)
    if hand:
        acts.append("these properties: %s" % "; ".join(hand))
    acts += _documents_acts(state, facts, built, run)
    views = workspace.view_hand_steps(resolved, names, facts.get("views_added")) + list(facts.get("views_missing") or [])
    if views:
        acts.append("in these views: %s" % "; ".join(views))
    acts.append(pagetemplates.closing_act(facts.get("templates") or []))
    acts.append(review.closing_act(resolved, names, types, [n for n, e in state["wikis"].items() if e.get(workspace.ASIDE)]) if build else None)
    if facts.get("icons"):
        acts.append("these icons, set in the app (page menu, \"Add icon\"): %s" % "; ".join(facts["icons"]))
    acts.append(_database_icons_line(resolved, facts.get("bare") or [] if build else [n for n in facts.get("bare") or [] if n in built]))
    acts += list(facts.get("labels") or [])
    left = _callouts_left(state)
    if left:
        acts.append("the gray callout at the start of %s" % "; ".join(left))
    if build and whole and workspace.containers(resolved):
        acts.append("Lock page on each container (••• › Lock page), Lock database on each base once its views and layout are set (it "
                    "refuses a page-layout change)%s: no hosted tool sets them" % (
                        ", and the teamspace owner's switch that stops members editing its sidebar" if resolved["levels"].get("access_property") else ""))
    return ["(%d) %s" % (i + 1, a) for i, a in enumerate(a for a in acts if a)]


def _documents_acts(state: dict, facts: dict, built: List[str], run: Optional[str]) -> List[str]:
    """What a workspace built before packs 3.1.0, which brought Documents, needs beyond its new databases: said by the run that adds it and,
    for the pack it was first built with, each time the whole list is given."""
    first = checks._version(state["settings"].get("first_pack_version") or state["settings"].get("pack_version"))
    if DOCUMENTS not in state["resolved"]["databases"] or not (DOCUMENTS in built and TIMELINE not in built or (
            run == "same" and first and first < checks._version("3.1.0"))):
        return []
    acts = ["Documents added to May write, on the Agents registry row of each agent that makes some, then /abrain:connect on each machine",
            "a linked view of Documents filtered on this page, in the page template of each entity database and on the pages that hold documents "
            "(the build never changes a template already made; asked now, in this session, Claude can add them: the guard refuses it to another)"]
    if facts.get("timeline_filtered"):
        acts.append("in Timeline / Evidence, the filter of the view Timeline removed: made before packs 3.1.0, it shows the earlier system's rows alone "
                    "(asked now, in this session, Claude can remove it)")
    return acts


def _expand_module(run: dict, store: Store, env: Optional[dict]) -> str:
    opts = run["opts"]
    name, state = opts["positionals"]
    bindings, _errors = session.load_bindings(session.binding_folder(env))
    connection = _single_connection(opts, bindings)
    if connection is None:
        run["errors"] = ["connection"]
        return "abrain module: name the workspace with --connection (%s). Nothing was written." % (", ".join(sorted(bindings)) or "no binding yet: /abrain:connect")
    binding = bindings[connection]
    packs = _packs()
    declared = (packs.get(str(binding.get("pack"))) or {}).get("modules") or {}
    retired = (packs.get(str(binding.get("pack"))) or {}).get("retired_modules") or {}
    if name in retired:
        run["errors"] = ["module"]
        return "abrain module: the %s pack %s has retired the module %s (%s). Nothing was written." % (
            binding.get("pack"), (packs.get(str(binding.get("pack"))) or {}).get("version"), name, retired[name])
    if name not in declared or declared[name].get("offered", True) is False:
        run["errors"] = ["module"]
        return "abrain module: the %s pack does not offer a module %s (it offers %s). Nothing was written." % (
            binding.get("pack"), name, ", ".join(m for m, s in declared.items() if s.get("offered", True) is not False))
    if name == session.IMPORT and state == "off" and session.with_import({"pack_version": binding.get("pack_version"), "modules": []})["modules"]:
        run["errors"] = ["not built"]
        return ("abrain module: this workspace was built with the pack %s, before the module import existed, so nothing can say there that it is off: its admin types "
                "/abrain:build-workspace, everyone /abrain:connect, then this line again. Nothing was written." % binding.get("pack_version"))
    current = list(binding.get("modules") or [])
    modules = sorted(set(current) | {name}) if state == "on" else sorted(set(current) - {name})
    resolved = workspace.resolved_pack(str(binding.get("pack")), modules, packs)
    before = workspace.resolved_pack(str(binding.get("pack")), current, packs)
    run.update(plan={"pack": binding.get("pack"), "modules": modules, "connection": connection,
                     "parent": checks.normalize_id(str(opts.get("parent") or "")) or None,
                     "perimeter": None, "group_name": None, "kind": "module", "switch": [name, state], "skip_schema": state == "off"})
    gained = [n for n in workspace.build_order(resolved) if n not in workspace.build_order(before)]
    lost = [n for n in workspace.build_order(before) if n not in workspace.build_order(resolved)]
    lines = ["abrain module: %s %s in %s; the modules become %s." % (name, state, connection, ", ".join(modules) or "none")]
    if state == "on":
        lines.append("Databases it adds: %s. Its properties and values on the other databases are added where the live schema lacks them." % (", ".join(gained) or "none"))
    else:
        lines.append("Nothing is deleted: %s stay in Notion, and the guard refuses writes to them and to the module's properties once each person's binding is rebuilt (/abrain:connect)." % (", ".join(lost) or "its properties"))
    if (binding.get("modules") or []) == modules:
        lines.append("The binding already lists these modules; the settings page is rewritten only if it differs.")
    if not run["apply"]:
        lines.append("Dry run: nothing is created in Notion and the settings page is not rewritten.")
        return "\n".join(lines)
    _plan_journal(run, env)
    lines.append(_next_step(run, store, env))
    return _cap(lines)


def _expand_add_entity_type(run: dict, store: Store, env: Optional[dict]) -> str:
    opts = run["opts"]
    name = opts["positionals"][0]
    bindings, _errors = session.load_bindings(session.binding_folder(env))
    connection = _single_connection(opts, bindings)
    if connection is None:
        run["errors"] = ["connection"]
        return "abrain add-entity-type: name the workspace with --connection (%s). Nothing was written." % (", ".join(sorted(bindings)) or "no binding yet: /abrain:connect")
    binding = bindings[connection]
    packs = _packs()
    pack_name = str(binding.get("pack"))
    resolved = workspace.resolved_pack(pack_name, binding.get("modules"), packs)
    if name not in resolved["databases"]:
        run["errors"] = ["undeclared"]
        return "\n".join([
            "abrain add-entity-type: the %s pack does not declare %s yet. An entity type is a pack change: a pull request on the plugin's "
            "repository adds it, and the plugin's next version carries it to every machine. Until then the guard refuses a database and a "
            "relation the installed pack does not declare (lib/checks.py, checks wrong-connection and undeclared-property), so nothing is created now." % (pack_name, name),
            "The change, with the relation it adds to every record database:", workspace.entity_type_patch(pack_name, name),
            "Once the plugin carries it, /abrain:add-entity-type %s --apply builds the database and its relations." % name])
    if name in (binding.get("databases") or {}):
        run["errors"] = ["exists"]
        return "abrain add-entity-type: %s already exists in %s (collection://%s). /abrain:doctor compares it with the pack." % (
            name, connection, ((binding.get("databases") or {}).get(name) or {}).get("data_source_id"))
    run.update(plan={"pack": pack_name, "modules": list(binding.get("modules") or []), "connection": connection,
                     "parent": checks.normalize_id(str(opts.get("parent") or "")) or None,
                     "perimeter": None, "group_name": None, "kind": "add-entity-type"})
    db = resolved["databases"][name]
    # Packs 3.0.0 give one entity several linked relations (Concepts: Products, Tools and Terms): each is named.
    relations = list(dict.fromkeys(s["name"] for n in workspace.build_order(resolved) for s in resolved["databases"][n]["properties"].values()
                                   if s.get("linked") and s.get("to") == name))
    linked_on = [n for n in workspace.build_order(resolved) if any(r in resolved["databases"][n]["properties"]
                 and resolved["databases"][n]["properties"][r].get("linked") for r in relations)]
    lines = ["abrain add-entity-type: %s, an entity database of the %s pack, in %s." % (name, pack_name, connection),
             "Its own columns: %s." % workspace.create_statement(db),
             "The relation%s %s it adds to every record database: %s." % ("s" if len(relations) > 1 else "", ", ".join(relations) or "(none)",
                                                                        ", ".join(linked_on) or "none")]
    if not run["apply"]:
        lines.append("Shown only: nothing is created until /abrain:add-entity-type %s --apply." % name)
        return "\n".join(lines)
    _plan_journal(run, env)
    lines.append(_next_step(run, store, env))
    return _cap(lines)


def _single_connection(opts: dict, bindings: Dict[str, dict]) -> Optional[str]:
    if opts.get("connection"):
        return opts["connection"] if opts["connection"] in bindings else None
    return next(iter(bindings)) if len(bindings) == 1 else None


def _plan_journal(run: dict, env: Optional[dict]) -> Store:
    """The run's journal; one left by a build of another pack or parent page is set aside."""
    plan = run["plan"]
    book = journal(plan["connection"], env)
    head = book.get("plan") or {}
    if head and (head.get("pack") != plan["pack"] or (plan.get("parent") and head.get("parent") and head["parent"] != plan["parent"])):
        book.clear()
        head = {}
    if not book.keys("created-"):
        book.put("plan", _journal_head(dict(plan, parent=plan.get("parent") or head.get("parent"))))
    elif session.with_import({"pack_version": head.get("version"), "modules": []})["modules"] and session.IMPORT not in plan["modules"]:
        run["plan"] = dict(plan, modules=list(plan["modules"]) + [session.IMPORT])  # databases an earlier version began, with an import's columns
    return book


def _plan_state(run: dict, store: Store, env: Optional[dict]) -> dict:
    plan = run["plan"]
    connection = plan["connection"]
    book = journal(connection, env)
    packs = _packs()
    resolved = workspace.resolved_pack(plan["pack"], plan["modules"], packs)
    held = store.get("settings") or {}
    settings = held.get("settings") or {}
    renamed_dbs, _renamed = workspace.current_names(settings.get("databases"), resolved)
    if _renamed:  # an earlier pack's names: the same databases, renamed by this run, never built twice
        settings = dict(settings, databases=renamed_dbs)
    ids = {n: dict(e) for n, e in (settings.get("databases") or {}).items()}
    for key in book.keys("created-"):
        data = book.get(key) or {}
        ids[data["name"]] = {"database_id": data.get("database_id"), "data_source_id": data.get("data_source_id"),
                             "kind": resolved["databases"].get(data["name"], {}).get("kind"),
                             "module": resolved["databases"].get(data["name"], {}).get("module"), "new": True,
                             "adopted": bool(data.get("adopted"))}
    pages = {n: dict(e) for n, e in (settings.get("pages") or {}).items()}
    for key in ("readme", "wiki"):
        made = book.get("page-" + key)
        if made:
            pages[key] = dict(pages.get(key) or {}, **made)
    if store.get("wiki-undone") and pages.get("wiki"):
        pages["wiki"] = {"page_id": pages["wiki"].get("page_id")}
    wikis = {n: dict(e) for n, e in (settings.get("wikis") or {}).items() if isinstance(e, dict)}
    for key in store.keys("wikiread-"):  # read again by each run: a page may have been turned into a wiki since, or back into a page
        read = store.get(key) or {}
        if read.get("name"):
            before = wikis.get(read["name"]) or {}  # another page than the one recorded, or another data source, brings nothing of it along
            same = all(checks.normalize_id(str(before.get(k) or "")) == checks.normalize_id(str(read.get(k) or "")) for k in ("page_id", "data_source_id"))
            wikis[read["name"]] = dict(before if same else {}, **{k: v for k, v in read.items() if k in ("page_id", "data_source_id") and v})
            wikis[read["name"]].pop(workspace.ASIDE, None)
            if before.get(workspace.ASIDE) and read["name"] not in (plan.get("wikis") or {}):  # named again by its page, it is left aside no more
                wikis[read["name"]][workspace.ASIDE] = True
    for name in plan.get("wikis_off") or []:  # what is known of it stays: the pages people wrote there are theirs still
        wikis[name] = dict(wikis.get(name) or {}, **{workspace.ASIDE: True})
    for name, entry in list(wikis.items()) + [("wiki", pages.get("wiki") or {})]:  # its title and its title property, as its schema showed them
        shown = store.get("wikischema-" + (checks.normalize_id(str(entry.get("data_source_id") or "")) or "?")) or {}
        titled = next((n for n, s in (shown.get("properties") or {}).items() if s.get("type") == "title"), None)
        if titled:
            entry.update({"title_property": titled}, **({"title": shown["title"]} if shown.get("title") else {}))
    parent = plan.get("parent") or settings.get("parent_page_id") or (book.get("plan") or {}).get("parent")
    held_containers = workspace.recorded_containers(settings, parent, resolved)
    held_containers.update({n: i for n, i in (plan.get("containers") or {}).items() if i})
    bound = session.load_bindings(session.binding_folder(env))[0].get(connection)
    return {"binding": bound, "here": _structure(bound, parent), "bound": None if bound is None else {checks.normalize_id(str(e.get("data_source_id") or "")) for e in (bound.get("databases") or {}).values()},
            "plan": plan, "connection": connection, "resolved": resolved, "settings": settings, "settings_page": held.get("page_id"),
            "containers": held_containers,
            "ids": ids, "pages": pages, "wikis": wikis, "self": store.get("self"), "groups": store.get("groups"), "search": store.get("search"),
            "catch": book.get("page-catch") or settings.get("catch_all"), "parent": plan.get("parent") or settings.get("parent_page_id") or (book.get("plan") or {}).get("parent"),
            "trashed": [n for n in workspace.beyond_pack(settings.get("databases"), resolved) if (store.get("beyond-" + n) or {}).get("deleted")],
            "journal": book}


def _group(state: dict) -> Tuple[Optional[str], Optional[str]]:
    """(name, id) of the company group: the name given with --company-group, else the settings
    page's, else "<workspace name> Internal". notion-get-groups is asked with that name and a group whose
    name is the same, case and edge spaces aside, is taken; its own name, as Notion holds it, is
    the one recorded. None found: the settings page's id, if any."""
    settings = state["settings"]
    me = state["self"] or {}
    name = state["plan"].get("group_name") or settings.get("company_group_name") or (
        "%s Internal" % me["workspace_name"] if me.get("workspace_name") and not settings.get("company_group_id") else None)
    found = None
    for group in state["groups"] or []:
        if name and group["name"].strip().lower() == name.strip().lower():
            found, name = group["id"], group["name"]
    return name, found or settings.get("company_group_id")


def _structure(held: Optional[dict], parent: Any = None) -> dict:
    """{"parent", "ids"} of a workspace as a binding or a settings page records it, with "settings" and "Agents", the page of its settings and
    the one that lists it, when they are named; ``ids``: its parent page, its containers, its databases (``bases``). {} for another one than ``parent``'s."""
    ident = lambda v: checks.normalize_id(str(v or ""))  # noqa: E731
    held, under = held or {}, ident((held or {}).get("parent_page_id"))
    if not under or (parent is not None and under != ident(parent)):
        return {}
    containers = {n: ident((e or {}).get("page_id")) for n, e in (held.get(workspace.CONTAINERS_KEY) or {}).items()}
    found = {"parent": under, "settings": ident(((held.get("pages") or {}).get("settings") or {}).get("page_id")), AGENTS: containers.get(AGENTS), HOME: containers.get(HOME)}
    bases = [i for i in (ident((e or {}).get("database_id")) for e in (held.get("databases") or {}).values()) if i]
    return dict({k: v for k, v in found.items() if v}, ids=[i for i in [under, *containers.values()] if i] + bases, bases=bases)


def _meant(typed: str, listed: List[str], holds: bool, known: List[dict]) -> Optional[str]:
    """The parent page of the workspace the page --parent names is part of, when it is not that page: one of its containers, or a page above it.
    ``holds``: databases of the pack sit on the typed page itself, which is a parent page then, whatever other page it lists, unless one of them
    is that workspace's own, moved there. ``known``: the workspaces this run knows, by the binding and by the settings pages it read."""
    for one in known:
        if one and typed not in (one["parent"], one.get(HOME)) and (typed in one["ids"] or set(listed) & set(one["bases"] if holds else one["ids"])):
            return one["parent"]
    return None


def _settings_listed(response: Any) -> List[str]:
    """The pages titled "abrain settings" a fetched page lists: a search ranks its results and may miss one, the page that holds it does not."""
    return [i for title, i in notionread.parse_child_pages(response) if title.lower() == workspace.SETTINGS_TITLE]


def _in_the_trash(response: Any) -> bool:
    return bool((notionread.page_tag(response) or {}).get("deleted"))


def _settings_hits(response: Any) -> Tuple[List[str], bool]:
    """(ids of the results titled "abrain settings", whether any was found) of a search.
    The observed shape (03-12-2026) is {"results": [{"id", "title", ...}], "type"}: only a result
    with that exact title is a settings page; another page that names those words is not. Any
    other shape fails closed: a result that names the title anywhere counts as found, even unread."""
    top = notionread._top_result(response)
    listed = top.get("results") if isinstance(top, dict) and isinstance(top.get("results"), list) else None
    hits: List[str] = []
    titled = False
    for obj in (listed if listed is not None else notionread._all_dicts(response)):
        if isinstance(obj, dict) and str(obj.get("title") or "").strip().lower() == workspace.SETTINGS_TITLE:
            titled = True
            ident = checks.normalize_id(str(obj.get("id") or obj.get("url") or ""))
            if ident and ident not in hits:
                hits.append(ident)
    if listed is not None:
        return hits, bool(hits) or titled
    return hits, bool(hits) or any(workspace.SETTINGS_TITLE in t.lower() for t in notionread.texts(response))


def _titled_settings(response: Any) -> Optional[str]:
    """The id of a fetched page titled "abrain settings", or None."""
    title = (notionread._top_result(response) or {}).get("title")
    return notionread.fetched_page_id(response) if str(title or "").strip().lower() == workspace.SETTINGS_TITLE else None


AGENTS, HOME = "Agents", "Data foundation"  # the container the build writes the settings page in, and the one that is the parent page

SETTINGS_UNREAD = ("the page \"%s\" (%s) holds no settings that can be read. When it is abrain's, a person gives it back its text in the app (••• › "
                   "Version history); when it is another page, a person renames it")


def _settings_unread(pages: List[str]) -> str:
    """Never taken for a workspace with no settings page: the build would make every database a second time."""
    return "The run stops here, and nothing was made: %s. Then the same command is typed again." % " ".join(
        SETTINGS_UNREAD % (workspace.SETTINGS_TITLE, workspace.dashed(p) or p) for p in pages[:1])


def _other_structure(plan: dict, settings: dict) -> bool:
    """Whether a settings page read during a build with --parent is not that page's structure: it names another parent page, or
    none (a positive match only: the search covers the whole workspace)."""
    under = checks.normalize_id(str(plan.get("parent") or ""))
    theirs = checks.normalize_id(str(settings.get("parent_page_id") or ""))
    return bool(under and theirs != under)


_NAME_AT_HEAD = re.compile(r"^\s*([A-Z0-9][^,:;.()]{1,39}?)\s*[,:(]")


def company_name(plan: dict) -> Optional[str]:
    """The company's name for the wiki root: ``--company``, else the words that open the
    perimeter sentence when they read as a name (a capital first, before the first comma, colon
    or bracket, five words at most). Never the Notion workspace's name, which may be a person's."""
    given = str(plan.get("company") or "").strip()
    if given:
        return given
    match = _NAME_AT_HEAD.match(str(plan.get("perimeter") or ""))
    if match and len(match.group(1).split()) <= 5:
        return match.group(1).strip()
    return None


def _wiki_title(state: dict) -> str:
    if state["plan"]["pack"] == "company":
        name = company_name(state["plan"])
        return "%s wiki" % name if name else "Company wiki"
    return "Personal brand"


def _settings_for(state: dict) -> dict:
    resolved = state["resolved"]
    me = state["self"] or {}
    group_name, group_id = _group(state)
    dbs = {}
    for name in workspace.build_order(resolved):
        entry = state["ids"].get(name)
        if entry:
            dbs[name] = {"database_id": entry.get("database_id"), "data_source_id": entry.get("data_source_id"),
                         "kind": resolved["databases"][name]["kind"], "module": resolved["databases"][name]["module"]}
            read = state["journal"].get("views-" + name)
            views = workspace.view_list(read if read is not None else entry.get("view_ids"))
            if views:
                dbs[name]["view_ids"] = views
    for name, entry in (state["settings"].get("databases") or {}).items():
        if name not in state["trashed"] and not (isinstance(entry, dict) and entry.get("formerly")):
            dbs.setdefault(name, entry)  # a database of a module now off stays listed: its data stays in Notion
    catch = dict(resolved.get("catch_all") or {})
    catch.pop("kind", None)
    catch.pop("icon", None)
    if state["catch"]:
        catch["page_id"] = state["catch"].get("page_id")
    sensitive = (resolved["databases"].get(checks.current_name(resolved, "Memory"), {}).get("properties", {}).get("Sensitive") or {}).get("values")  # the database earlier packs name Memory
    # A module turned off adds nothing, so a workspace built with an earlier pack stays one: its page keeps that pack's version.
    # Nor does it name ``import`` there: the plugins that built it do not know that module, and would refuse every write.
    version = (state["settings"].get("pack_version") if state["plan"].get("skip_schema") else None) or resolved.get("version")
    implied = {session.IMPORT} if session.with_import({"pack_version": version, "modules": []})["modules"] else set()
    changes = dict(pack=resolved["name"], pack_version=version,
                   first_pack_version=state["settings"].get("first_pack_version") or state["settings"].get("pack_version") or resolved.get("version"), modules=sorted(set(resolved["modules_on"]) - implied),  # a retired module drops out
                   perimeter=state["plan"].get("perimeter") or state["settings"].get("perimeter"),
                   workspace_id=me.get("workspace_id") or state["settings"].get("workspace_id"),
                   workspace_name=me.get("workspace_name") or state["settings"].get("workspace_name"),
                   owner_user_id=state["settings"].get("owner_user_id") or me.get("user_id"),
                   catch_all=catch, sensitive_values=sensitive, databases=dbs,
                   pages=dict({k: v for k, v in state["pages"].items() if k != "settings"},
                              **({workspace.BOOTSTRAP: {"page_id": state["plan"]["bootstrap"]}} if state["plan"].get("bootstrap") else {})),
                   wikis=state.get("wikis") or None, parent_page_id=state["parent"],
                   containers={n: {"page_id": i} for n, i in state["containers"].items()} or None)
    if resolved["levels"].get("access_property"):
        changes.update(company_group_id=group_id, company_group_name=group_name)
    settings = workspace.merge_settings(state["settings"], **changes)
    if "wiki" in state["pages"] and not state["pages"]["wiki"].get("data_source_id") and "wiki" in settings["pages"]:  # nor this one, once a page again
        settings["pages"] = dict(settings["pages"], wiki={k: v for k, v in settings["pages"]["wiki"].items() if k != "data_source_id"})
    if settings.get("wikis"):  # not merged: a wiki taken off, or named at another page, leaves nothing of its entry
        settings["wikis"] = {n: {k: v for k, v in e.items() if v} for n, e in state["wikis"].items()}
        if not settings["wikis"]:
            del settings["wikis"]
    if state["trashed"]:
        settings["databases"] = {n: e for n, e in settings["databases"].items() if n not in state["trashed"]}
    return settings


_AGAIN = (" It was written again from what %s said. Not recovered, from a binding: what changed on that page since this machine's last /abrain:connect (a module, a wiki), "
          "what a person had added to it by hand, and the name of the company group, whose id is there: --modules, --wiki and --company-group give them back.")
_REQUEST = re.compile(r"(?m)^Next\b[^\n]*\bnotion-[a-z-]+")


def _next_step(run: dict, store: Store, env: Optional[dict]) -> str:
    """The plan's next call (``_plan_step``), kept as the request made last (``_stuck``)."""
    text = _plan_step(run, store, env)
    starts = [m.start() for m in _REQUEST.finditer(text)]
    store.put("asked", text[starts[-1]:] if starts else "")
    return text


def _stuck(run: dict, asked: str, tool: str, tool_input: dict, note: str) -> str:
    """What stops a request that would come back without end: the call it names was made, and its answer left the same request, whether the
    note says so or there is none, the last one then standing. "" when the run went on, or when the call was another than the one asked."""
    named = re.search(r"notion-[a-z-]+", asked)
    if not named or named.group(0) != tool or (note and asked not in note):
        return ""
    parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
    on = {checks.normalize_id(str(v)) for v in [tool_input.get(k) for k in ("id", "page_id", "data_source_id", "database_id")] + list(parent.values()) if v}
    on = (on | {session._query_source(tool_input)[0] if tool == "notion-query-data-sources" else None}) - {None}
    wanted = {checks.normalize_id(i) for i in checks._UUID.findall(asked)}
    if on and wanted and not on & wanted:
        return ""
    fix = ("The person looks at that page in the app (in the trash, a wiki or a database where a page is meant, another page than the one meant), and puts "
           "it right, or the argument that names it" if tool == "notion-fetch" else
           "The person looks at what that call made or changed, if anything")
    return ("abrain %s: this %s was answered, and the plan could use nothing of the answer: it would ask for the same call again without end. The run stops "
            "here: do not make it again. Report what was asked (%s) with what came back. %s; then the same command is typed again, and goes on "
            "from what exists." % (run["command"], tool, asked[named.start():].split("\n", 1)[0][:300].rstrip(" .:"), fix))


def _plan_step(run: dict, store: Store, env: Optional[dict]) -> str:
    """The plan's next call, from what the session has recorded: the build engine shared by
    build-workspace, module and add-entity-type."""
    state = _plan_state(run, store, env)
    plan, resolved, conn = state["plan"], state["resolved"], state["connection"]
    kind = plan["kind"]
    if store.get("settings-written"):
        return "The settings page is written.%s %s" % (_AGAIN % store.get("written-again") if store.get("written-again") else "", _closing(state, workspace.settings_problems(store.get("settings-pending") or {}, _packs()), store.get("left") or {}))
    if state["self"] is None:
        return "Next: notion-get-self through %s." % conn
    if not state["settings"]:
        if kind == "build":
            search = state["search"]
            under = checks.normalize_id(str(plan.get("parent") or ""))
            known = state["here"].get("settings")
            if search is None and known and not store.get("bound-read"):
                # A search ranks its results and gives ten: in a workspace that holds more such pages than that, this structure's may be missed.
                return ("Next: notion-fetch %s, the \"%s\" page this machine's binding names for the structure under %s. Should Notion refuse it, "
                        "search %s for \"%s\" instead, with no page_url and page_size 50, and go on from there." % (
                            workspace.dashed(known), workspace.SETTINGS_TITLE, workspace.dashed(under), conn, workspace.SETTINGS_TITLE))
            if search is None and under:
                # The settings page may sit beside the parent page, in « Agents » (packs 3.0.5), where a
                # search narrowed to the parent page does not reach: the whole workspace is searched, and only the settings page
                # whose recorded parent is --parent is completed.
                return ("Next: notion-search through %s for \"%s\" with no page_url and page_size 50: a structure whose settings name %s, the page --parent "
                        "names, as their parent page is completed rather than built twice, and one built elsewhere in the workspace is left "
                        "alone." % (conn, workspace.SETTINGS_TITLE, workspace.dashed(under)))
            if search is None:
                return "Next: notion-search through %s for \"%s\", so that a workspace already set up is completed rather than built twice." % (conn, workspace.SETTINGS_TITLE)
            if search.get("several"):
                return ("This workspace holds %d pages titled \"%s\", so %d structures, and no --parent says which one is meant. The build stops here: "
                        "nothing was made. Type the command again with --parent <the page that structure was built under>." % (
                            search["several"], workspace.SETTINGS_TITLE, search["several"]))
            if search.get("page_id"):
                return "Next: notion-fetch %s, the \"%s\" page %s." % (search["page_id"], workspace.SETTINGS_TITLE, (
                    "that page lists" if search["page_id"] in (search.get("listed") or []) else "the search found"))
            last = _last_known(state, store) if search.get("unread") else None
            if search.get("unread") and not (plan.get("finish") and last):
                return _settings_unread(search["unread"]) + (_FINISH_AGAIN % last[1] if last else "")
            if search.get("found"):
                return "Next: notion-fetch the \"%s\" page the search listed (the hook could not read its id), so the workspace is completed rather than built twice." % workspace.SETTINGS_TITLE
            if not state["parent"]:
                return ("No \"%s\" page was found in this workspace, and no --parent says where to build one. The build stops here: nothing was "
                        "made. To build a new structure, type the command again with --parent <page>." % workspace.SETTINGS_TITLE)
            step = _structure_reads(state, store) or _no_settings_page(run, state, store, env) or _adoption_step(state, store)
            if step:
                return step
        elif (store.get("search") or {}).get("unread"):
            return _settings_unread(store.get("search")["unread"])
        else:
            bindings, _ = session.load_bindings(session.binding_folder(env))
            page = (((bindings.get(conn) or {}).get("pages") or {}).get("settings") or {}).get("page_id")
            return "Next: notion-fetch %s, the \"%s\" page of %s." % (page or "of the settings page (search \"%s\")" % workspace.SETTINGS_TITLE, workspace.SETTINGS_TITLE, conn)
    if resolved["levels"].get("access_property"):
        name, group_id = _group(state)
        if not group_id and state["groups"] is None:
            return "Next: notion-get-groups through %s with the query \"%s\" (the company group)." % (conn, name)
    if plan.get("skip_schema"):
        return _pages_step(state, store, env)
    existing = [n for n in workspace.build_order(resolved) if n in (state["settings"].get("databases") or {})]
    unread = [n for n in existing if store.get("schema-" + n) is None]
    if not unread and _import_step(run, store, state):
        return _next_step(run, store, env)
    if unread:
        beyond = {n: i for n, i in workspace.beyond_pack(state["settings"].get("databases"), resolved).items() if store.get("beyond-" + n) is None}
        first = ("Next: notion-fetch %s: beyond the pack; one in Notion's trash leaves the settings page. Then" % ", ".join(
            "%s (%s)" % (workspace.dashed(i), n) for n, i in beyond.items())) if beyond else "Next:"
        return "%s notion-fetch of each database already in the workspace, for its live schema: %s." % (first, "; ".join(
            "collection://%s (%s)" % (state["ids"][n].get("data_source_id"), n) for n in unread))
    stop = _before_the_first_write(state, store)
    if stop:
        return stop
    for name in workspace.build_order(resolved):
        old = (state["ids"].get(name) or {}).get("formerly")
        if old and not state["journal"].get("renamed-" + name):
            return ("Next: notion-update-data-source through %s on %s (data_source_id collection://%s) with the title \"%s\" and no "
                    "statements. An earlier pack named this database %s: it is the pack's %s, renamed here and not built a second time." % (
                        conn, old, state["ids"][name]["data_source_id"], name, old, name))
    absent = [n for n in workspace.build_order(resolved) if n not in state["ids"]]
    # A database the pack places outside the parent page is made only under the page --place names: never under --parent.
    places = plan.get("places") or {}
    missing = [n for n in absent if n not in _unplaced(resolved, absent, places)]
    if missing:
        name = missing[0]
        db, said = resolved["databases"][name], labels.description(resolved, name)
        done = len(workspace.build_order(resolved)) - len(absent)
        home = workspace.home_page(resolved, name, state["containers"], state["parent"])
        container = workspace.container_of(resolved, name)
        where = ("%s, the page --place names (the pack places %s %s)" % (workspace.dashed(places[name]), name, workspace.placed_elsewhere(resolved, name))
                 if name in places else
                 "%s, its container « %s »" % (home, container) if container and state["containers"].get(container) else home)
        return ("Next (%d of %d databases exist): notion-create-database through %s with title \"%s\", parent page_id %s, %sand schema:\n%s" % (
            done, len(workspace.build_order(resolved)), conn, name, where, "the description \"%s\" " % said if said else "",
            workspace.create_statement(db, _connections(conn, env))))
    for name in workspace.build_order(resolved):
        done, sent = _altered(state["journal"], name)
        if done:
            continue
        statements, waiting = _statements_for(state, store, name, env)
        left = [s for s in statements if _statement_key(s) not in sent]
        if left:
            # At most BATCH statements a call; the journal keeps each one sent, so a build stopped between two calls and
            # typed again sends the rest and never a statement made already.
            part = ("" if len(statements) <= BATCH else " (%d of its %d statements, at most %d a call; the hook records each call and names the next)"
                    % (min(len(left), BATCH), len(statements), BATCH))
            return "Next: notion-update-data-source through %s on %s (data_source_id collection://%s)%s with the statements:\n%s%s" % (
                conn, name, state["ids"][name]["data_source_id"], part, "; ".join(left[:BATCH]),
                ("\nWaiting for their target: %s." % ", ".join(waiting)) if waiting else "")
    for name in workspace.build_order(resolved):
        for prop, statement in _computed_for(state, store, name):
            if state["journal"].get("computed-%s-%s" % (name, prop)) is None:
                kind = resolved["databases"][name]["properties"][prop]["type"]
                return ("Next: notion-update-data-source through %s on %s (data_source_id collection://%s) with the statement:\n%s\n"
                        "This is the pack's %s %s, sent alone, after every relation: send it exactly as given. If Notion refuses it, do "
                        "not change it, split it or send another form: the hook records the refusal, the statement goes to the admin's "
                        "list with Notion's reason, and the build goes on." % (conn, name, state["ids"][name]["data_source_id"], statement, kind, prop))
    return _views_step(state, store, env)


def _to_make(state: dict) -> List[str]:
    """The databases this run makes: the pack's that no settings page and no journal knows, but one with no place given (``_unplaced``)."""
    absent = [n for n in workspace.build_order(state["resolved"]) if n not in state["ids"]]
    return [n for n in absent if n not in _unplaced(state["resolved"], absent, state["plan"].get("places"))]


def _pages_wanted(state: dict) -> List[str]:
    on = {"core"} | set(state["resolved"]["modules_on"])
    return [p["name"] for p in state["resolved"]["pages"].values() if p["module"] in on and p["name"] != "settings"]


def _before_the_first_write(state: dict, store: Store) -> Optional[str]:
    """What could stop the run, looked at while nothing is written yet: a parent page nobody named, a database an earlier run made and no
    settings page knows (``_adoption_step``), a wiki that cannot take the pack's properties or that sits elsewhere (``_wikis_step``). The
    next read, or the stop; None once the way is clear."""
    lacking = [n for n in _to_make(state) if n not in (state["plan"].get("places") or {})]
    if not state["parent"] and lacking:
        return "The databases %s need a parent page, which the settings page does not name: run the command again with --parent <page>." % ", ".join(lacking)
    pages = [n for n in _pages_wanted(state) if not (state["pages"].get(n) or {}).get("page_id")]
    if not state["parent"] and pages:
        return "The %s page needs a parent page: run the command again with --parent <page>." % pages[0]
    begun = _to_make(state) or store.get("written-again") or [n for n, e in state["ids"].items() if e.get("new")]
    return (_adoption_step(state, store) if state["settings"] and begun else None) or _wikis_step(state, store)


def _views_to_read(state: dict) -> List[str]:
    """The databases whose views this run reads from a fetch of the database, for the settings
    page's ``view_ids``: every one in a build; in a module or add-entity-type run, the new ones
    and those the settings page lists no view for. A database with no known database id is left
    out (its views stay unlisted, which only makes the guard ask for more fetches)."""
    resolved, book = state["resolved"], state["journal"]
    names, gained = [], _modules_gained(state)
    for name in workspace.build_order(resolved):
        entry = state["ids"].get(name) or {}
        if not checks.normalize_id(str(entry.get("database_id") or "")) or book.get("views-" + name) is not None:
            continue
        if (state["plan"]["kind"] == "build" or entry.get("new") or not entry.get("view_ids")
                or any(v["module"] in gained or _later(state, v) for v in workspace.view_specs(resolved["databases"][name], resolved))):
            names.append(name)
    return names


def _view_key(name: Any) -> str:
    """A view's name as the plan compares it: case and spacing left out."""
    return " ".join(str(name or "").split()).casefold()


def _view_refusals(book: Store, name: str) -> Dict[str, dict]:
    return book.get("viewrefused-" + name) or {}


def _expected_configure(view: dict, refused: Dict[str, dict]) -> str:
    """What a view must hold: the pack's configure, or its layout alone once Notion refused the
    configure (the rest is then the admin's)."""
    held = refused.get(_view_key(view["name"]))
    return held["configure"] if held and held.get("configure") is not None else view["dsl"]


def _views_todo(state: dict, name: str) -> List[Tuple[dict, Optional[dict], List[str]]]:
    """For a database whose views this run has read: each pack view missing (no view of the
    database is named after it, case and spacing aside) or present otherwise than its configure
    says (``viewdsl.differences`` on the body Notion returned): (view, present view or None,
    differences). A view Notion refused even in its layout is left out: it is the admin's."""
    book = state["journal"]
    bodies = book.get("viewbodies-" + name) or []
    refused = _view_refusals(book, name)
    out = []
    for view in workspace.view_specs(state["resolved"]["databases"][name], state["resolved"]):
        held = refused.get(_view_key(view["name"])) or {}
        if held.get("not_made") or held.get("update_refused"):
            continue
        present = [b for b in bodies if _view_key(b.get("name")) == _view_key(view["name"])]
        if not present:
            out.append((view, None, ["not made"]))
            continue
        try:
            found = viewdsl.differences(_expected_configure(view, refused), present[0].get("body"))
        except viewdsl.DSLError as error:
            found = ["its configure cannot be read (%s)" % error]
        if found:
            out.append((view, present[0], found))
    return out


def _modules_gained(state: dict) -> Set[str]:
    """The modules this run turns on in a workspace that has a settings page."""
    return set(state["resolved"]["modules_on"]) - set(state["settings"].get("modules") or []) if state["settings"] else set()


def _later(state: dict, view: dict) -> bool:
    """Whether a view came with a pack later than the one this workspace was built with."""
    built = checks._version(state["settings"].get("pack_version"))
    return bool(view.get("since") and built and built < checks._version(view["since"]))


def _views_added(state: dict, name: str) -> List[dict]:
    """The views a pack newer than the workspace's adds (their ``since``) to a database it already has, or that a module this run turns
    on adds there, and that no view there is named after. Its other views are left as they are, one a person deleted included: they are theirs."""
    gained = _modules_gained(state)
    present = {_view_key(v.get("name")) for v in state["journal"].get("viewnames-" + name) or []}
    refused = _view_refusals(state["journal"], name)
    return [v for v in workspace.view_specs(state["resolved"]["databases"][name], state["resolved"])
            if (_later(state, v) or v["module"] in gained) and _view_key(v["name"]) not in present
            and not (refused.get(_view_key(v["name"])) or {}).get("not_made")]


def _added_views_step(state: dict, store: Store) -> Optional[str]:
    """Those views, asked once a run for each database, whose fetch is then asked again for its views' ids. A run stopped before they are made
    leaves them to the next, which reads what is there."""
    book, conn = state["journal"], state["connection"]
    for name in workspace.build_order(state["resolved"]):
        entry = state["ids"].get(name) or {}
        if entry.get("new") or book.get("views-" + name) is None or store.get("viewsadded-" + name):
            continue
        added = _views_added(state, name)
        if added:
            store.put("viewsadded-" + name, True)
            book.put("viewsadded-" + name, [v["name"] for v in added])
            for key in ("views-", "viewbodies-"):
                book.put(key + name, None)
            return "\n".join(
                ["This pack adds to %s the views below, each made with notion-create-view through %s (database_id %s and data_source_id "
                 "collection://%s), named exactly as listed, of the type given, with the configure given sent exactly as written. The "
                 "views already there are not touched:" % (name, conn, workspace.dashed(entry["database_id"]), workspace.dashed(entry["data_source_id"]))]
                + [workspace.view_line(name, view) for view in added]
                + ["Next, once they are made: notion-fetch %s (%s), so that the settings page records its views." % (
                    workspace.dashed(entry["database_id"]), name)])
    return None


def _views_step(state: dict, store: Store, env: Optional[dict]) -> str:
    """The views, one database at a time: its note gives each view's exact configure; a fetch of
    the database then shows what Notion holds, which the plan compares with the pack. A view
    missing, or held otherwise, is listed once more (made, renamed or reconfigured); what still
    differs after that goes to the admin's list. Then the remaining databases are fetched for
    their view ids, and the pages follow."""
    resolved, book, conn = state["resolved"], state["journal"], state["connection"]
    targets = [n for n in workspace.build_order(resolved) if state["ids"].get(n, {}).get("new")
               and checks.normalize_id(str(state["ids"][n].get("database_id") or "")) and workspace.view_specs(resolved["databases"][n], resolved)]
    for index, name in enumerate(targets):
        entry = state["ids"][name]
        where = "database_id %s and data_source_id collection://%s" % (workspace.dashed(entry["database_id"]), workspace.dashed(entry["data_source_id"]))
        fetch = ("Next, once these views are made: notion-fetch %s (%s), so that the plan checks each view against the pack and the "
                 "settings page records its views." % (workspace.dashed(entry["database_id"]), name))
        if book.get("viewbodies-" + name) is None:
            if not book.get("viewsgiven-" + name):
                book.put("viewsgiven-" + name, True)
                lines = ["Views of %s (%d of %d databases with views), each made with notion-create-view through %s (%s), named exactly as "
                         "listed, of the type given, with the configure given sent exactly as written (none when it says so). Never "
                         "change a filter and never replace a date window by another: a part the view DSL cannot say is listed for the "
                         "app, and a view Notion refuses is answered by the hook." % (name, index + 1, len(targets), conn, where)]
                lines += [workspace.view_line(name, view) for view in workspace.view_specs(resolved["databases"][name], resolved)]
                return _cap(lines, 6000) + "\n" + fetch
            return fetch
        todo = _views_todo(state, name)
        if todo and not book.get("viewsrelisted-" + name):
            book.put("viewsrelisted-" + name, True)
            book.put("viewbodies-" + name, None)
            lines = ["These views of %s are not as the pack gives them (a run stopped in the views step, a call that failed, a view named "
                     "otherwise, or Notion kept another filter). A missing one is made with notion-create-view (%s), named exactly as "
                     "listed; one present under its name but otherwise is reconfigured with notion-update-view (its view_id and the "
                     "configure given, which clears its filter and sorts first); a listed view the database holds under another name, "
                     "among its views now, is renamed with notion-update-view (its view_id and the listed name), not made again:" % (name, where)]
            refused = _view_refusals(book, name)
            for view, present, found in todo:
                configure = _expected_configure(view, refused)
                if present is None:
                    lines.append(workspace.view_line(name, view, configure))
                else:
                    lines.append("- %s (view://%s): notion-update-view with configure `%s`: %s." % (
                        view["name"], workspace.dashed(present.get("view_id")), "; ".join(["CLEAR FILTER", "CLEAR SORT"] + ([configure] if configure else [])),
                        "; ".join(found)))
            lines.append("Its views now: %s." % (", ".join(b.get("name") or "?" for b in book.get("viewnames-" + name) or []) or "none"))
            return _cap(lines, 6000) + "\n" + fetch.replace("once these views are made", "once these views are made or corrected")
    unread = _views_to_read(state)
    if unread:
        return ("Next, once the views are made: notion-fetch of each database by its database id, so that the settings page records "
                "its views (a query of a view the binding lists is read as a query of its database): %s." % "; ".join(
                    "%s (%s)" % (workspace.dashed(state["ids"][n]["database_id"]), n) for n in unread))
    return _added_views_step(state, store) or labels.step(state) or pagetemplates.step(state) or _pages_step(state, store, env)


def _views_left(state: dict) -> List[str]:
    """The views this run leaves to the admin beyond the pack's own app parts: not made, held
    otherwise than sent, refused by Notion."""
    out = []
    book = state["journal"]
    for name in workspace.build_order(state["resolved"]):
        if not (state["ids"].get(name) or {}).get("new") or book.get("viewbodies-" + name) is None:
            out += ["%s, %s: not made: make it in the app, configured as the pack says (%s)" % (name, v["name"], v["dsl"] or "no configure")
                    for v in (_views_added(state, name) if book.get("viewsadded-" + name) else [])]
            continue
        for view, present, found in _views_todo(state, name):
            out.append("%s, %s: %s" % (name, view["name"], "not made: make it in the app, configured as the pack says (%s)" % (view["dsl"] or "no configure")
                                       if present is None else "set in the app what Notion did not keep: %s" % "; ".join(found)))
        for key, held in _view_refusals(book, name).items():
            view = next((v for v in workspace.view_specs(state["resolved"]["databases"][name], state["resolved"]) if _view_key(v["name"]) == key), None)
            if view is None:
                continue
            if held.get("not_made"):
                out.append("%s, %s: not made, Notion refused it (%s): make it in the app, configured as the pack says (%s)" % (name, view["name"], held.get("reason"), view["dsl"] or "no configure"))
            elif held.get("update_refused"):
                out.append("%s, %s: Notion refused its correction (%s): set in the app %s" % (name, view["name"], held.get("reason"), view["dsl"] or "its layout"))
            elif view["dsl"] != (held.get("configure") or ""):
                out.append("%s, %s: Notion refused its configure (%s), so it was made with its layout only: set in the app %s" % (
                    name, view["name"], held.get("reason"), view["dsl"]))
    return out


def _live_schema(state: dict, store: Store, name: str) -> Optional[dict]:
    """The live schema of a database the plan did not make: read in this run, or at its adoption."""
    if (state["ids"].get(name) or {}).get("adopted"):
        return state["journal"].get("live-" + name)
    return store.get("schema-" + name)


def _statements_for(state: dict, store: Store, name: str, env: Optional[dict]) -> Tuple[List[str], List[str]]:
    resolved = state["resolved"]
    db = resolved["databases"][name]
    entry = state["ids"].get(name, {})
    if entry.get("new") and not entry.get("adopted"):
        return workspace.relation_statements(db, state["ids"], state["pages"])
    live = _live_schema(state, store, name)
    if live is None:
        return [], []
    findings = workspace.diff_database(db, live, state["ids"], state["pages"], _connections(state.get("connection"), env))
    statements = [f["statement"] for f in findings if f.get("statement")
                  and (db["properties"].get(f["property"]) or {}).get("type") not in ("formula", "rollup")]
    waiting = [f["property"] for f in findings if f["kind"] == "missing" and not f.get("statement")
               and db["properties"].get(f["property"], {}).get("type") == "relation" and not db["properties"][f["property"]].get("generated")]
    return statements, waiting


def _computed_for(state: dict, store: Store, name: str) -> List[Tuple[str, str]]:
    """The formulas and rollups of a database to make by statement: all of a database this run
    made, those its live schema lacks for one it adopted or found."""
    entry = state["ids"].get(name) or {}
    db = state["resolved"]["databases"][name]
    if not checks.normalize_id(str(entry.get("data_source_id") or "")):
        return []
    if entry.get("new") and not entry.get("adopted"):
        return workspace.computed_statements(db)
    live = _live_schema(state, store, name)
    return workspace.computed_statements(db, live) if live is not None else []


def _structure_reads(state: dict, store: Store) -> Optional[str]:
    """The pages a run looks at before it makes anything: the parent page, and each other page this run would make a database under."""
    parent = checks.normalize_id(str(state.get("parent") or ""))
    if not parent:
        return None
    read, agents = store.get("parent-read"), state["here"].get(AGENTS)
    if read is None and not state["settings"] and agents and agents not in (store.get("looked") or []) and agents not in state["containers"].values():
        return ("Next: notion-fetch %s, the page « %s » this machine's binding names, which lists the \"%s\" page. Should Notion refuse it, go on with a "
                "fetch of %s, the parent page." % (workspace.dashed(agents), AGENTS, workspace.SETTINGS_TITLE, workspace.dashed(parent)))
    if read is None:
        return ("Next: notion-fetch %s, the parent page, so that the pack's databases a stopped build already made under it are "
                "adopted, not made twice." % workspace.dashed(parent))
    if read.get("not_a_page"):
        return _no_plain_page("the parent page", parent, read["not_a_page"], None if state["settings"] else ("beside it", "--parent <that page>"))
    meant = None if state["settings"] or state["here"] else _meant(
        parent, read.get("listed") or [], any(c["name"] in _pack_names(state["resolved"]) for c in read.get("children") or []),
        [_structure(state["binding"])] + (store.get("seen") or []))
    if meant:
        return ("The page --parent names, %s, is not the parent page of the workspace it is part of: that one is %s. The build stops here: nothing was made. "
                "Type the same command again with --parent %s. For a new workspace, --parent names an empty page." % (workspace.dashed(parent), workspace.dashed(meant), workspace.dashed(meant)))
    resolved = state["resolved"]
    # Packs 3.0.5: a container page the admin named (--container) is read too, its databases adopted as the parent's are.
    for container in workspace.containers(resolved):
        page = state["containers"].get(container["name"])
        if container.get("role") != "parent" and page and page != parent:
            read = store.get("container-read-" + container["name"])
            if read is None:
                return ("Next: notion-fetch %s, the container « %s », so that the pack's databases already under it are adopted, not made "
                        "twice. Should Notion refuse it, the build stops here, and the person names another page with --container." % (workspace.dashed(page), container["name"]))
            if read.get("not_a_page"):
                return _no_plain_page("the container « %s »" % container["name"], page, read["not_a_page"], ("beside the parent page", "--container \"%s=<that page>\"" % container["name"])
                                      if container["name"] in (state["plan"].get("containers") or {}) else None)
    for name, page in (state["plan"].get("places") or {}).items():
        read = store.get("container-read-" + name) if _place_read(state, name) else {}
        if read is None:
            return ("Next: notion-fetch %s, the page --place names for %s, so that one already under it is adopted, not made "
                    "twice." % (workspace.dashed(page), name))
        if read.get("not_a_page"):
            return _no_plain_page("the page --place names for %s" % name, page, read["not_a_page"], (
                "in that wiki or beside it" if read["not_a_page"] == "a wiki" else "where %s goes" % name, "--place \"%s=<that page>\"" % name))
    return None


def _place_read(state: dict, name: str) -> bool:
    """Whether the page --place names for a database is read: the settings page does not name that database, and a stopped run may have made it there."""
    return name not in state["ids"] or bool(state["ids"][name].get("new"))


def _adoption_step(state: dict, store: Store) -> Optional[str]:
    """The pack's databases a stopped run already made and no settings page knows (another machine's run, whose journal is not
    here): the parent page is fetched, and each other page this run would make one under; each child database that bears the exact name
    of one still to make is fetched, and it is adopted when its schema fits the pack (``_fit``), so that nothing is made twice, by a
    first build as by an upgrade. A database of that name whose schema does not fit, or two of one name, stop the run: nothing is
    renamed or deleted. With no settings page, ``_no_settings_page`` has said that they are a stopped build's."""
    if not checks.normalize_id(str(state.get("parent") or "")):
        return None
    step = _structure_reads(state, store)
    if step:
        return step
    resolved, children = state["resolved"], _adoption_children(state, store)
    listed = {c.get("database_id") for c in children}
    held = {n: checks.normalize_id(str(e.get("database_id") or "")) for n, e in state["ids"].items()}
    lost = [n for n, e in state["ids"].items() if e.get("new") and held[n] and held[n] not in listed and store.get("still-" + n) is None]
    if lost:
        return _lost(state, lost)
    unknown = [c["name"] for c in children if c["name"] in {*resolved["databases"], *_pack_names(resolved)} and c["database_id"] not in held.values()] if store.get("written-again") else []
    if unknown:
        return ("What %s says is older than the workspace, which holds what it does not know: %s. The build stops here: nothing was made or changed, and those databases stay "
                "as they are. The person types the same command on the machine /abrain:connect served last, or restores the \"%s\" page from Notion's trash and types it "
                "without --finish." % (store.get("written-again"), ", ".join(dict.fromkeys(unknown)), workspace.SETTINGS_TITLE))
    order = [n for n in workspace.build_order(resolved) if n not in state["ids"]] if state["settings"] else workspace.build_order(resolved)
    names = [c["name"] for c in children]
    twice = sorted({n for n in names if n in order and names.count(n) > 1})
    if twice and not state["settings"]:
        return ("The parent page and the containers hold two databases named %s, and no settings page says which is this workspace's. "
                "%s" % (" and ".join(twice), _ways(state, store)))
    if twice:
        return ("The parent page and the containers hold two databases named %s. The build stops here: nothing was made, renamed or deleted. "
                "%s" % (" and ".join(twice), _ANOTHER_NAME))
    home = workspace.parent_container(resolved)
    held = {workspace.container_of(resolved, n) for n in names if n in order}
    if not state["settings"] and home in held and "Hubs" not in held and workspace.containers(resolved) and not state["containers"].get("Hubs"):
        # The parent page holds the back office but no hub, and no settings page names it: the hubs were most likely moved into
        # « Hubs » beside it, and building them again would make them twice.
        return ("The parent page holds databases of the pack's back office (%s) but no hub, and no settings page names it: its hubs may sit "
                "in a « Hubs » page beside it. The build stops here: nothing was made. Search again for \"%s\", or type the command again "
                "with --container \"Hubs=<page>\" --container \"Agents=<page>\"." % (
                    ", ".join(n for n in names if workspace.container_of(resolved, n) == home), workspace.SETTINGS_TITLE))
    for child in children:
        name = child["name"]
        if name not in order or name in state["ids"]:
            continue
        judged = store.get("adopt-" + name)
        if judged is None:
            return ("Next: notion-fetch %s, the database \"%s\" under the parent page, so that its schema is checked before it is "
                    "adopted." % (workspace.dashed(child["database_id"]), name))
        if judged.get("misfit") and not state["settings"]:
            return ("The database \"%s\" on the pages of this structure bears the pack's name but not its schema, so no stopped build left it so: %s. %s" % (
                        name, "; ".join(judged["misfit"]), _ways(state, store)))
        if judged.get("misfit"):
            return ("The database \"%s\" under the parent page bears the pack's name but not its schema: %s. The build stops here: "
                    "nothing was made, renamed or deleted. %s" % (name, "; ".join(judged["misfit"]), _ANOTHER_NAME))
    return None


_ANOTHER_NAME = ("One that is not this workspace's (somebody's own, or left by an earlier attempt) takes another name in the app, its rows, links and views staying as "
                 "they are; then the same command is typed again.")


def _lost(state: dict, names: List[str]) -> str:
    """The stop on databases an earlier run made and no page read lists. In the trash, moved, closed to this person or gone cannot be told apart
    for sure, and each guess made one twice or used one in the trash: the person says."""
    text = ("An earlier run on this machine made %s, and no page this command reads lists %s any more: in Notion's trash, deleted, moved, closed to this account, or under a "
            "page the line no longer names. The build stops here: nothing was made or changed. The person takes %s out of the trash or puts %s back" % (
                (", ".join(names),) + ("it" if len(names) == 1 else "them",) * 3))
    if state["settings"]:
        return text + (", then types the same command again. Gone for good: they delete what this machine noted of the unfinished run (the folder %s), and the same "
                       "command makes a new one." % state["journal"].folder)
    return text + (", or names the page it is on now (--container, --place), then types the same command again. Or, when nobody has written in these databases "
                   "yet, they begin again elsewhere: the same command, --parent and --container naming other pages, empty ones.")


def _pack_names(resolved: dict) -> set:
    """Every name a database of this pack has or had, the closed ones among them."""
    return ({n for name in workspace.build_order(resolved) for n in [name] + list(resolved["databases"][name].get("formerly") or [])}
            | set(workspace.closed_databases(resolved)))


def _own_databases(state: dict) -> set:
    """The databases this machine's journal says a first build made here itself."""
    held = [state["journal"].get(k) or {} for k in state["journal"].keys("created-")]
    return {checks.normalize_id(str(e.get("database_id") or "")) for e in held if not e.get("adopted")} if state["journal"].get("base") is None else set()


def _last_known(state: dict, store: Store) -> Optional[Tuple[dict, str]]:
    """(the settings of this workspace, where they were read) when its page is not to be found: the page in the trash holds them whole, this
    machine's binding all but what ``workspace.settings_of`` says."""
    gone = store.get("in-trash")
    if gone:
        return gone["settings"], "the one in the trash"
    return (workspace.settings_of(state["binding"], state["resolved"]), "this machine's binding") if state["here"] else None


def _no_settings_page(run: dict, state: dict, store: Store, env: Optional[dict]) -> Optional[str]:
    """What a build does when no settings page was found, one rule: databases of the pack are a workspace in use and are left alone, until the
    person says that its page does not exist (--finish). It is then written again from what is known of it; with nothing known, the
    databases are a stopped first build's, if nobody has written a row in them. Those this machine's journal says it made need no word. None: go on."""
    names, here = _pack_names(state["resolved"]), state["here"]
    own = set() if here else _own_databases(state)
    held = [c for c in _adoption_children(state, store) if c["name"] in names or c["database_id"] in here.get("ids", [])]
    others = [c for c in held if c["database_id"] not in own]
    last = _last_known(state, store) if held else None
    if others and not state["plan"].get("finish") and (last or not own):
        return ("The page \"%s\" of this workspace was not found, by the search or on the pages read, and its pages hold databases of the pack: %s. %s" % (
            workspace.SETTINGS_TITLE, ", ".join(dict.fromkeys(c["name"] for c in held)), _ways(state, store)))
    if last and state["plan"].get("finish"):
        other = _not_this_run(state["plan"], state["connection"], last[0])
        if other:
            return checks._sentence(other)
        store.put("written-again", last[1])
        return "The \"%s\" page is written again from what %s says.%s\n%s" % (
            workspace.SETTINGS_TITLE, last[1], _take_settings(run, store, env, last[0], None), _next_step(run, store, env))
    for child in others:
        source = child.get("data_source_id")
        rows = store.get("rows-%s" % source)
        if rows is None and source:
            store.put("rows-asked", source)
            return ("Next: notion-query-data-sources through %s with data %s, so that a database somebody has written in is never taken for a stopped build's." % (
                state["connection"], json.dumps({"mode": "rows", "data_source_url": "collection://%s" % workspace.dashed(source), "limit": 3})))
        if rows or not source:
            return "No first build left this workspace so: %s holds %s. %s" % (child["name"], rows or "what cannot be read", _ways(state, store, True))
    if not store.get("pages-taken"):
        store.put("pages-taken", True)
        _pages_found(state, [tuple(p) for p in store.get("parent-read").get("pages") or []], [c["name"] for c in held])
    if state["binding"] and not session.guard_off(env):
        there = checks.normalize_id(str(state["binding"].get("parent_page_id") or ""))
        return ("This machine's connection %s is bound to the workspace under %s, and nothing of it is under the page --parent names. The build stops here: nothing was "
                "made, since the guard would refuse the first row of a new workspace the binding does not know. For that new workspace, the person takes "
                "the binding file out of its folder (%s), types the same command again, then /abrain:connect; put back, the file serves the other one again%s." % (
                    state["connection"], workspace.dashed(there) if there else "another page", session.binding_folder(env) / ("%s.json" % state["connection"]),
                    ". To upgrade that one, --parent %s" % workspace.dashed(there) if there and there != checks.normalize_id(str(state["parent"])) else ""))
    return None


_FINISH_AGAIN = " Gone for good, or not wanted back: the same command typed again with --finish writes that page again from what %s says."


def _ways(state: dict, store: Store, worked: bool = False) -> str:
    """The stop on databases of the pack with no settings page, and what the person does. Never to rename, move or set one aside: they may be a
    workspace in use. ``worked``: somebody has written in them, so --finish was refused."""
    gone, last = store.get("in-trash"), _last_known(state, store)
    text = "The build stops here: nothing was made or changed, and those databases stay as they are. "
    text += ("That page is in Notion's trash (%s): once a person has restored it there, the same command is typed again." % workspace.dashed(gone["page_id"]) if gone else
             "The person looks for the \"%s\" page in the app, in « %s », under the parent page, and in Notion's trash, where they restore it; they give its address, "
             "and a notion-fetch of it goes on from here." % (workspace.SETTINGS_TITLE, AGENTS))
    if last:
        return text + _FINISH_AGAIN % last[1]
    if worked:
        return text + " Gone for good: the same command typed with --finish on a machine that /abrain:connect bound to this workspace writes it again."
    return text + ("" if state["plan"].get("finish") else " When a first build stopped before it wrote that page, they type the same command again with --finish.") + (
        " For a new workspace, --parent and --container name pages that hold no database of these names.")


def _rows_seen(state: dict, store: Store, tool_input: dict, response: Any) -> str:
    """The answer to the query of ``_no_settings_page``: a row a first build does not write itself, or none. "" for another query, and for an
    answer that lists no result: never read as an empty database."""
    source = session._query_source(tool_input)[0]
    listed = (notionread._top_result(response) or {}).get("results")
    if not source or source != store.get("rows-asked") or store.get("rows-%s" % source) is not None or not isinstance(listed, list):
        return ""
    child = next((c for c in _adoption_children(state, store) if c.get("data_source_id") == source), {})
    catch, db = state["resolved"].get("catch_all") or {}, state["resolved"]["databases"].get(child.get("name")) or {}
    rows = notionread.parse_rows(response)[0]
    titles = [str(checks.plain_text(checks._first(props.get(db.get("title")))) or "").strip() for _page, props in rows] + [""] * (len(listed) - len(rows))
    found = ["« %s »" % t if t else "a row with no title" for t in titles if not (child.get("name") == catch.get("database") and t == catch.get("row"))]
    store.put("rows-%s" % source, found[0] if found else "")
    return "Recorded: %s holds %s." % (child.get("name"), found[0] if found else "no row of anybody's")


def _no_plain_page(what: str, page: str, found: str, named: Optional[Tuple[str, str]]) -> str:
    """The stop on a page the databases would go under and that is itself a wiki, or a database. Its fetch lists no child database, and Notion
    refuses a page made directly under a wiki (« object_not_found », seen with ``notion-create-pages``); a database there was not tried.
    ``named``: (where the person makes a plain page, the argument that names it), None for a page the settings page records."""
    return "The run stops here, before its first write: nothing was made. %s (%s) is %s, and a database is made under a plain page. %s, then type the command again%s." % (
        what[0].upper() + what[1:], workspace.dashed(page), found,
        "In the app, make a page %s" % named[0] if named else "In the app, undo the wiki (••• › More › Undo wiki)" if found == "a wiki" else "Put a page there again",
        " with %s" % named[1] if named else "")


def _adoption_children(state: dict, store: Store) -> List[dict]:
    """The child databases the adoption step read: the parent page's, then each container's (packs 3.0.5), each with the page
    it was listed under (``under``)."""
    out = [dict(c, under=checks.normalize_id(str(state.get("parent") or ""))) for c in (store.get("parent-read") or {}).get("children") or []]
    for container in workspace.containers(state["resolved"]):
        read = store.get("container-read-" + container["name"]) or {}
        out += [dict(c, under=read.get("page_id")) for c in read.get("children") or []]
    for name in state["plan"].get("places") or {}:  # there, only the database placed there is this run's
        read = store.get("container-read-" + name) or {}
        out += [dict(c, under=read.get("page_id")) for c in read.get("children") or [] if c.get("name") == name]
    return out


_MISFIT = ("title", "type", "undeclared", "relation-target", "options-extra")


def _fit(state: dict, name: str, schema: Optional[dict]) -> List[str]:
    """Why a live database cannot be adopted as the pack's ``name``: empty when its schema fits,
    which allows missing properties (a stopped build made its own columns, not every relation)."""
    if not schema:
        return ["its schema could not be read"]
    db = state["resolved"]["databases"][name]
    findings = workspace.diff_database(db, schema, state["ids"], state["pages"])
    return [f["detail"] for f in findings if f["kind"] in _MISFIT]


def _pages_step(state: dict, store: Store, env: Optional[dict]) -> str:
    resolved, plan, conn = state["resolved"], state["plan"], state["connection"]
    wanted = _pages_wanted(state)
    for name in wanted:
        if not (state["pages"].get(name) or {}).get("page_id"):
            if not state["parent"]:
                return "The %s page needs a parent page: run the command again with --parent <page>." % name
            icon = (resolved["pages"].get(name) or {}).get("icon")
            if name == "readme":
                return ("Next: notion-create-pages through %s, with \"allow_async\": false, under the parent page_id %s, one page with the title \"%s\", "
                        "the icon \"%s\" and the content \"How this workspace is used, written and kept by its admin. The plugin's documentation: https://github.com/alexbouchez/abrain\"" % (
                            conn, state["parent"], workspace.README_TITLE, icon))
            if name == "wiki":
                return ("Next: notion-create-pages through %s, with \"allow_async\": false, under the parent page_id %s, one page with the title \"%s\" "
                        "and the icon \"%s\": the wiki. Turning it into a wiki is a person's act in the app (\"Turn into wiki\"); /abrain:module wiki on "
                        "then records its data source." % (conn, state["parent"], _wiki_title(state), icon))
    wiki = state["pages"].get("wiki") or {}
    if "wiki" in wanted and wiki.get("page_id") and not wiki.get("data_source_id") and not store.get("wiki-read"):
        return "Next: notion-fetch %s, the wiki page, to record its data source once it is a wiki." % wiki["page_id"]
    columns = None if plan.get("skip_schema") else _wiki_columns_step(state, store)
    if columns:
        return columns
    catch = resolved.get("catch_all") or {}
    if catch and not (state["catch"] or {}).get("page_id"):
        ds = (state["ids"].get(catch["database"]) or {}).get("data_source_id")
        if (state["ids"].get(catch["database"]) or {}).get("adopted") and store.get("catch-read") is None:
            return "Next: notion-query-data-sources through %s with data %s, so that the catch-all row a stopped build already made is taken, not made twice." % (
                conn, json.dumps(_catch_query(resolved, ds), ensure_ascii=False))
        props = {resolved["databases"][catch["database"]]["title"]: catch["row"], "Kind": catch.get("kind"), "Status": "Active",
                 "date:Last reviewed:start": workspace.today(), "date:Last reviewed:is_datetime": 0, checks.WRITTEN_BY: "Agent"}
        if resolved["levels"].get("access_property"):
            _name, group_id = _group(state)
            props["Access"] = [checks.group_value(group_id) if group_id else checks.person_value((state["self"] or {}).get("user_id"))]
        return "Next: notion-create-pages through %s, with \"allow_async\": false, under the data_source_id %s, one row, the catch-all, with the icon \"%s\" and the properties %s." % (
            conn, ds, checks.row_icon(resolved, catch["database"], catch["row"]), json.dumps(props, ensure_ascii=False))
    icons = _icons_step(state, store, env)
    if icons:
        return icons
    callout = _callout_step(state)
    if callout:
        return callout
    settings = _settings_for(state)
    problems = workspace.settings_problems(settings, _packs())
    icon = (resolved["pages"].get("settings") or {}).get("icon")
    if state["settings_page"]:
        how = "notion-update-page through %s on the page %s, command replace_content, with \"allow_async\": false and the icon \"%s\", with new_str" % (
            conn, state["settings_page"], icon)
    else:
        agents = next((c["name"] for c in workspace.containers(resolved) if c["name"] == "Agents"), None)
        under = ("the page_id %s, the container « %s »" % (state["containers"][agents], agents) if agents and state["containers"].get(agents)
                 else "the parent page_id %s" % state["parent"])  # packs 3.0.5: the settings page sits in Agents
        how = "notion-create-pages through %s, with \"allow_async\": false, under %s, one page with the title \"%s\", the icon \"%s\" and the content" % (
            conn, under, workspace.SETTINGS_TITLE, icon)
    store.put("settings-pending", settings)
    text = "Next: %s:\n%s" % (how, workspace.settings_markdown(settings))
    if problems:
        text += "\nThe settings are incomplete: %s." % "; ".join(problems)
    return text


def _catch_query(resolved: dict, source: Any) -> dict:
    """The rows whose title holds the catch-all's: the hook takes the one whose title it is."""
    catch = resolved["catch_all"]
    title = resolved["databases"][catch["database"]]["title"]
    return {"mode": "rows", "data_source_url": "collection://%s" % workspace.dashed(source), "limit": 100, "filter_properties": [title], "filter": {
        "type": "group", "operator": "and", "filters": [{"type": "property", "property": title, "propertyType": "title", "operator": "string_contains",
                                                         "value": {"type": "exact", "value": catch["row"]}}]}}


def _catch_found(state: dict, store: Store, tool_input: dict, response: Any) -> str:
    """The answer to ``_catch_query``: the row taken as this structure's, or none, which the build then makes."""
    catch, resolved = state["resolved"].get("catch_all") or {}, state["resolved"]
    source = checks.normalize_id(str((state["ids"].get(catch.get("database")) or {}).get("data_source_id") or ""))
    if not source or session._query_source(tool_input)[0] != source or (state["catch"] or {}).get("page_id"):
        return ""
    title = resolved["databases"][catch["database"]]["title"]
    found = [p for p, props in notionread.parse_rows(response)[0] if str(checks.plain_text(checks._first(props.get(title))) or "").strip() == catch["row"]]
    store.put("catch-read", True)
    if not found:
        return "Recorded: no row %s in %s yet." % (catch["row"], catch["database"])
    state["journal"].put("page-catch", {"page_id": found[0]})
    return "Recorded: the catch-all row %s, made by a stopped build, %s." % (catch["row"], found[0])


def _pages_found(state: dict, listed: List[Tuple[str, str]], named: List[str]) -> str:
    """The README and the wiki page a stopped build left under the parent page, taken by their titles when that page also holds databases of the
    pack: without them, a page of that name is somebody's own."""
    if not named:
        return ""
    said = []
    for name, title in (("readme", workspace.README_TITLE), ("wiki", _wiki_title(state))):
        held = [i for t, i in listed if t == title]
        if name in _pages_wanted(state) and not (state["pages"].get(name) or {}).get("page_id") and len(held) == 1:
            state["journal"].put("page-" + name, {"page_id": held[0]})
            state["pages"][name] = {"page_id": held[0]}
            said.append("the %s page %s" % ("README" if name == "readme" else name, workspace.dashed(held[0])))
    return " Taken as a stopped build made %s: %s." % ("it" if len(said) == 1 else "them", ", ".join(said)) if said else ""


def _recorded_wikis(state: dict) -> List[Tuple[str, str]]:
    """(wiki, data source) of each wiki the settings page records; one the pack ties to a page (the company's main wiki) is there."""
    found = [(w["name"], (state["pages"].get(w["page"]) or {}).get("data_source_id")) for w in workspace.pack_wikis(state["resolved"]) if w.get("page")]
    found += [(n, e.get("data_source_id")) for n, e in state["wikis"].items()]
    out: Dict[str, str] = {}
    for name, source in found:
        source = checks.normalize_id(str(source or ""))
        if source and source not in out.values():
            out[name] = source
    return list(out.items())


def _wikis_due(state: dict) -> List[Tuple[str, str]]:
    """The wikis whose properties this run settles (``workspace.wiki_columns``): every recorded one in a build; in another run, those no
    earlier run settled."""
    wikis = {w["name"]: w for w in workspace.pack_wikis(state["resolved"])}
    built = checks._version(state["settings"].get("pack_version"))
    settled = {checks.normalize_id(str(e.get("data_source_id") or "")) for key in ("wikis", "pages") for e in (state["settings"].get(key) or {}).values()
               if isinstance(e, dict)}
    out = []
    for name, source in _recorded_wikis(state):
        if (state["wikis"].get(name) or {}).get(workspace.ASIDE):
            continue
        added = [checks._version(p["since"]) for p in ((wikis.get(name) or {}).get("properties") or {}).values() if p.get("since")]
        if added and not (state["plan"]["kind"] != "build" and source in settled and built and built >= max(added)):
            out.append((name, source))
    return out


def _wikis_step(state: dict, store: Store) -> Optional[str]:
    """Each wiki read and judged before the first write. One that cannot take a property of the pack stops the run. So does one that sits
    outside the parent page and the containers and that this command does not name, when it lacks some: --parent says where the structure
    is, and a person says for each wiki elsewhere whether it is completed or left. The company's main wiki is the page the build made."""
    plan = state["plan"]
    main = checks.normalize_id(str((state["pages"].get("wiki") or {}).get("page_id") or ""))
    for name, page in (plan.get("wikis") or {}).items():
        if main and page == main:
            return ("The run stops here, before its first write: nothing was changed. --wiki names for %s the page of the main wiki (%s), and each wiki is a page "
                    "of its own. The same command is typed again with %s's own page, or without it." % (name, workspace.dashed(page), name))
        if store.get("wikiread-" + name) is None:
            return ("Next: notion-fetch %s, the wiki %s that --wiki names, so that the settings page records its data source (a page not "
                    "turned into a wiki yet is recorded as a page)." % (workspace.dashed(page), name))
    wiki = state["pages"].get("wiki") or {}
    if "wiki" in _pages_wanted(state) and wiki.get("page_id") and not wiki.get("data_source_id") and not store.get("wiki-read"):
        return "Next: notion-fetch %s, the wiki page, to record its data source once it is a wiki." % wiki["page_id"]
    due, pages = _wikis_due(state), {n: e.get("page_id") for n, e in state["wikis"].items()}
    tied = {w["name"] for w in workspace.pack_wikis(state["resolved"]) if w.get("page")}
    pages.update({n: wiki.get("page_id") for n in tied})
    unread = [(n, s) for n, s in due if store.get("wikischema-" + s) is None]
    if unread:
        name, source = unread[0]
        return "Next: notion-fetch %s, the wiki %s, for its place and its properties: the pack gives some to every wiki." % (
            workspace.dashed(pages.get(name)) or "collection://%s" % workspace.dashed(source), name)
    # A database still to make counts as known: the property that points at it is added once it is there.
    ids = dict({n: {"data_source_id": "0" * 31 + "1"} for n in workspace.build_order(state["resolved"])}, **state["ids"])
    inside = {checks.normalize_id(str(i or "")) for i in [state["parent"], *state["containers"].values()]} - {None}
    stopped, outside = [], []
    for name, source in due:
        statements, blocked = workspace.wiki_columns(state["resolved"], name, store.get("wikischema-" + source), ids)
        if blocked:
            stopped.append((name, blocked))
        elif statements and name not in tied and name not in (plan.get("wikis") or {}) and not inside & set(store.get("wikiplace-" + source) or []):
            outside.append((name, [_column_of(s) for s in statements]))
    if not stopped and not outside:
        return None
    where = lambda n: "%s (%s)" % (n, workspace.dashed(pages.get(n)) or "its page is not recorded")  # noqa: E731
    said = ["The run stops here, before its first write: nothing was changed."]
    for name, why in stopped:
        said.append("The wiki %s cannot take a property of the pack: %s: a person renames that property in the app%s." % (
            where(name), "; ".join(why), "" if name in tied else ', or leaves the wiki as it is with --wiki "%s=none"' % name))
    for name, columns in outside:
        said.append("The wiki %s sits outside the page --parent names, and lacks %s, which the pack gives every wiki: the person says whether it is "
                    "completed (these properties are added, no page of it changes), with --wiki \"%s=%s\", or left as it is, with --wiki \"%s=none\"." % (
                        where(name), ", ".join(columns), name, workspace.dashed(pages.get(name)) or "<its page>", name))
    said.append("Then the same command is typed again, with what was chosen for each%s." % (
        "; « none » leaves a wiki aside: nothing is written in it, no list asks for it again, and the pages people wrote there stay theirs" if outside or any(n not in tied for n, _w in stopped) else ""))
    return " ".join(said)


def _column_of(statement: str) -> str:
    """The property a statement adds, or the one whose values it completes."""
    match = re.search(r'(ADD|ALTER) COLUMN\s+"((?:[^"]|"")+)"', statement)
    return ("" if match.group(1) == "ADD" else "values of ") + match.group(2).replace('""', '"') if match else statement


def _wiki_columns_step(state: dict, store: Store) -> Optional[str]:
    """The properties a pack adds to the wikis a workspace already has (``workspace.wiki_columns``), once every database is there and
    before the settings page names that pack: from then on the guard counts on them. ``_wikis_step`` judged them before the first write.
    The other statements of a wiki are a person's."""
    for name, source in _wikis_due(state):
        live = store.get("wikischema-" + source)
        if live is None:  # a page this run itself found to be a wiki
            return ("Next: notion-fetch collection://%s, the data source of the wiki %s, for its properties: this pack adds some to every wiki." % (
                workspace.dashed(source), name))
        statements, blocked = workspace.wiki_columns(state["resolved"], name, live, state["ids"])
        if blocked:
            return ("The wiki %s cannot take a property of the pack: %s. The build stops here, and the settings page keeps its earlier pack: "
                    "a person renames that property in the app, then the command is typed again." % (name, "; ".join(blocked)))
        left = [s for s in statements if _statement_key(s) not in (store.get("wikisent-" + source) or [])]
        if left:
            return "Next: notion-update-data-source through %s on the wiki %s (data_source_id collection://%s) with the statements:\n%s" % (
                state["connection"], name, workspace.dashed(source), "; ".join(left))
    return None


def _wiki_schema_seen(store: Store, source: Optional[str], response: Any) -> Optional[dict]:
    """Keep the live properties of a wiki, which a fetch of its page shows as well as one of its data source."""
    schema = notionread.parse_schema(response) if source else None
    if not schema or schema.get("data_source_id") != source:
        return None
    store.put("wikischema-" + source, schema)
    database = notionread.parse_database(response)
    if database:  # its own page's fetch, which says where it sits
        store.put("wikiplace-" + source, database.get("above") or [])
    return schema


def _recorded_wiki_read(run, store, env, response, database) -> Optional[str]:
    """The note on a fetch of a wiki the settings page records, by its own page, or None when it is not one."""
    state = _plan_state(run, store, env)
    found = next((w for s in (database or {}).get("data_source_ids") or [] for w in [_wiki_of_source(state, s)] if w), None)
    if not found:  # the page the settings page records, since turned back into a page, or into a wiki anew
        page = (database or {}).get("database_id") or (notionread.page_tag(response) or {}).get("page_id")
        name = next((n for n, e in state["wikis"].items() if page and e.get("data_source_id") and checks.normalize_id(str(e.get("page_id") or "")) == page), None)
        if not name:
            return None
        source = _wiki_source(response, database)
        _wiki_schema_seen(store, checks.normalize_id(str(source or "")), response)
        store.put("wikiread-" + name, {"name": name, "page_id": page, "data_source_id": source})
        return "Recorded: the wiki %s %s." % (name, "has another data source now, collection://%s" % source if source else
                                              "is a page again, no longer a wiki: it is recorded as one, until « Turn into wiki » in the app and --wiki")
    if not _wiki_schema_seen(store, found[1], response):
        raise _Stop("the properties of the wiki %s could not be read from this fetch: the run stops here, before its first write; report it." % found[0])
    return "Recorded: the place and the properties of the wiki %s." % found[0]


def _wiki_of_source(state: dict, source: Any) -> Optional[Tuple[str, str]]:
    ident = checks.normalize_id(str(source or ""))
    return next(((n, s) for n, s in _recorded_wikis(state) if s == ident), None) if ident else None


def _settings_done(store: Store, state: dict) -> None:
    """The settings page now holds every id: what the closing note says is kept, and the journal is emptied."""
    store.put("left", _left(state, store))
    store.put("settings-written", True)
    state["journal"].clear()


def _left(state: dict, store: Store) -> dict:
    """What a run that ends leaves to a person, read from its journal and from the databases it fetched."""
    resolved, book, order = state["resolved"], state["journal"], workspace.build_order(state["resolved"])
    built = [n for n in order if state["ids"].get(n, {}).get("new")]
    gained: Dict[str, List[str]] = {}
    for name in [n for n in order if n not in built]:
        sent = [k[len("column:"):] for k in _altered(book, name)[1] if k.startswith("column:")]
        made = [p for p, _s in _computed_for(state, store, name) if book.get("computed-%s-%s" % (name, p))]
        if sent or made:
            gained[name] = sent + made
    added = {n: held for n in order for held in [book.get("viewsadded-" + n)] if isinstance(held, list)}
    version = str(state["settings"].get("pack_version") or "")
    changed = built or gained or added or book.keys("renamed-") or store.keys("wikisent-") or version != str(resolved.get("version"))
    run = "more" if state["plan"]["kind"] != "build" else "first" if not state["settings"] else "more" if changed else "same"
    live = {n: (_live_schema(state, store, n) or {}).get("properties") or {} for n in order if n in state["ids"]}
    conflicts = ["%s, on %s" % (f["detail"], n) for n, props in live.items() if props and n not in built
                 for f in workspace.diff_database(resolved["databases"][n], {"properties": props}, state["ids"], state["pages"]) if f["kind"] in ("type", "relation-target")]
    archive = [v for v in book.get("viewbodies-" + TIMELINE) or [] if v.get("name") == "Timeline"]
    icons = {n: book.get("dbicon-" + n) for n in order}
    unplaced = _unplaced(resolved, [n for n in order if n not in state["ids"]], state["plan"].get("places"))
    return {"run": run, "built": built, "gained": gained, "views_added": added, "conflicts": conflicts,
            "there": {n: list(p) for n, p in live.items()}, "types": {n: [s.get("type") for s in p.values()] for n, p in live.items()},
            "views_missing": _views_left(state), "templates": pagetemplates.left(state, whole=run == "same"), "labels": labels.left(state),
            "refused": _computed_refused(state), "icons": _icons_left(state), "unplaced": unplaced,
            "bare": [n for n in order if n not in unplaced and not checks.same_icon((icons[n] or {}).get("icon"), resolved["databases"][n].get("icon"))],
            "timeline_filtered": any((v.get("body") or {}).get(k) for v in archive for k in ("advancedFilter", "simpleFilters"))}


def _computed_refused(state: dict) -> List[str]:
    """The formulas and rollups Notion refused in this run, with their statement and reason."""
    out = []
    for key in state["journal"].keys("computed-"):
        held = state["journal"].get(key) or {}
        if held.get("refused"):
            out.append("%s: `%s` (%s)" % (held.get("property"), held.get("statement"), held["refused"]))
    return out


def _closing(state: dict, problems: List[str], facts: dict) -> str:
    text = "Each person's /abrain:connect now reads it; the admin's own first."
    problems = [p for p in problems if p not in {"no data source id for %s" % n for n in facts.get("unplaced") or []}]  # said with its page to make below
    lacking = [n for n in state["resolved"]["databases"] if state["plan"].get("skip_schema") and "no data source id for %s" % n in problems]
    if lacking:  # a module turned off builds nothing: only the build adds what a later pack brings
        problems = [p for p in problems if p not in {"no data source id for %s" % n for n in lacking}]
        text += " Not in this workspace yet: %s, which the admin's /abrain:build-workspace adds." % ", ".join(lacking)
    if problems:
        text += " Still incomplete: %s; the command run again completes it." % "; ".join(problems)
    if state["trashed"]:
        text += " Taken off the settings page, being in Notion's trash: %s." % ", ".join(state["trashed"])
    acts, run = _admin_acts(state, facts), facts.get("run")
    if acts:
        text += "%s\n%s." % ({"same": " Nothing was left to add. What a person sets in this workspace, whole, in this order (skip what is done; what can be seen "
                                      "to be done is left out):", "first": " Left to the admin in the app, in this order:"}.get(
                                          run, " Left to the admin in the app by what this run added, in this order:"), ";\n".join(acts))
    if run == "more" and state["plan"]["kind"] == "build":
        text += "\nThis list can be asked for again, with the rest of what a person sets in the workspace: the same line typed again gives it whole."
    return text


def _tool_plan(run, store, env, connection, tool, tool_input, response, bindings) -> str:
    if connection != (run.get("plan") or {}).get("connection") or not run["apply"]:
        return ""
    asked = store.get("asked") or ""
    note = _plan_answer(run, store, env, connection, tool, tool_input, response)
    return _stuck(run, asked, tool, tool_input, note) or note


def _plan_answer(run, store, env, connection, tool, tool_input, response) -> str:
    """The note on a call's result: what the plan recorded of it, then its next call."""
    plan = run["plan"]
    resolved = workspace.resolved_pack(plan["pack"], plan["modules"], _packs())
    note = ""
    if tool == "notion-get-self":
        me = notionread.parse_self(response)
        if not me:
            return ""
        store.put("self", me)
        note = "Recorded: the workspace %s and its owner for these settings, %s." % (me.get("workspace_name"), me.get("user_name") or me["user_id"])
    elif tool == "notion-get-groups":
        store.put("groups", notionread.parse_groups(response))
        state = _plan_state(run, store, env)
        name, group_id = _group(state)
        note = "Recorded: the company group %s (%s)." % (name, group_id) if group_id else (
            "No group is named \"%s\": the settings are written without the company group, and the build run again once it exists in the app adds it." % name)
    elif tool == "notion-search":
        under = checks.normalize_id(str(plan.get("parent") or "")) if plan.get("kind") == "build" else None
        hits, found = _settings_hits(response)
        if under:
            # A search of the whole workspace also finds the settings page of another structure: each one found is fetched,
            # and only the one whose settings name --parent as their parent page is completed (``_other_structure``), so that a settings page in « Agents », beside the parent page, is found.
            if checks.normalize_id(str(tool_input.get("page_url") or "")):
                return ("abrain %s: this search was narrowed to a page, and the settings page may sit beside the parent page (in « Agents »), "
                        "so its results are not read. Next: notion-search through %s for \"%s\" with no page_url." % (
                            run["command"], connection, workspace.SETTINGS_TITLE))
            store.put("search", {"page_id": hits[0] if hits else None, "found": found, "candidates": hits, "tried": []})  # unreadable: fails closed
            note = "Recorded: %s." % ("%d page(s) titled \"%s\", each fetched until one names --parent as its parent page" % (len(hits), workspace.SETTINGS_TITLE)
                                      if hits else "an \"%s\" page among the results" % workspace.SETTINGS_TITLE if found else
                                      "no \"%s\" page among the results, which may miss one: the pages of the structure say whether it is new" % workspace.SETTINGS_TITLE)
        elif len(hits) > 1:
            store.put("search", {"page_id": None, "found": True, "several": len(hits)})
            return "abrain %s: Recorded: %d pages titled \"%s\".\n%s" % (run["command"], len(hits), workspace.SETTINGS_TITLE, _next_step(run, store, env))
        else:
            page = hits[0] if hits else None
            store.put("search", {"page_id": page, "found": found})
            note = "Recorded: %s." % ("an \"%s\" page, %s" % (workspace.SETTINGS_TITLE, page) if page else
                                      "an \"%s\" page among the results" % workspace.SETTINGS_TITLE if found else
                                      "no \"%s\" page: the workspace is built from nothing" % workspace.SETTINGS_TITLE)
    elif tool == "notion-fetch" and str(tool_input.get("id") or "").strip().startswith("collection://") and _wiki_of_source(
            _plan_state(run, store, env), tool_input["id"]):
        name, source = _wiki_of_source(_plan_state(run, store, env), tool_input["id"])
        if not _wiki_schema_seen(store, source, response):
            return "abrain %s: the properties of the wiki %s could not be read from this fetch: the build stops here, report it." % (run["command"], name)
        note = "Recorded: the properties of the wiki %s." % name
    elif tool == "notion-fetch":
        settings = notionread.parse_settings(response)
        database = None if settings else notionread.parse_database(response)
        try:
            wiki_note = None if settings else (_wiki_read(run, store, env, response, database) or _wikis_read(run, store, env, response, database)
                                               or _recorded_wiki_read(run, store, env, response, database))
        except _Stop as stop:
            return "abrain %s: %s" % (run["command"], stop)
        # One page may be asked for more than once (a wiki --wiki names that --place names too, a container, the parent page): its fetch answers for each.
        listed_note = None if settings or database else _settings_beside(run, store, env, response)
        parent_note = None if settings else _parent_read(run, store, env, response, database)
        icon_note = None if settings else _icon_fetch(run, store, env, response, database, new=bool(wiki_note or parent_note))
        if wiki_note or parent_note or icon_note or listed_note:
            note = "\n".join(n for n in (wiki_note, parent_note, icon_note, listed_note) if n)
        elif settings and plan.get("kind") == "build" and (_other_structure(plan, settings) or _in_the_trash(response)):
            page, left = notionread.fetched_page_id(response), _passed_over(store, response)
            theirs = checks.normalize_id(str(settings.get("parent_page_id") or ""))
            if _other_structure(plan, settings):
                store.put("seen", (store.get("seen") or []) + ([_structure(settings)] if theirs else []))
                note = ("this \"%s\" page %s, not the page --parent names: it is left alone and nothing of it is read" % (
                    workspace.SETTINGS_TITLE, "belongs to a structure built under another page (%s)" % workspace.dashed(theirs) if theirs else "names no parent page"))
            else:
                store.put("in-trash", {"page_id": page, "settings": settings})
                note = "this \"%s\" page is this workspace's, and it is in Notion's trash" % workspace.SETTINGS_TITLE
            note += "" if left else "; the search found no other one, and may miss one: the pages of the structure say whether it is new"
        elif settings and _not_this_run(plan, connection, settings):
            return "abrain %s: %s" % (run["command"], _not_this_run(plan, connection, settings))
        elif settings:
            note = "Recorded: the present settings, %d databases.%s" % (len(settings.get("databases") or {}), _take_settings(
                run, store, env, settings, notionread.fetched_page_id(response)))
        elif not store.get("settings") and not database and (_titled_settings(response) or (store.get("search") is None and notionread.fetched_page_id(response)
                                                                                     and notionread.fetched_page_id(response) == _plan_state(run, store, env)["here"].get("settings"))):
            page = notionread.fetched_page_id(response)
            _passed_over(store, response)
            if store.get("search") is not None:
                store.put("search", dict(store.get("search"), unread=list(store.get("search").get("unread") or []) + [page]))
            note = "the page \"%s\" %s holds no settings that can be read" % (workspace.SETTINGS_TITLE, workspace.dashed(page))
        elif database:
            state = _plan_state(run, store, env)
            beyond = next((n for n, i in workspace.beyond_pack(state["settings"].get("databases"), resolved).items() if i == database["database_id"]), None)
            if beyond:
                store.put("beyond-" + beyond, {"deleted": bool(database.get("deleted"))})
                return "abrain %s: Recorded: %s %s.\n%s" % (run["command"], beyond, "is in Notion's trash and leaves the settings page" if database.get("deleted")
                                                           else "is not in the trash and stays listed", _next_step(run, store, env))
            for name, entry in state["ids"].items():
                if checks.normalize_id(str(entry.get("database_id") or "")) == database["database_id"]:
                    note = _record_views(state, name, entry, database)
                    break
            if not note:
                note = _adopt(run, store, env, state, database, notionread.parse_schema(response))
            if not note:
                return ""
        else:
            schema = notionread.parse_schema(response)
            state = _plan_state(run, store, env)
            if schema and schema.get("data_source_id"):
                for name, entry in state["ids"].items():
                    if checks.normalize_id(str(entry.get("data_source_id") or "")) == schema["data_source_id"]:
                        store.put("schema-" + name, schema)
                        labels.seen(state, name, schema)
                        note = "Recorded: the live schema of %s." % name
                        break
            if not note:
                return ""
    elif tool == "notion-query-data-sources":
        state = _plan_state(run, store, env)
        note = _rows_seen(state, store, tool_input, response) or _catch_found(state, store, tool_input, response)
        if not note:
            return ""
    elif tool == "notion-create-database":
        created = notionread.parse_created_database(response)
        title = str(tool_input.get("title") or "").strip()
        name = next((n for n in resolved["databases"] if n.lower() == title.lower()), None)
        if not name:
            return "abrain: this database's title matches no database of the %s pack, so its ids are not recorded for the plan." % plan["pack"]
        if not created or not created.get("database_id"):
            return ("abrain %s: the result of notion-create-database names no database and data source in the form read on 03-12-2026, so %s "
                    "is not recorded yet. Do not create it again: notion-fetch the database this call made (its address is in the call's "
                    "result), and the hook records it." % (run["command"], name))
        _plan_journal(run, env).put("created-" + name, dict(created, name=name))
        store.put("still-" + name, True)  # this run's own: the pages read before it do not list it
        note = "Recorded: %s, data source collection://%s." % (name, created["data_source_id"])
    elif tool == "notion-update-data-source":
        state = _plan_state(run, store, env)
        target = checks.normalize_id(str(tool_input.get("data_source_id") or ""))
        name = next((n for n, e in state["ids"].items() if checks.normalize_id(str(e.get("data_source_id") or "")) == target), None)
        wiki = None if name else _wiki_of_source(state, target)
        if wiki and tool_input.get("statements"):
            sent = {_statement_key(s) for s in _split_statements(tool_input["statements"])}
            store.put("wikisent-" + wiki[1], sorted(sent | set(store.get("wikisent-" + wiki[1]) or [])))
            return "abrain %s: Recorded: the statements on the wiki %s.\n%s" % (run["command"], wiki[0], _next_step(run, store, env))
        if not name:
            return ""
        told = _listed_told(run, store, env, labels.answered(state, tool_input))
        if told:
            return told
        if tool_input.get("title") and not tool_input.get("statements"):
            if str(tool_input["title"]).strip() == name and state["ids"][name].get("formerly"):
                state["journal"].put("renamed-" + name, {"from": state["ids"][name]["formerly"]})
                return "abrain %s: Recorded: %s is now titled %s.\n%s" % (run["command"], state["ids"][name]["formerly"], name, _next_step(run, store, env))
            return ""
        computed = _computed_sent(state, name, tool_input)
        for prop, statement in computed:
            state["journal"].put("computed-%s-%s" % (name, prop), {"property": "%s.%s" % (name, prop), "statement": statement, "made": True})
        if computed and len(computed) == len(_add_columns(tool_input)):
            note = "Recorded: %s on %s, made by statement." % (", ".join(p for p, _s in computed), name)
        else:
            _done, sent = _altered(state["journal"], name)
            sent |= {_statement_key(s) for s in _split_statements(tool_input.get("statements"))}
            statements, _waiting = _statements_for(state, store, name, env)
            left = [s for s in statements if _statement_key(s) not in sent]
            state["journal"].put("altered-" + name, {"sent": sorted(sent), "done": not left})
            note = "Recorded: the statements on %s%s." % (name, (", %d of its statements still to send" % len(left)) if left else "")
    elif tool in ("notion-create-view", "notion-update-view"):
        return _view_answer(run, store, env, tool, tool_input, response)
    elif tool in ("notion-create-pages", "notion-update-page"):
        if notionread.is_async_task(tool_input, response):
            return ("abrain %s: this %s ran in the background (\"allow_async\": true): its result names a task, not the page, so the "
                    "plan records nothing and stops here. Do not make the call again: the page would be made twice. Once "
                    "notion-get-async-task reports it succeeded, report the page and this stop; the command run again then "
                    "names what is still missing, and the admin removes any page made twice." % (run["command"], tool))
        state = _plan_state(run, store, env)
        if tool == "notion-create-pages":
            note = pagetemplates.created(state, tool_input, session.created_ids(tool_input, response))
        else:
            told = _listed_told(run, store, env, pagetemplates.answered(state, tool, tool_input, response))
            if told:
                return told
        try:
            note = note or _record_pages(run, store, env, tool, tool_input, response)
        except _Stop as stop:
            return "abrain %s: %s" % (run["command"], stop)
        if not note:
            return ""
        if note.startswith("Recorded: the icon of") and _icons_pending(_plan_state(run, store, env)):
            return "abrain %s: %s" % (run["command"], note)  # the note's other icon calls follow; no new list each time
    else:
        return ""
    return "abrain %s: %s\n%s" % (run["command"], note, _next_step(run, store, env))


def _wiki_read(run, store, env, response, database) -> Optional[str]:
    """The note on a fetch of the wiki page the plan asked for, or None when the fetch is not
    of it. A wiki's data source is taken from a fetched database's own ``<data-sources>`` (or a
    ``<data-source>`` tag outside a page's content), never from a child database the page holds.
    What a fetch of a page turned into a wiki returns was not seen: read leniently."""
    state = _plan_state(run, store, env)
    wiki = state["pages"].get("wiki") or {}
    wiki_id = checks.normalize_id(str(wiki.get("page_id") or ""))
    if not wiki_id or ("wiki" not in [p["name"] for p in state["resolved"]["pages"].values()]):
        return None
    fetched = (database or {}).get("database_id") or notionread.fetched_page_id(response)
    if fetched != wiki_id:
        return None
    if database is not None:
        # A Notion wiki is a database: its icon is the database's, read from the database tag, and, like every
        # database's, the admin's to set: the build records it and never sends it.
        _icon_seen(state, "page:wiki", database.get("icon"), how="database")
    else:
        known, icon = notionread.page_icon(response)
        if known:
            _icon_seen(state, "page:wiki", icon)
    if store.get("wiki-read"):
        # Read again by the icons step: the icon is recorded above, the data source was the first read's.
        return "Recorded: the icon of the wiki page, %s%s." % (
            (database or {}).get("icon") or "none", " (a Notion wiki is a database: its icon is the admin's to set)" if database is not None else "")
    store.put("wiki-read", True)
    source = None
    if database and database.get("data_source_ids"):
        source = database["data_source_ids"][0]
    else:
        head = "".join(t.split("<content>", 1)[0] for t in notionread.texts(response) if "<page" in t)
        created = notionread.parse_created_database(head) if "<database" in head else None
        source = (created or {}).get("data_source_id")
    _wiki_schema_seen(store, checks.normalize_id(str(source or "")), response)
    if source:
        state["journal"].put("page-wiki", {"page_id": wiki["page_id"], "data_source_id": source})
        return "Recorded: the wiki's data source, collection://%s." % source
    if wiki.get("data_source_id") and database is None and notionread.page_tag(response):  # recorded as a wiki, since turned back into a page
        store.put("wiki-undone", True)
    return "The wiki page is not a wiki yet (no data source): \"Turn into wiki\" is a person's act in the app; /abrain:module wiki on afterwards records it."


def _wiki_source(response: Any, database: Optional[dict]) -> Optional[str]:
    """A fetched wiki's data source: a database's own ``<data-sources>``, or a ``<data-source>`` tag outside a page's content."""
    if database and database.get("data_source_ids"):
        return database["data_source_ids"][0]
    head = "".join(t.split("<content>", 1)[0] for t in notionread.texts(response) if "<page" in t)
    created = notionread.parse_created_database(head) if "<database" in head else None
    return (created or {}).get("data_source_id")


def _wikis_read(run, store, env, response, database) -> Optional[str]:
    """The note on a fetch of a wiki --wiki names, or None when the fetch is not of one: its data source, or the
    page alone when it is not a wiki yet, kept in the journal for the settings page."""
    plan = run.get("plan") or {}
    fetched = (database or {}).get("database_id") or notionread.fetched_page_id(response)
    name = next((n for n, page in (plan.get("wikis") or {}).items() if checks.normalize_id(str(page)) == fetched), None) if fetched else None
    if name is None:
        return None
    source = _wiki_source(response, database)
    _wiki_schema_seen(store, checks.normalize_id(str(source or "")), response)
    store.put("wikiread-" + name, {"name": name, "page_id": fetched, "data_source_id": source})
    if source:
        return "Recorded: the wiki %s, data source collection://%s." % (name, source)
    return ("Recorded: %s as a page: it is not a wiki yet (no data source). \"Turn into wiki\" is a person's act in the app; the command "
            "typed again with the same --wiki then records its data source." % name)


def _adopt(run, store, env, state, database, schema) -> str:
    """A pack database the plan lacks, fetched under the plan's parent page: made by this run's
    call whose result could not be read, or by a stopped build on another machine (``_adoption_step``).
    It is adopted only when its title is the pack database's exact name, its parent page is the
    plan's, and its schema fits the pack (``_fit``); its views are read from the same fetch. One
    whose schema does not fit is recorded as such, and the build stops on it. Nothing is renamed
    or deleted."""
    title = str(database.get("title") or "").strip()
    children = _adoption_children(state, store)
    listed = next((c for c in children if c.get("database_id") == database.get("database_id")), None)
    if listed and listed["name"] not in state["ids"] and store.get("adopt-" + listed["name"]) is None:
        # The candidate the adoption step asked for: judged once, whatever its fetch shows.
        wrong = [why for why, bad in (("its title is not %s" % listed["name"], title != listed["name"]),
                                      ("its parent is not the page it was listed under", database.get("parent_page_id") != listed.get("under")),
                                      ("it is in the trash", bool(database.get("deleted"))),
                                      ("its data source cannot be read", not database.get("data_source_ids"))) if bad]
        if wrong:
            store.put("adopt-" + listed["name"], {"misfit": wrong})
            return "Not adopted: the database %s under the parent page: %s." % (listed["name"], "; ".join(wrong))
    name = next((n for n in workspace.build_order(state["resolved"]) if n == title and n not in state["ids"]), None)
    home = ((state["plan"].get("places") or {}).get(name) or workspace.home_page(state["resolved"], name, state["containers"], state.get("parent"))) if name else None
    if not name or not database.get("data_source_ids") or not home or database.get("parent_page_id") != home or database.get("deleted"):
        return ""
    misfit = _fit(state, name, schema)
    if misfit:
        store.put("adopt-" + name, {"misfit": misfit})
        return "Not adopted: the database %s under the parent page does not fit the pack (%s)." % (name, "; ".join(misfit))
    source = database["data_source_ids"][0]
    child = next((c for c in children if c.get("database_id") == database["database_id"]), None)
    earlier = "a stopped build" if child else "the earlier call"
    entry = {"name": name, "database_id": database["database_id"], "data_source_id": source}
    if child:
        entry["adopted"] = True
        state["journal"].put("live-" + name, schema)
        state["journal"].put("viewsgiven-" + name, True)
    state["journal"].put("created-" + name, entry)
    store.put("adopt-" + name, {"adopted": True})
    store.put("still-" + name, True)
    if child:
        state = _plan_state(run, store, env)
        _record_views(state, name, state["ids"][name], database)
    return "Recorded: %s, made by %s, data source collection://%s%s." % (
        name, earlier, source, " (adopted: its schema fits the pack; what it lacks is added, nothing is made twice)" if child else "")


def _record_views(state: dict, name: str, entry: dict, database: dict) -> str:
    """A fetched database's own views: their ids for the settings page, their names and bodies
    for the views step, which compares each with the pack."""
    views = notionread.own_view_ids(database, entry.get("data_source_id"))
    own = [v for v in database.get("views") or [] if v.get("view_id") in views]
    book = state["journal"]
    book.put("views-" + name, views)
    book.put("viewnames-" + name, [{"name": v.get("name")} for v in own])
    book.put("dbicon-" + name, {"icon": database.get("icon")})
    book.put("viewbodies-" + name, [{"view_id": v.get("view_id"), "name": v.get("name"), "body": v.get("body") or {}} for v in own])
    labels.seen(state, name, database)
    found = pagetemplates.seen(state, name, database)
    text = "Recorded: %d view(s) of %s%s." % (len(views), name, " (the database is in the trash in Notion: restore it)" if database.get("deleted") else "")
    if entry.get("new") and workspace.view_specs(state["resolved"]["databases"][name], state["resolved"]):
        todo = _views_todo(state, name)
        if not todo:
            text += " Each pack view holds the filter, sorts and grouping its configure gives."
    return text + found


def _not_this_run(plan: dict, connection: str, settings: dict) -> str:
    """The stop on settings this run would write wrong: those of another pack than its own, or of a later one, whose novelties this plugin would
    leave out. "" when it goes on."""
    held, newer = settings.get("pack"), checks.newer_note(connection, settings, _packs())
    if held and held != plan["pack"]:
        return ("this workspace is built with the %s pack, and this run is for the %s one. The build stops here: nothing was made or changed. This workspace's build is typed "
                "with --pack %s; a workspace of the %s pack is another one, and --parent names an empty page for it." % (held, plan["pack"], held, plan["pack"]))
    return newer + ". Nothing was written." if newer else ""


def _take_settings(run, store, env, settings: dict, page_id: Optional[str]) -> str:
    """The settings this run goes by, from their page, or from what is known of it when ``page_id`` is None: the page is then written anew."""
    _journal_follows(_plan_journal(run, env), run["plan"], settings)
    settings = session.with_import(settings)
    store.put("settings", {"settings": settings, "page_id": page_id})
    return _keep_modules(run, store, _modules_of(run["plan"], settings))


def _passed_over(store: Store, response: Any) -> bool:
    """A settings page read and not taken: the next one the search found. Whether there is one, or the search itself is still to make, this page
    being the one the binding names."""
    held, page = store.get("search"), notionread.fetched_page_id(response)
    if held is None:
        store.put("bound-read", True)
        return True
    tried = list(dict.fromkeys(list(held.get("tried") or []) + [page]))
    left = [h for h in held.get("candidates") or [] if h not in tried]
    store.put("search", dict(held, page_id=left[0] if left else None, found=bool(left), tried=tried))
    return bool(left)


def _settings_beside(run, store, env, response) -> Optional[str]:
    """The "abrain settings" page a page of the structure lists (the parent page, a container the command names, the « Agents » the binding
    names), read while the search has found none: the next one to fetch. A search may miss a page; the page it sits on lists it."""
    held = store.get("search")
    if run["plan"].get("kind") != "build" or store.get("settings") or held is None or held.get("page_id"):
        return None
    state = _plan_state(run, store, env)
    fetched = notionread.fetched_page_id(response)
    ours = {checks.normalize_id(str(i or "")) for i in [state.get("parent"), state["here"].get(AGENTS), *state["containers"].values()]}
    if not fetched or fetched not in ours or fetched in (store.get("looked") or []):
        return None
    store.put("looked", list(store.get("looked") or []) + [fetched])
    found = [i for i in _settings_listed(response) if i not in (held.get("tried") or [])]
    if found:
        store.put("search", dict(held, page_id=found[0], found=True, candidates=list(held.get("candidates") or []) + found, listed=found))
        return "Recorded: this page lists an \"%s\" page the search missed, %s." % (workspace.SETTINGS_TITLE, workspace.dashed(found[0]))
    return "Recorded: this page lists no \"%s\" page." % workspace.SETTINGS_TITLE if fetched == state["here"].get(AGENTS) else None


def _parent_read(run, store, env, response, database=None) -> Optional[str]:
    """The fetch of the parent page the adoption step asked for, or of a container page (packs 3.0.5): its child databases. ``database``: what the
    fetch showed when the page is a wiki or a database, on which that step stops (``_no_plain_page``)."""
    state = _plan_state(run, store, env)
    parent = checks.normalize_id(str(state.get("parent") or ""))
    fetched = (database or {}).get("database_id") or notionread.fetched_page_id(response)
    found = {"not_a_page": "a wiki" if database.get("wiki") else "a database"} if database else {}
    said = []
    for name, page in (state["plan"].get("places") or {}).items():
        if page == fetched and _place_read(state, name) and store.get("parent-read") is not None and store.get("container-read-" + name) is None:
            children = notionread.parse_child_databases(response)
            store.put("container-read-" + name, dict({"page_id": page, "children": children}, **found))
            said.append("Recorded: the page --place names for %s %s." % (name, "is " + found["not_a_page"] if found else "holds one already" if name in [
                c["name"] for c in children] else "holds none yet"))
    for container in workspace.containers(state["resolved"]):
        page = state["containers"].get(container["name"])
        if (container.get("role") != "parent" and page and page == fetched and page != parent and store.get("parent-read") is not None
                and store.get("container-read-" + container["name"]) is None):
            children = notionread.parse_child_databases(response)
            store.put("container-read-" + container["name"], dict({"page_id": page, "children": children}, **found))
            named = [c["name"] for c in children if c["name"] in workspace.build_order(state["resolved"])]
            said.append("Recorded: the container « %s » %s." % (container["name"], "is " + found["not_a_page"] if found else "holds %d database(s)%s" % (
                len(children), (", named as pack databases: %s" % ", ".join(named)) if named else "")))
    if said or not parent or store.get("parent-read") is not None or fetched != parent:
        return "\n".join(said) or None
    children = notionread.parse_child_databases(response)
    pages = notionread.parse_child_pages(response)
    store.put("parent-read", dict({"children": children, "pages": pages, "listed": [c["database_id"] for c in children] + [i for _t, i in pages]}, **found))
    if found:
        return "Recorded: the parent page is %s." % found["not_a_page"]
    known, icon = notionread.page_icon(response)
    if known:
        _icon_seen(state, "parent", icon)
    order = workspace.build_order(state["resolved"])
    named = [c["name"] for c in children if c["name"] in order]
    return "Recorded: the parent page holds %d database(s)%s.%s" % (
        len(children), (", %s of them named as pack databases: %s" % (len(named), ", ".join(named))) if named else ", none named as a pack database",
        _pages_found(state, pages, named) if state["settings"] else "")  # with no settings page, once the databases are known to be a build's


def _add_columns(tool_input: dict) -> List[Tuple[str, str]]:
    """(property, statement) of each ADD COLUMN an update call sent."""
    out = []
    text = str(tool_input.get("statements") or "")
    for match in re.finditer(r'ADD COLUMN "((?:[^"]|"")+)"\s+(.*?)(?=;\s*ADD COLUMN |;\s*ALTER COLUMN |;\s*DROP COLUMN |;\s*RENAME COLUMN |$)', text, re.DOTALL):
        out.append((match.group(1).replace('""', '"'), "ADD COLUMN \"%s\" %s" % (match.group(1), match.group(2).strip().rstrip(";").strip())))
    return out


def _computed_sent(state: dict, name: str, tool_input: dict) -> List[Tuple[str, str]]:
    """The pack's formula and rollup statements of ``name`` an update call sent, by property."""
    db = state["resolved"]["databases"].get(name) or {}
    out = []
    for prop, statement in _add_columns(tool_input):
        spec = (db.get("properties") or {}).get(prop) or {}
        if spec.get("type") in ("formula", "rollup") and workspace.computed_ddl(spec):
            out.append((prop, statement))
    return out


def _database_of_view(state: dict, tool_input: dict, body: Optional[dict]) -> Optional[str]:
    for key in ("database_id", "data_source_id"):
        ident = checks.normalize_id(str(tool_input.get(key) or ""))
        if ident:
            for name, entry in state["ids"].items():
                if ident in (checks.normalize_id(str(entry.get("database_id") or "")), checks.normalize_id(str(entry.get("data_source_id") or ""))):
                    return name
    source = checks.normalize_id(str((body or {}).get("dataSourceUrl") or ""))
    view = checks.normalize_id(str(tool_input.get("view_id") or ""))
    for name, entry in state["ids"].items():
        if source and source == checks.normalize_id(str(entry.get("data_source_id") or "")):
            return name
        if view and any(view == checks.normalize_id(str(b.get("view_id") or "")) for b in state["journal"].get("viewbodies-" + name) or []):
            return name
    return None


def _view_answer(run, store, env, tool, tool_input, response) -> str:
    """A view Notion made or changed: what it holds against the pack's configure for it (Notion
    may take a filter and drop it)."""
    state = _plan_state(run, store, env)
    told = _listed_told(run, store, env, pagetemplates.answered(state, tool, tool_input, response))
    if told:
        return told
    bodies = notionread.view_bodies(response)
    body = bodies[0] if bodies else None
    name = _database_of_view(state, tool_input, body)
    if not name or body is None:
        return ""
    view_name = body.get("name") or tool_input.get("name")
    view = next((v for v in workspace.view_specs(state["resolved"]["databases"][name], state["resolved"]) if _view_key(v["name"]) == _view_key(view_name)), None)
    if view is None:
        return ""
    found = viewdsl.differences(_expected_configure(view, _view_refusals(state["journal"], name)), body)
    if not found:
        return "abrain %s: the view %s of %s holds the filter, sorts and grouping sent." % (run["command"], view["name"], name)
    return ("abrain %s: the view %s of %s came back otherwise than sent: %s. Do not change it now: after the fetch of %s the plan "
            "lists it once more, and what Notion still does not keep goes to the admin's list." % (run["command"], view["name"], name, "; ".join(found), name))


def _listed_told(run, store, env, answer: Optional[tuple]) -> str:
    """The note on a call of a list (a template's, the label's): the plan's next step once that list is done, none while it goes on."""
    if not answer:
        return ""
    return "abrain %s: %s" % (run["command"], answer[0]) + ("" if answer[1] else "\n" + _next_step(run, store, env))


def _error_text(error: str) -> Tuple[str, Optional[str]]:
    """(message, tool error code) of a refusal's text: Notion's error object, or its first line."""
    try:
        data = json.loads(error)
        if isinstance(data, dict):
            return str(data.get("message") or error)[:400], ((data.get("additional_data") or {}).get("tool_error_code"))
    except ValueError:
        pass
    return (error.strip().splitlines() or [""])[0][:400], None


def _on_failure(run, store, env, connection, tool, tool_input, error) -> str:
    """A Notion call of the plan that failed (PostToolUseFailure): never left to a new attempt in
    another form. A refused formula or rollup goes to the admin's list and the build goes on; a
    refused view is made with its layout only, its filter and sorts going to the admin's list; a
    refused database or relation statement stops the build, reported in Notion's words."""
    plan = run.get("plan") or {}
    if run.get("command") not in ("build-workspace", "module", "add-entity-type") or connection != plan.get("connection") or not run.get("apply"):
        return ""
    message, code = _error_text(error)
    reason = "%s%s" % (message, (" [%s]" % code) if code else "")
    state = _plan_state(run, store, env)
    command = run["command"]
    told = _listed_told(run, store, env, pagetemplates.refused(state, tool, tool_input, reason)) if tool in (
        "notion-create-pages", "notion-create-view", "notion-update-page") else ""
    if told:
        return told
    if tool == "notion-update-data-source":
        target = checks.normalize_id(str(tool_input.get("data_source_id") or ""))
        name = next((n for n, e in state["ids"].items() if checks.normalize_id(str(e.get("data_source_id") or "")) == target), None)
        wiki = None if name else _wiki_of_source(state, target)
        if wiki:
            return ("abrain %s: Notion refused the statements on the wiki %s. Reason: %s. The build stops here, and the settings page keeps "
                    "its earlier pack: report the statements and this reason word for word; do not change them." % (command, wiki[0], reason))
        if not name:
            return ""
        told = _listed_told(run, store, env, labels.answered(state, tool_input, reason))
        if told:
            return told
        computed = _computed_sent(state, name, tool_input)
        if computed and len(computed) == len(_add_columns(tool_input)):
            for prop, statement in computed:
                state["journal"].put("computed-%s-%s" % (name, prop), {"property": "%s.%s" % (name, prop), "statement": statement, "refused": reason})
            return ("abrain %s: Notion refused the pack's statement on %s: %s. Reason: %s. It is not sent again in another form: it goes "
                    "to the admin's list in the closing note, with this reason.\n%s" % (
                        command, name, "; ".join(s for _p, s in computed), reason, _next_step(run, store, env)))
        return ("abrain %s: Notion refused the statements on %s. Reason: %s. Nothing of the call was made (a refused call is all or "
                "nothing). The build stops here: report the statements and this reason word for word; do not change, split or drop "
                "them. The command typed again sends the same statements: what Notion refuses is a fix for the pack or the workspace."
                % (command, name, reason))
    if tool == "notion-update-page":
        target = checks.normalize_id(str(tool_input.get("page_id") or ""))
        for container in workspace.containers(state["resolved"]):  # packs 3.0.5: a refused callout goes to the admin's list
            if tool_input.get("command") == "insert_content" and target and target == state["containers"].get(container["name"]):
                state["journal"].put("callout-" + container["name"], "refused")
                state["journal"].put("callout-sent-" + container["name"], True)
                return ("abrain %s: Notion refused the callout of the container « %s ». Reason: %s. It is not sent again: it goes to the "
                        "admin's list in the closing note.\n%s" % (command, container["name"], reason, _next_step(run, store, env)))
        return _icon_refused(run, store, env, state, tool_input, reason)
    if tool == "notion-create-database":
        return ("abrain %s: Notion refused the database \"%s\". Reason: %s. The build stops here: report the statement and this reason "
                "word for word; do not change its schema (a unique-id prefix Notion says is in use belongs to another database of this "
                "workspace: the admin decides). The command typed again continues from what exists." % (command, tool_input.get("title"), reason))
    if tool in ("notion-create-view", "notion-update-view"):
        name = _database_of_view(state, tool_input, None)
        if not name:
            return ""
        view_name = tool_input.get("name")
        if not view_name and tool == "notion-update-view":
            wanted = checks.normalize_id(str(tool_input.get("view_id") or ""))
            view_name = next((b.get("name") for b in state["journal"].get("viewbodies-" + name) or [] if checks.normalize_id(str(b.get("view_id") or "")) == wanted), None)
        view = next((v for v in workspace.view_specs(state["resolved"]["databases"][name], state["resolved"]) if _view_key(v["name"]) == _view_key(view_name)), None)
        if view is None:
            return ""
        refused = _view_refusals(state["journal"], name)
        key = _view_key(view["name"])
        entry = state["ids"][name]
        if tool == "notion-create-view":
            # A refusal of the call's own form (a placement, a type, a configure other than the
            # note's, a create with no database_id) is no refusal of the
            # view: it is made again exactly as the note gives it, its configure unchanged.
            expected = _expected_configure(view, refused) if key not in refused else viewdsl.layout_only(view["dsl"], view["type"])
            sent = (checks.normalize_id(str(tool_input.get("database_id") or "")), checks.normalize_id(str(tool_input.get("data_source_id") or "")),
                    str(tool_input.get("type") or ""), " ".join(str(tool_input.get("configure") or "").split()))
            wanted = (checks.normalize_id(str(entry.get("database_id") or "")), checks.normalize_id(str(entry.get("data_source_id") or "")),
                      view["type"], " ".join((expected or "").split()))
            if sent != wanted:
                return ("abrain %s: Notion refused this call. Reason: %s. It was not the call the note gives: make the view %s again with "
                        "notion-create-view, database_id %s and data_source_id collection://%s, named %s, type %s, %s, exactly as written."
                        % (command, reason, view["name"], workspace.dashed(entry.get("database_id")), workspace.dashed(entry.get("data_source_id")),
                           view["name"], view["type"], ("configure `%s`" % expected) if expected else "no configure"))
        if tool == "notion-update-view":
            configure = _expected_configure(view, refused)
            wanted = "; ".join(["CLEAR FILTER", "CLEAR SORT"] + ([configure] if configure else []))
            if not tool_input.get("configure") or " ".join(str(tool_input["configure"]).split()) != " ".join(wanted.split()):
                # A rename, or a configure other than the note's: not a refusal of the view's filter.
                return ("abrain %s: Notion refused this call. Reason: %s. Check the view_id among the views the note lists, and send "
                        "the name or the configure exactly as the note gives it." % (command, reason))
            refused[key] = dict(refused.get(key) or {}, reason=reason, update_refused=True)
            state["journal"].put("viewrefused-" + name, refused)
            return ("abrain %s: Notion refused this change of the view %s of %s. Reason: %s. Its earlier configuration stays. Do not try "
                    "another form: the closing note lists the view for the admin. Go on with the note's other views." % (command, view["name"], name, reason))
        layout = viewdsl.layout_only(view["dsl"], view["type"])
        if key in refused:
            refused[key] = dict(refused[key], reason=reason, not_made=True)
            state["journal"].put("viewrefused-" + name, refused)
            return ("abrain %s: Notion refused the view %s of %s again, with its layout only. Reason: %s. Leave it: the closing note lists "
                    "it for the admin. Go on with the note's other views." % (command, view["name"], name, reason))
        refused[key] = {"reason": reason, "configure": layout}
        state["journal"].put("viewrefused-" + name, refused)
        return ("abrain %s: Notion refused the view %s of %s. Reason: %s. Do not send it again with another filter, sort or date window. "
                "Make it now with its layout only: notion-create-view named %s, type %s, %s. Its filter and sorts go to the admin's list "
                "in the closing note." % (command, view["name"], name, reason, view["name"], view["type"],
                                          ("configure `%s`" % layout) if layout else "no configure"))
    return ""


# ---------------------------------------------------------------------------------------------
# Icons. A page's or a row's
# icon is notion-create-pages' pages[].icon at creation and notion-update-page's icon after
# (update_properties, no properties): https://developers.notion.com/guides/mcp/tools-pages-reference.
# A database's icon is not set through the hosted tools: notion-update-page on a database's id is
# accepted and keeps none (seen on 03-12-2026), and notion-create-database and
# notion-update-data-source take no icon. The REST API sets it (https://developers.notion.com/reference/update-a-database),
# which the hosted tool does not reach: so the plan never probes or sends a database's icon; its
# closing note lists every one for the admin (``_database_icons_line``).



def _icon_targets(state: dict) -> List[dict]:
    """What this run gives an icon to through the hosted tools, with the id it is set on: in a
    build, the parent page, the wiki and README pages and the catch-all row. Never a database (see
    above). The settings page takes its icon in its own write."""
    resolved, kind = state["resolved"], state["plan"]["kind"]
    out: List[dict] = []
    if kind != "build":
        return out
    if state["parent"] and (resolved.get("parent_page") or {}).get("icon"):
        out.append({"key": "parent", "kind": "page", "label": "the parent page", "id": workspace.dashed(state["parent"]),
                    "icon": resolved["parent_page"]["icon"]})
    for container in workspace.containers(resolved):  # packs 3.0.5: « Hubs » and « Agents », pages the admin named (--container)
        made = state["containers"].get(container["name"])
        if container.get("role") != "parent" and made and container.get("icon"):
            out.append({"key": "container:" + container["name"], "kind": "page", "label": "the container « %s »" % container["name"],
                        "id": workspace.dashed(made), "icon": container["icon"], "container": container["name"]})
    on = {"core"} | set(resolved["modules_on"])
    for name in ("wiki", "readme"):
        page = resolved["pages"].get(name)
        made = (state["pages"].get(name) or {}).get("page_id")
        if page and page["module"] in on and made and page.get("icon"):
            out.append({"key": "page:" + name, "kind": "page", "label": "the %s page" % ("README" if name == "readme" else name),
                        "id": workspace.dashed(made), "icon": page["icon"]})
    catch = resolved.get("catch_all") or {}
    if catch and (state["catch"] or {}).get("page_id"):
        out.append({"key": "row:catch", "kind": "page", "label": "the catch-all row %s" % catch["row"],
                    "id": workspace.dashed(state["catch"]["page_id"]), "icon": checks.row_icon(resolved, catch["database"], catch["row"])})
    return out


def _icon_seen(state: dict, key: str, icon: Optional[str], how: str = "fetched") -> str:
    """Records an icon a fetch showed (or a create sent: ``how`` "created")."""
    book = state["journal"]
    before = book.get("icon-" + key) or {}
    entry = {"icon": icon, "how": how}
    if before.get("how") in ("refused", "set") and how == "fetched":
        entry = dict(before, icon=icon)
    book.put("icon-" + key, entry)
    return ""


def _icon_fetch(run, store, env, response, database=None, new: bool = False) -> str:
    """The note on a fetch of a page this run gives an icon to (asked by the icons step). A page since turned into a wiki is a ``database``:
    its icon is the admin's. ``new``: only an icon not read yet, on a fetch another step asked for."""
    state = _plan_state(run, store, env)
    page_id = (database or {}).get("database_id") or notionread.fetched_page_id(response)
    said = []
    for target in _icon_targets(state):
        if target["kind"] != "page" or checks.normalize_id(target["id"]) != page_id or (new and state["journal"].get("icon-" + target["key"]) is not None):
            continue
        known, icon = (True, database.get("icon")) if database else notionread.page_icon(response)
        if not known:
            state["journal"].put("icon-" + target["key"], {"icon": None, "how": "unknown"})
            said.append("Recorded: the fetch of %s names no icon (not even null): it is sent as the pack gives it." % target["label"])
            continue
        _icon_seen(state, target["key"], icon, how="database" if database else "fetched")
        if target.get("container") and not database:
            content = notionread.page_content(response)
            first = "callout" if content and "<callout" in content.lstrip()[:200] else "empty" if content is not None and not content.strip() else "other"
            state["journal"].put("callout-" + target["container"], first)
        said.append("Recorded: the icon of %s is %s%s." % (target["label"], icon or "none", " (the page is a wiki: its icon is the admin's to set)" if database else ""))
    return "\n".join(said)


def _callout_text(container: dict) -> str:
    return '<callout icon="%s" color="gray_bg">%s</callout>' % (container.get("icon") or "", container.get("callout") or "")


def _callout_step(state: dict) -> Optional[str]:
    """Packs 3.0.5: a container page the admin named whose fetch shows no callout first gets its gray callout inserted at its start
    (the hosted insert_content takes one at a locked page's start); what the page holds stays."""
    for container in workspace.containers(state["resolved"]):
        name = container["name"]
        if container.get("role") == "parent" or not state["containers"].get(name):
            continue
        if state["journal"].get("callout-" + name) in ("empty", "other") and not state["journal"].get("callout-sent-" + name):
            return ("Next: notion-update-page through %s on the page %s, the container « %s », command insert_content, with "
                    "\"allow_async\": false, position {\"type\": \"start\"} and content:\n%s" % (
                        state["connection"], workspace.dashed(state["containers"][name]), name, _callout_text(container)))
    return None


def _callouts_left(state: dict) -> List[str]:
    """The containers whose callout this run could not write (a refused call): the admin adds it at the start, in the app."""
    return ["« %s »: %s" % (c["name"], _callout_text(c)) for c in workspace.containers(state["resolved"])
            if c.get("role") != "parent" and state["journal"].get("callout-" + c["name"]) == "refused"]


def _icon_differs(state: dict, target: dict) -> bool:
    held = state["journal"].get("icon-" + target["key"]) or {}
    if held.get("how") in ("refused", "database"):  # a database's icon is never sent
        return False
    if state["settings"] and held.get("how") == "fetched" and held.get("icon"):
        return False  # a workspace already built: an icon there is somebody's choice, the pack's fills only a missing one
    return not checks.same_icon(held.get("icon"), target["icon"]) and held.get("how") != "set"


def _icons_pending(state: dict) -> List[dict]:
    """The icon calls of the plan's last icons note not yet answered."""
    listed = state["journal"].get("iconsgiven") or []
    return [t for t in _icon_targets(state) if t["key"] in listed and _icon_differs(state, t)]


def _icons_step(state: dict, store: Store, env: Optional[dict]) -> Optional[str]:
    """The icons' step, once the pages exist and before the settings page: read what is not
    known, then every page icon that differs, one call each."""
    targets = _icon_targets(state)
    book, conn = state["journal"], state["connection"]
    unknown = [t for t in targets if book.get("icon-" + t["key"]) is None]
    if unknown:
        return "Next: notion-fetch each of these through %s, for its icon (the plan compares it with the pack's): %s." % (
            conn, "; ".join("%s (%s)" % (t["id"], t["label"]) for t in unknown))
    rest = [t for t in targets if _icon_differs(state, t)]
    if not rest:
        return None
    book.put("iconsgiven", [t["key"] for t in rest])
    lines = ["Next: the icons the pack gives, one notion-update-page call each through %s, with command update_properties, the icon, no "
             "properties and \"allow_async\": false (nothing else of the page changes; a refused one is answered by the hook, never sent in "
             "another form):" % conn]
    lines += ["- %s: page_id %s, icon \"%s\"" % (t["label"], t["id"], t["icon"]) for t in rest]
    return "\n".join(lines)


def _icon_input(tool_input: dict) -> Optional[str]:
    """The icon of a notion-update-page that sets only an icon (update_properties, no
    properties, no content), or None."""
    icon = tool_input.get("icon")
    if not isinstance(icon, str) or tool_input.get("properties") or tool_input.get("command") not in (None, "update_properties"):
        return None
    return icon


def _icon_sent(state: dict, tool_input: dict) -> str:
    icon = _icon_input(tool_input)
    page = checks.normalize_id(str(tool_input.get("page_id") or ""))
    if icon is None or not page:
        return ""
    for target in _icon_targets(state):
        if checks.normalize_id(target["id"]) != page:
            continue
        state["journal"].put("icon-" + target["key"], {"icon": icon, "how": "set"})
        return "Recorded: the icon of %s, %s." % (target["label"], icon)
    return ""


def _icon_refused(run, store, env, state, tool_input, reason) -> str:
    icon = _icon_input(tool_input)
    page = checks.normalize_id(str(tool_input.get("page_id") or ""))
    target = next((t for t in _icon_targets(state) if checks.normalize_id(t["id"]) == page), None) if icon is not None else None
    if target is None:
        return ""
    book = state["journal"]
    book.put("icon-" + target["key"], {"icon": None, "how": "refused", "reason": reason})
    text = "abrain %s: Notion refused the icon of %s. Reason: %s. It is not sent again in another form: the closing note lists it for the admin." % (
        run["command"], target["label"], reason)
    if _icons_pending(state):
        return text
    return text + "\n" + _next_step(run, store, env)


def _icons_left(state: dict) -> List[str]:
    """The page icons this run leaves to the admin: those Notion refused."""
    out = []
    for target in _icon_targets(state):
        held = state["journal"].get("icon-" + target["key"]) or {}
        if held.get("how") == "refused":
            out.append("%s %s (Notion refused it: %s)" % (target["label"].replace("the ", "", 1), target["icon"], held.get("reason")))
        elif held.get("how") == "database" and not checks.same_icon(held.get("icon"), target["icon"]):
            out.append("%s %s (a Notion wiki is a database: its icon is set in the app)" % (target["label"].replace("the ", "", 1), target["icon"]))
    return out


def _database_icons_line(state_or_resolved: dict, names: Optional[List[str]] = None) -> str:
    """The closing note's one line for the databases' icons: every database this run built or made
    (``names``), for the admin to set. Empty when none has an icon."""
    resolved = state_or_resolved.get("resolved") or state_or_resolved
    names = names if names is not None else workspace.build_order(resolved)
    icons = [(n, resolved["databases"][n]["icon"]) for n in names if (resolved["databases"].get(n) or {}).get("icon")]
    items = ["%s %s" % (n, i) for n, i in icons if not checks.native_icon(i)]
    native = ["%s %s" % (n, _native_words(i)) for n, i in icons if checks.native_icon(i)]
    if not items and not native:
        return ""
    if native:  # packs 3.0.5: the hidden bases take Notion's own icons, named as the Icons tab shows them
        items.append("Notion icons (the Icons tab), %s" % ", ".join(native))
    return ("Database icons, set by the admin (in the app, or through Notion's REST API), not by this build (the hosted Notion tool "
            "keeps none): %s" % "; ".join(items))


def _native_words(icon: str) -> str:
    """A native icon in few words, « timeline gray » for icons/timeline_gray."""
    match = checks.NATIVE_ICON.match(icon.strip())
    return "%s %s" % (match.group(1), match.group(2)) if match else icon


class _Stop(Exception):
    """A result the plan cannot read safely: the run stops with this text and no next call."""


def _record_pages(run, store, env, tool, tool_input, response) -> str:
    state = _plan_state(run, store, env)
    resolved = state["resolved"]
    if tool == "notion-update-page":
        if (state["settings_page"] and checks.normalize_id(str(tool_input.get("page_id") or "")) == checks.normalize_id(state["settings_page"])
                and tool_input.get("command") == "replace_content"):
            _settings_done(store, state)
            return "Recorded: the settings page rewritten."
        target = checks.normalize_id(str(tool_input.get("page_id") or ""))
        for container in workspace.containers(resolved):  # packs 3.0.5: an empty container page's callout (``_callout_step``)
            if (tool_input.get("command") in ("insert_content", "replace_content") and target and target == state["containers"].get(container["name"])
                    and container.get("role") != "parent"):
                state["journal"].put("callout-sent-" + container["name"], True)
                state["journal"].put("callout-" + container["name"], "callout")
                return "Recorded: the callout of the container « %s »." % container["name"]
        return _icon_sent(state, tool_input)
    parent = tool_input.get("parent") if isinstance(tool_input.get("parent"), dict) else {}
    pages = [p for p in tool_input.get("pages") or [] if isinstance(p, dict)]
    ids = session.created_ids(tool_input, response)
    notes = []
    catch = resolved.get("catch_all") or {}
    catch_ds = checks.normalize_id(str((state["ids"].get(catch.get("database")) or {}).get("data_source_id") or ""))
    titles = [str((p.get("properties") or {}).get("title") or (p.get("properties") or {}).get(
        resolved["databases"].get(catch.get("database"), {}).get("title") or "Name") or "").strip() for p in pages]
    plan_titles = {catch.get("row"), workspace.SETTINGS_TITLE, workspace.README_TITLE, _wiki_title(state)}
    if pages and len(ids) != len(pages) and any(t in plan_titles for t in titles):
        # The synchronous result's shape is unverified: ids that cannot be matched one to one
        # with the pages sent are not recorded, and the plan does not go on as if they were.
        raise _Stop("the result of this notion-create-pages names %d page id(s) for %d page(s) sent, so the plan cannot tell "
                    "which page is which and records nothing. Do not make the call again: the page would be made twice. "
                    "Report this stop with the call's result; the command run again names what is still missing." % (len(ids), len(pages)))
    for index, page in enumerate(pages):
        title = titles[index]
        new_id = ids[index] if index < len(ids) else None
        if not new_id:
            continue
        under = checks.normalize_id(str(parent.get("data_source_id") or parent.get("database_id") or ""))
        icon = page.get("icon") if isinstance(page.get("icon"), str) and page.get("icon") != "none" else None
        if under and under == catch_ds and title == catch.get("row"):
            state["journal"].put("page-catch", {"page_id": new_id})
            _icon_seen(state, "row:catch", icon, "created")
            notes.append("the catch-all row %s, %s" % (title, new_id))
        elif title == workspace.SETTINGS_TITLE:
            _settings_done(store, state)
            notes.append("the settings page, %s" % new_id)
        elif title == workspace.README_TITLE:
            state["journal"].put("page-readme", {"page_id": new_id})
            _icon_seen(state, "page:readme", icon, "created")
            notes.append("the README page, %s" % new_id)
        elif title == _wiki_title(state):
            state["journal"].put("page-wiki", {"page_id": new_id})
            _icon_seen(state, "page:wiki", icon, "created")
            notes.append("the wiki page, %s" % new_id)
    warned = _create_warnings(response)
    if notes and warned:
        notes.append("Notion warned: %s" % warned)
    return ("Recorded: %s." % "; ".join(notes)) if notes else ""


def _create_warnings(response: Any) -> str:
    """A create's ``warnings`` (such as ``markdown_parser_warning``, an unknown tag kept as
    text), in a few words."""
    top = notionread._top_result(response)
    items = top.get("warnings") if isinstance(top, dict) and isinstance(top.get("warnings"), list) else []
    return "; ".join("%s (%s)" % (w.get("message") or w.get("code"), w.get("code")) for w in items if isinstance(w, dict))[:600]


_tool_build_workspace = _tool_plan
_tool_module = _tool_plan
_tool_add_entity_type = _tool_plan


# ---------------------------------------------------------------------------------------------
# /abrain:open

def _expand_open(run: dict, store: Store, env: Optional[dict]) -> str:
    opts = run["opts"]
    bindings, _errors = session.load_bindings(session.binding_folder(env))
    company = [n for n, b in bindings.items() if b.get("pack") == "company"]
    connection = opts.get("connection") or (company[0] if len(company) == 1 else None)
    if not connection or connection not in bindings:
        run["errors"] = ["connection"]
        return "abrain open: name the company workspace with --connection (%s). Nothing was written." % (", ".join(sorted(bindings)) or "no binding yet")
    binding = bindings[connection]
    packs = _packs()
    resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), packs)
    if not resolved["levels"].get("access_property"):
        run["errors"] = ["no levels"]
        return "abrain open: %s holds the %s pack, which has no levels: nothing is private to open." % (connection, binding.get("pack"))
    owner = checks.normalize_id(str(binding.get("owner_user_id") or ""))
    if not owner or owner != checks.normalize_id(str(binding.get("bound_user_id") or "")):
        run["errors"] = ["not the owner"]
        return "abrain open: opening imported rows is the workspace owner's act, and this machine's Notion user is not the owner named in the binding. Nothing was read: the owner runs /abrain:open from their own session."
    estimates, note = {}, "no estimates file"
    if opts.get("estimates"):
        estimates, note = _load_estimates(opts["estimates"])
    store.put("estimates", estimates)
    to = opts.get("to") or "internal"
    target = [checks.group_value(binding["company_group_id"])] if to == "internal" and binding.get("company_group_id") else None
    run.update(connection=connection, target=target, to=to, project=None,
               entities=opts.get("entities"), excepted=[e for e in (opts.get("except") or "").split(",") if e.strip()])
    if opts.get("entities") and opts["entities"] not in resolved["databases"]:
        run["errors"] = ["database"]
        return "abrain open: the %s pack has no database %s." % (binding.get("pack"), opts["entities"])
    if opts.get("entities") and resolved["databases"][opts["entities"]]["kind"] != "entity":
        run["errors"] = ["database"]
        return "abrain open: %s is not an entity database; records are opened project by project." % opts["entities"]
    project = (opts["positionals"] or [None])[0]
    if project and project.strip() in workspace.owner_only_projects(binding):
        run["errors"] = ["owner only"]
        return "abrain open: %s is on this workspace's list of projects that stay with its owner (the settings page, owner_only_projects); its rows stay private." % project
    lines = ["abrain open: %s in %s; the target Access is %s; %s.%s" % (
        "the project " + project if project else "the %s rows" % opts["entities"], connection,
        "the company group (internal)" if to == "internal" else "the group %s, looked up with notion-get-groups" % to,
        note, " Shown only: nothing is widened without --apply." if not run["apply"] else "")]
    if to == "internal" and not target:
        run["errors"] = ["group"]
        return "abrain open: the binding of %s names no company group id: /abrain:connect after the settings page holds it." % connection
    record_dbs = [n for n in workspace.build_order(resolved) if resolved["databases"][n]["kind"] == "record"]
    if project:
        record_dbs.sort(key=lambda n: n != "Sources")  # first: whether the project's own sources are Sensitive decides on its row
        lines.append("Reads: the project's row (notion-fetch), then each record database with notion-query-data-sources and data {mode rows, "
                     "data_source_url, limit 100}, filtered on Projects containing the project's page: %s." % ", ".join(
                         "%s (collection://%s)" % (n, ((binding.get("databases") or {}).get(n) or {}).get("data_source_id")) for n in record_dbs))
    else:
        lines.append("Reads: %s with notion-query-data-sources in rows mode, limit 100 (collection://%s)." % (
            opts["entities"], ((binding.get("databases") or {}).get(opts["entities"]) or {}).get("data_source_id")))
    lines.append("Each read is answered with the rows to widen and the rows kept, with the reason; a fetch of a row to widen lists its Drive links.")
    return "\n".join(lines)


def _open_project_row(project: dict, name: str, rows: list, sensitive: Dict[str, str], has_more: bool) -> List[str]:
    """Whether the project's own row is widened: decided on its Sources, all of them read, and on each Sensitive record read since."""
    here = {checks.normalize_id(str(p)) for p, _props in rows}
    closed = [title for ident, title in sensitive.items() if ident in here and (name == "Sources" or ident in (project.get("cites") or []))]
    if closed:
        return ["The project's own row is kept: its sources hold « %s », marked Sensitive, and its text may repeat them. A person reads it, then "
                "widens it alone, with the guard's question." % " », « ".join(closed)]
    if name != "Sources":
        return []
    return ["The project's own row waits: more Sources rows are left. Query Sources once more with the filter on Sensitive too, any value but None." if has_more else
            "None of these Sources rows is Sensitive: the project's own row is to widen, unless a later note keeps it."]


def _load_estimates(path: str) -> Tuple[Dict[str, dict], str]:
    """The import's level estimates: a JSON object page id -> {"level", "sensitive"?}, or JSON
    lines each holding "page_id" and "level"."""
    text = _read(Path(path).expanduser())
    if text is None:
        return {}, "the estimates file %s cannot be read" % path
    out: Dict[str, dict] = {}
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            out = {k: v for k, v in data.items() if isinstance(v, dict)}
    except ValueError:
        for line in text.splitlines():
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict) and item.get("page_id"):
                out[str(item["page_id"])] = item
    return out, "%d estimates from %s" % (len(out), path)


def _tool_open(run, store, env, connection, tool, tool_input, response, bindings) -> str:
    if connection != run.get("connection") or connection not in bindings:
        return ""
    binding = bindings[connection]
    resolved = workspace.resolved_pack(str(binding.get("pack")), binding.get("modules"), _packs())
    if tool == "notion-get-groups" and run.get("to") != "internal":
        for group in notionread.parse_groups(response):
            if group["name"].strip().lower() == str(run["to"]).strip().lower():
                run["target"] = [checks.group_value(group["id"])]
                store.put("run", run)
                return "abrain open: the target Access is the group %s (%s)." % (group["name"], group["id"])
        return "abrain open: no group is named %s; nothing is widened until it exists." % run["to"]
    if tool == "notion-fetch":
        row = notionread.fetched_row(response)
        if not row:
            return ""
        projects_ds = checks.normalize_id(str(((binding.get("databases") or {}).get("Projects") or {}).get("data_source_id") or ""))
        if row.get("deleted"):
            if run.get("project") is None and run["opts"]["positionals"] and row["data_source_id"] == projects_ds:
                run["errors"] = ["trashed"]
                store.put("run", run)
                return "abrain open: this project's page is in the trash: nothing is widened. Restore it in Notion, then run the command again."
            return "abrain open: the page %s is in the trash: the guard refuses its update; restore it in Notion first." % row["page_id"]
        if run.get("project") is None and run["opts"]["positionals"] and row["data_source_id"] == projects_ds:
            props = checks._normalize_properties(row["properties"], "Name")
            name = checks._first(props.get("Name")) or "?"
            if name in workspace.owner_only_projects(binding):
                run["errors"] = ["owner only"]
                store.put("run", run)
                return "abrain open: %s is on this workspace's list of projects that stay with its owner; nothing is widened." % name
            run["project"] = {"page_id": row["page_id"], "name": name, "access": [str(v) for v in checks._as_list(props.get("Access"))],
                              "cites": checks.cited_ids(resolved["databases"]["Projects"], props)}
            store.put("run", run)
            return "abrain open: the project %s (%s) has the Access %s. The note on its Sources says whether it takes %s%s." % (
                name, row["page_id"], ", ".join(run["project"]["access"]) or "empty", ", ".join(run.get("target") or ["the target"]),
                "" if run["apply"] else " (shown only)")
        links = notionread.drive_links([row["properties"], row["content"]])
        if links:
            store.put("drive-" + row["page_id"], links)
            return "abrain open: the page %s links %d Drive file(s): %s. Widening the page tells its new readers they exist; Drive's own sharing is changed by a person on Drive." % (
                row["page_id"], len(links), ", ".join(links[:20]))
        return ""
    if tool == "notion-query-data-sources":
        source, _db = session._query_source(tool_input)
        name, kind = checks._target_in_binding(binding, source) if source else (None, None)
        name = checks.current_name(resolved, name) if name else name  # a binding written before a rename (Memory, now the Memory archive)
        if kind != "database" or name not in resolved["databases"]:
            return ""
        rows, has_more = notionread.parse_rows(response)
        store.put("rows-" + name, [[p, props] for p, props in rows])
        all_rows = {}
        by_key = {session._SAFE.sub("_", n): n for n in resolved["databases"]}  # a store key is sanitized: "Memory archive (old OS)" reads back as "Memory_archive__old_OS_"
        for key in store.keys("rows-"):
            db_name = by_key.get(key[len("rows-"):], key[len("rows-"):])
            all_rows[db_name] = [(p, props) for p, props in (store.get(key) or [])]
        if run.get("project") is None and not run.get("entities"):
            return "abrain open: the project's row is not read yet; fetch it first, so the rows are matched to it."
        if not run.get("target"):
            return "abrain open: the target Access is not known yet."
        sensitive = dict(store.get("sensitive") or {}, **workspace.sensitive_records(resolved, all_rows))
        store.put("sensitive", sensitive)  # kept over the pages of a database read in several queries
        widen, keep = workspace.open_selection(resolved, binding, all_rows, run["target"],
                                               project_id=(run.get("project") or {}).get("page_id"),
                                               estimates=store.get("estimates") or {}, excepted=run.get("excepted") or [], sensitive=sensitive)
        widen_here = [w for w in widen if w["database"] == name]
        keep_here = [k for k in keep if k["database"] == name]
        more = "" if not has_more else (" (the first ones only: the ones widened drop out, so the same query then gives more; those kept stay in it)" if widen_here else
                                        " (the first ones only, and none is to widen, so the same query would give them again: a narrower filter, by date for "
                                        "instance, reaches the others)")
        lines = ["abrain open, %s: %d row(s) read%s; %d to widen to %s, %d kept." % (
            name, len(rows), more, len(widen_here),
            ", ".join(run["target"]), len(keep_here))]
        if run.get("project"):
            lines.extend(_open_project_row(run["project"], name, rows, sensitive, bool(has_more)))
        late = [k for k in keep if k["database"] != name and "marked Sensitive" in k["reason"]
                and set(checks.cited_ids(resolved["databases"][k["database"]], dict(all_rows[k["database"]]).get(k["page_id"]) or {})) & {checks.normalize_id(str(p)) for p, _r in rows}]
        if late:
            lines.append("Kept too, whatever an earlier note said: %s." % "; ".join("%s (%s): %s" % (k["title"], k["page_id"], k["reason"]) for k in late))
        if widen_here:
            lines.append("To widen: %s." % "; ".join("%s (%s)%s" % (w["title"], w["page_id"], " estimate %s" % w["estimate"] if w.get("estimate") else "")
                                                     for w in widen_here))
        if keep_here:
            lines.append("Kept: %s." % "; ".join("%s (%s): %s" % (k["title"], _id8(k["page_id"]), k["reason"]) for k in keep_here))
        url_links = notionread.drive_links([props for p, props in rows if p in {w["page_id"] for w in widen_here}])
        if url_links:
            lines.append("Drive links in their properties: %s." % ", ".join(url_links[:20]))
        lines.append("Shown only: --apply widens them." if not run["apply"] else
                     "Each row to widen takes this Access through notion-update-page, with \"allow_async\": false; the guard reads the Access and Sensitive this query returned.")
        return _cap(lines)
    return ""
