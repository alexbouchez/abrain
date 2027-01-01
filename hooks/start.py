#!/usr/bin/env python3
"""The start text: where the knowledge of the repository is in Notion, given when a session starts, after a compaction, and to a subagent.

It is made from the block of ``AGENTS.md`` alone (``lib/repo_map.py``): a hook at the start reaches no Notion. Without a block, nothing is said.
Standard library only."""

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))

import hosts  # noqa: E402
import repo_map  # noqa: E402

# Claude Code puts a text of more than 10,000 characters in a file the agent is not told to read (https://code.claude.com/docs/en/hooks#json-output);
# Codex does so past about 2,500 tokens of four bytes (https://learn.chatgpt.com/docs/hooks#large-hook-output).
LIMIT = 10000
PAGE = "<page id>"

# The neighbours of a page, as one text of one line per page. Two bases, one column of the text each: an answer in rows stops at 100. A sub-memory whose parent
# is in the same answer is named on the parent's line; one whose parent is not, as when it is in the Trash or hidden from this person, has its own line.
AROUND = """WITH E AS (SELECT url u,Name a,Type t,Description d,Links l<OF E>),\
M AS (SELECT url u,Name a,Description d,ifnull(Links,'') l,ifnull(Entity,'') e,ifnull(Parent,'') p<AUTHOR>),\
me AS (SELECT * FROM (SELECT u,l n,'' p<OF NONE> FROM E UNION ALL SELECT u,e||l,p<OF M> FROM M) WHERE u LIKE '%'||replace(?1,'-','')),\
r AS (<ACCESS>SELECT 1 o,t k,a,d,E.u FROM me,E WHERE instr(n,E.u) \
UNION ALL SELECT 2,iif(instr(me.p,M.u),'parent memory',iif(instr(M.l,me.u),'memory of '||ifnull(replace(x.a,'|','/'),'?'),'memory'))<BY>,M.a,\
ifnull(M.d,'?')||ifnull(' [sub-memories: '||(SELECT group_concat(q.a<UNDER>,'; ') FROM M q WHERE instr(q.p,M.u))||']',''),M.u FROM me,M LEFT JOIN E x ON instr(M.e,x.u) \
WHERE (instr(M.e||M.l||M.p,me.u) OR instr(me.p,M.u)) AND NOT EXISTS (SELECT 1 FROM M q WHERE instr(M.p,q.u) AND q.u<>M.u AND instr(q.e||q.l,me.u))) \
SELECT group_concat(ifnull(k,'?')||' | '||ifnull(a,'?')||' | '||replace(ifnull(d,'?'),char(10),' ')||' | '||substr(u,-32),char(10)) around FROM (SELECT DISTINCT * FROM r ORDER BY o,k,a)"""
ALONE = {"<AUTHOR>": ' FROM [collection://<MEMORY>]', "<BY>": "", "<OF E>": " FROM [collection://<ENTITIES>]", "<OF NONE>": "", "<OF M>": "", "<ACCESS>": "", "<UNDER>": ""}

# Where others write too, three things more, of which nothing is said as long as nobody has filled « Access »:
# whose each memory is, who the page asked about is open to, and which of its memories are not open to the same people. « Created by » is filled by Notion, a robot's being
# « bot-… ». It is read with « Access », in one column « author~access », joined to an empty row of these names, which answers for the fields that a workspace has
# not, prepared for one person or before 1.1: no value is equal to NULL, so the row never matches, and the workspace's own fields are taken where it has them. Notion refuses it under a name of its own in the WITH. An id is told by its end: Notion now begins the ids of the accounts made on the same day alike.
NONE = " NATURAL LEFT JOIN (SELECT NULL [Created by],NULL Access)"
SHARED = {"<AUTHOR>": ",[Created by]||'~'||ifnull(Access,'') c FROM [collection://<MEMORY>]" + NONE,
          "<BY>": "||iif(M.c NOT LIKE '%~'||me.s,' (closed: stays out of open pages)','')||iif(M.c LIKE '%user-%'<OTHERS>,' by user '||substr(M.c,instr(M.c,'~')-12,12),'')",
          "<UNDER>": "||iif(q.c NOT LIKE '%~'||me.s,' (closed)','')",
          "<OF E>": ",nullif(Access,'') s FROM [collection://<ENTITIES>]" + NONE, "<OF NONE>": ",s", "<OF M>": ",nullif(substr(c,instr(c,'~')+1),'')",
          "<ACCESS>": "SELECT 0 o,'Access' k,'open to' a,s d,u FROM me WHERE s>'' UNION ALL "}
OTHERS = " AND M.c NOT LIKE '%<ME>~%'"


