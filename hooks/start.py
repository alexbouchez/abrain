#!/usr/bin/env python3
"""The start text: where the knowledge of the repository is in Notion, given when a session starts, after a compaction, and to a subagent.

It is made from the block of ``AGENTS.md`` alone (``lib/repo_map.py``): a hook at the start reaches no Notion. Without a block, nothing is said.
Standard library only."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import hosts  # noqa: E402
import repo_map  # noqa: E402

# Claude Code puts a text of more than 10,000 characters in a file the agent is not told to read (https://code.claude.com/docs/en/hooks#json-output);
# Codex does so past about 2,500 tokens of four bytes (https://learn.chatgpt.com/docs/hooks#large-hook-output).
LIMIT = 10000
PAGE = "<page id>"

# The neighbours of a page, as one text of one line per page. Two bases, one column of the text each: an answer in rows stops at 100.
AROUND = """WITH E AS (SELECT url u, "Name" a, "Type" t, "Description" d, "Links" l FROM "collection://<ENTITIES>"), \
M AS (SELECT url u, "Name" a, "Description" d, "Links" l, "Entity" e, "Parent" p FROM "collection://<MEMORY>"), \
me AS (SELECT u, l n, NULL p FROM E WHERE u LIKE '%'||replace(?1,'-','') UNION ALL SELECT u, coalesce(e,'')||coalesce(l,''), p FROM M WHERE u LIKE '%'||replace(?1,'-','')), \
r AS (SELECT 1 o, E.t k, E.a a, E.d d, E.u u FROM me, E WHERE instr(me.n, E.u) \
UNION ALL SELECT CASE WHEN instr(M.l, me.u) THEN 3 ELSE 2 END, CASE WHEN instr(me.p, M.u) THEN 'parent memory' WHEN instr(M.l, me.u) THEN 'memory of '||coalesce(x.a,'NO ENTITY') \
WHEN q.u IS NOT NULL THEN 'sub-memory of '||q.a ELSE 'memory' END, M.a, M.d, M.u FROM me, M LEFT JOIN M q ON instr(M.p, q.u) LEFT JOIN E x ON instr(M.e, x.u) \
WHERE instr(M.e, me.u) OR instr(M.l, me.u) OR instr(M.p, me.u) OR instr(me.p, M.u)) \
SELECT group_concat(coalesce(k,'NO TYPE')||' | '||coalesce(a,'NO NAME')||' | '||replace(coalesce(d,'NO DESCRIPTION'),char(10),' ')||' | '||substr(u,-32), char(10)) around FROM (SELECT DISTINCT * FROM r ORDER BY o, k, a)"""


def query(workspace):
    """[the input of each call that gives the neighbours of a page]: one, or two where SQL is refused."""
    entities, memory = "collection://" + workspace.entities, "collection://" + workspace.memory
    if workspace.sql:
        return [{"mode": "sql", "data_source_urls": [entities, memory], "params": [PAGE],
                 "query": AROUND.replace("<ENTITIES>", workspace.entities).replace("<MEMORY>", workspace.memory)}]

    def pointing(base, shown, *fields):
        value = {"type": "exact", "value": "https://app.notion.com/p/" + PAGE}
        return {"mode": "rows", "data_source_url": base, "filter_properties": shown, "limit": 100, "filter": {"type": "group", "operator": "or", "filters": [
            {"type": "property", "property": field, "propertyType": "relation", "operator": "relation_contains", "value": value} for field in fields]}}
    return [pointing(entities, ["Name", "Type", "Description"], "Links"), pointing(memory, ["Name", "Description", "Entity", "Parent"], "Entity", "Links")]


def start_text(maps, host, payload, names=True):
    repositories = list(dict.fromkeys(repo_map.repository_name(str(found.file.parent)) for found in maps))
    page = lambda p: "%s (%s)" % (p.name, p.id.replace("-", ""))  # noqa: E731
    lines = ["What is known about this repository's work is in Notion: entities, the memories kept with each, and the links between them.",
             "The skill abrain:memory is to be loaded before anything is answered or prepared about a client, a project, a person, a deal, our own organization, a mission, money or health, to find which repository a work belongs to, and to memorise.",
             "A task starts with the ready query below, in place of notion-get-context, which does not know these bases.",
             "For what is written there: %sLast repo is %s%s." % ("Origin and Last session are %s, " % payload["session_id"] if payload.get("session_id") else "", " or ".join(repositories),
                                                                            ", whichever the work is for" if repositories[1:] else "")]
    for w in repo_map.workspaces(maps):
        lines += ["", "## %s" % w.connection]
        if w.own:
            lines.append("Its own organization: %s" % page(w.own))
        if w.start:
            lines.append("Entities to start from: %s" % ("; ".join(map(page, w.start)) if names else "listed in %s" % " and ".join(str(found.file) for found in maps)))
        lines.append("Bases: " + ", ".join("%s collection://%s" % base for base in zip(repo_map.BASES, (w.entities, w.memory, w.tasks)) if base[1]))
        lines.append("Ready query, for the neighbours of %s: %s with this input%s, its id in place of %s. %s" % (
            "a page" if w.sql else "an entity", hosts.tool_name(host, w.connection, "notion-query-data-sources"), "" if w.sql else ", then with the second", PAGE,
            "One line each: type | name | description | id." if w.sql else "The id without dashes. The first gives its entities, the second its memories. "
            "An answer with a `next_cursor` is cut: the same call with it as `start_cursor`, inside `data`, gives the rest."))
        lines += [json.dumps({"data": call}, ensure_ascii=False) for call in query(w)]
    for found in (found for found in maps if found.problems):
        lines += ["", "The abrain block of %s is not whole (%s). The skill abrain:init puts it right." % (found.file, "; ".join(found.problems))]
    lines += ["", "What this subagent learns itself, written nowhere else, it memorises, unless its brief says otherwise; what the brief told it is for its caller to memorise."
              if payload["hook_event_name"] == "SubagentStart" else "What is learned or chosen in this work and written nowhere else is memorised as it comes, without being asked."]
    return "\n".join(lines)


def main(host):
    payload = json.load(sys.stdin.buffer)
    maps = repo_map.maps(hosts.session_folder(host, payload))
    if maps:
        text = start_text(maps, host, payload)
        if len(text.encode("utf-8")) >= LIMIT:
            text = start_text(maps, host, payload, names=False)
        json.dump({"hookSpecificOutput": {"hookEventName": payload["hook_event_name"], "additionalContext": text}}, sys.stdout)


if __name__ == "__main__":
    main(sys.argv[1])