def people(host):
    """{what the names of a connection's tools begin with: the user id of the person signed in there}, as notion-get-self last said on this machine."""
    try:
        return dict(json.loads(Path(hosts.data_folder(host) or os.devnull, "people.json").read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return {}


def query(workspace, me=""):
    """[the input of each call that gives the neighbours of a page]: one, or two where SQL is refused. ``me`` is the user id of the person, whose own memories
    are not marked; without it, all those that a person wrote are."""
    entities, memory = "collection://" + workspace.entities, "collection://" + workspace.memory
    if workspace.sql:
        filled = dict(SHARED if workspace.others else ALONE, **{"<OTHERS>": OTHERS if me else "", "<ME>": me[-12:], "<ENTITIES>": workspace.entities, "<MEMORY>": workspace.memory})
        text = AROUND
        for place, words in filled.items():  # in this order: some words hold a place
            text = text.replace(place, words)
        return [{"mode": "sql", "data_source_urls": [entities, memory], "params": [PAGE], "query": text}]

    def pointing(base, shown, *fields):
        value = {"type": "exact", "value": "https://app.notion.com/p/" + PAGE}
        return {"mode": "rows", "data_source_url": base, "filter_properties": shown, "limit": 100, "filter": {"type": "group", "operator": "or", "filters": [
            {"type": "property", "property": field, "propertyType": "relation", "operator": "relation_contains", "value": value} for field in fields]}}
    return [pointing(entities, ["Name", "Type", "Description"], "Links"), pointing(memory, ["Name", "Description", "Entity", "Parent"] + ["Created by"] * workspace.others, "Entity", "Links")]


def start_text(maps, host, payload, names=True):
    repositories = list(dict.fromkeys(repo_map.repository_name(str(found.file.parent)) for found in maps))
    page, me = lambda p: "%s (%s)" % (p.name, p.id.replace("-", "")), people(host)
    lines = ["What is known about this work is in Notion: entities, their memories, and the links between them.",
             "Load the skill abrain:memory before you answer or prepare anything about a client, a project, a person, a deal, our own organization, a mission, money or health, to find which repository a work belongs to, and to memorise.",
             "A task starts with the ready query of its workspace, in place of notion-get-context, which does not know these bases: its input as it stands, with the id of a page in place of %s." % PAGE +
             " It gives one line for each neighbour: type | name | description | id. With the id of a line, it gives its [sub-memories: …]." * any(w.sql for w in repo_map.workspaces(maps)),
             "For what is written there: %sLast repo is %s%s." % ("Origin and Last session are %s, " % payload["session_id"] if payload.get("session_id") else "", " or ".join(repositories),
                                                                            ", whichever the work is for" if repositories[1:] else "")]
    shared = [w for w in repo_map.workspaces(maps) if w.others]
    unknown = [w.connection for w in shared if not me.get(hosts.tool_name(host, w.connection, ""))]
    if shared:
        lines += ["« by user … » marks another person's memory%s. Its facts and decisions hold here: say whose they are, by the name that notion-get-users gives. Its tastes and ways of working are theirs alone: they stay out of what you do for your person." %
                  ("; yours too, until notion-get-self is called once" + ("" if len(unknown) == len(shared) else " in " + ", ".join(unknown)) if unknown else "")]
    if host == "claude" and repo_map.workspaces(maps)[1:]:  # it loads a tool of Notion when it is asked for
        lines += ["Load the notion-query-data-sources of one workspace at a time, first the one the question points to: each costs 8,000 tokens."]
    if not names:
        lines += ["The entities to start from are listed in %s." % " and ".join(str(found.file) for found in maps)]
    for w in repo_map.workspaces(maps):
        lines += ["", "## %s%s" % (w.connection, " (shared)" * w.others)]
        if w.own:
            lines.append("Own organization: %s" % page(w.own))
        if w.start and names:
            lines.append("Entities to start from: %s" % "; ".join(map(page, w.start)))
        lines.append("Bases: " + ", ".join("%s collection://%s" % base for base in zip(repo_map.BASES, (w.entities, w.memory, w.tasks)) if base[1]))
        lines.append("Ready query: %s%s" % (hosts.tool_name(host, w.connection, "notion-query-data-sources"),
            "" if w.sql else ", with the id of an entity, without dashes, in the first input, then in the second. The first gives its entities, the second its memories. "
            "An answer with a `next_cursor` is cut: the same call with it as `start_cursor`, inside `data`, gives the rest." +
            " « Created by » is the author of a memory; where it is refused, leave it out, and abrain:init adds the field." * w.others))
        lines += [json.dumps({"data": call}, ensure_ascii=False) for call in query(w, me.get(hosts.tool_name(host, w.connection, ""), ""))]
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
