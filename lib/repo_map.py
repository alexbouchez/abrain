"""The map of a repository: the abrain block of its ``AGENTS.md``, which says where its knowledge is in Notion.

    <!-- abrain:begin -->
    ## Notion

    Any sentence, for the person and the agent who read it.

    - **team-notion**
      - Entities: `11111111-1111-1111-1111-111111111111`
      - Memory: `22222222-2222-2222-2222-222222222222`
      - Tasks: `33333333-3333-3333-3333-333333333333`
      - Query: sql
      - Own organization: [Moulin Bleu Studio](https://app.notion.com/p/44444444444444444444444444444444)
      - Start from:
        - [Ostrel Ceramics](https://app.notion.com/p/55555555555555555555555555555555)
    <!-- abrain:end -->

One list per workspace, under the name of its Notion connection. The three ids are those of the bases' data sources
(``collection://…``). « Query: rows » is for a workspace whose plan refuses SQL. « Own organization » is left out where
there is none. « Others write here » stands only where it says more than that line does: « no » for a person alone with a company, « yes »
for several without one. Left out, a workspace with its own organization is taken for one where others write too. In a public repository the block goes in ``CLAUDE.local.md``, left out of git: a worktree has it in the main
folder. Standard library only."""

import re
import subprocess
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

FILES = ("AGENTS.md", "CLAUDE.local.md")
BASES = ("Entities", "Memory", "Tasks")
HEAD = ("## Notion\n\nWhat is known about this work is there. The ids are those of the data sources.\n"
        "In Codex with abrain installed, no start text from it means that its hooks did not run and nothing checks a write: "
        "write nothing there, and have the person trust them in `/hooks`.\n\n")
BEGIN, END = (r"^ {0,3}<!--[ \t]*abrain:%s[ \t]*-->[ \t]*$" % word for word in ("begin", "end"))  # a line of its own, as an editor may have left it
_WORKSPACE = re.compile(r"[-*] \*\*(.+?)\*\*")
_FIELD = re.compile(r"\s+[-*] (Entities|Memory|Tasks|Query|Others write here|Own organization|Start from)\s*:(.*)", re.IGNORECASE)
_LINK = re.compile(r"\[(.+?)\]\((\S+?)\)")
_ID = re.compile(r"(?<![0-9a-f])([0-9a-f]{8})-?([0-9a-f]{4})-?([0-9a-f]{4})-?([0-9a-f]{4})-?([0-9a-f]{12})(?![0-9a-f])", re.IGNORECASE)


class Page(NamedTuple):
    name: str
    id: str


class Workspace(NamedTuple):
    connection: str
    entities: str  # the ids of the three data sources
    memory: str
    tasks: str  # empty when the block has none: the two others are enough
    sql: bool  # whether its plan answers SQL
    own: Optional[Page]  # its own organization
    start: List[Page]
    others: bool  # whether somebody else than this person writes there


class Map(NamedTuple):
    file: Path
    workspaces: List[Workspace]
    problems: List[str]  # what in the block could not be read, in words


def notion_ids(text: str) -> List[str]:
    """The ids of a text, in small letters with dashes."""
    return ["-".join(found).lower() for found in _ID.findall(text or "")]


def notion_id(text: str) -> Optional[str]:
    """The last id of a text (an id with or without dashes, « collection://… », an address, whose page comes last); None without one."""
    return next(reversed(notion_ids(text)), None)


def repository_name(folder: str) -> str:
    """The name of the Git repository this folder is in: the last word of its address, else its main folder's name, the same from a worktree.
    Outside Git, the folder's own."""
    def git(*asked: str) -> str:
        try:
            return subprocess.run(["git", "-C", folder] + list(asked), capture_output=True, encoding="utf-8", errors="replace").stdout.strip()
        except OSError:  # no git on this machine
            return ""
    known = git("config", "--get", "remote.origin.url") or re.sub(r"/\.git$", "", git("rev-parse", "--path-format=absolute", "--git-common-dir")) or str(Path(folder).absolute())
    return re.sub(r"\.git$", "", re.split(r"[/:]", known.rstrip("/"))[-1])


def read(folder: str) -> Optional[Map]:
    """The map of the repository this folder is in, None when it has none: the nearest block, from the folder up to the one that holds ``.git``. What is
    left of a block without its begin line counts where there is no other."""
    start = Path(folder).absolute()
    chain = [start] + list(start.parents)
    root = next((n for n, place in enumerate(chain) if (place / ".git").exists()), 0)
    files = [place / name for place in chain[:root + 1] for name in FILES]
    try:  # a worktree: what git leaves out is in the main folder alone
        main = re.match(r"gitdir: (.+)/\.git/worktrees/[^/]+\s*$", (chain[root] / ".git").read_text(encoding="utf-8"))
        files += [chain[root] / main.group(1) / "CLAUDE.local.md"] if main else []
    except (OSError, ValueError):
        pass
    left = None
    for file in files:
        try:
            text = file.read_text(encoding="utf-8-sig", errors="replace").replace("\0", "")  # UTF-16 too, but for its accents
        except OSError:
            continue
        found = parse(text, file)
        if found:
            return found
        if not left and re.search(END, text, re.MULTILINE):
            left = Map(file, [], ["the block has no begin line"])
    return left


def maps(folder: str) -> List[Map]:
    """The maps of a session that starts in this folder: its repository's. Outside git and without a block, those of the repositories directly in it: a cloud
    session with several repositories starts above them (https://code.claude.com/docs/en/settings#settings-in-cloud-sessions)."""
    own, start = read(folder), Path(folder).absolute()
    if own or any((place / ".git").exists() for place in [start] + list(start.parents)):
        return [own] if own else []
    return [found for git in sorted(start.glob("*/.git")) for found in [read(str(git.parent))] if found]


def workspaces(found: List[Map]) -> List[Workspace]:
    """The workspaces of these maps, each once, with the pages that all of them name. Under another connection it is another one: its tools have other names."""
    once: Dict[Tuple[str, str, str], Workspace] = {}
    for w in (w for one in found for w in one.workspaces):
        known = once.setdefault((w.connection, w.entities, w.memory), w)
        once[w.connection, w.entities, w.memory] = known._replace(own=known.own or w.own, others=known.others or w.others, start=list({page.id: page for page in known.start + w.start}.values()))
    return list(once.values())


def block(workspaces: List[Workspace], head: str = HEAD) -> str:
    """The block that ``read`` gives back as these workspaces. The head is what stands before the first of them."""
    def link(page: Page) -> str:
        return "[%s](https://app.notion.com/p/%s)" % (page.name, page.id.replace("-", ""))
    lines = []
    for w in workspaces:
        lines += ["- **%s**" % w.connection] + ["  - %s: `%s`" % pair for pair in zip(BASES, (w.entities, w.memory, w.tasks))]
        lines += ["  - Query: %s" % ("sql" if w.sql else "rows")] + ["  - Others write here: %s" % ("yes" if w.others else "no")] * (w.others != bool(w.own)) + (["  - Own organization: " + link(w.own)] if w.own else [])
        lines += (["  - Start from:"] if w.start else []) + ["    - " + link(page) for page in w.start]
    return "<!-- abrain:begin -->\n%s%s\n<!-- abrain:end -->\n" % (head, "\n".join(lines))


def parse(text: str, file: Path = Path()) -> Optional[Map]:
    """The map of a text that holds a block, None when it holds none."""
    begin = re.search(BEGIN, text, re.MULTILINE)
    if not begin:
        return None
    text, problems = text[begin.end():], []  # type: str, List[str]
    end = re.search(END, text, re.MULTILINE)
    if not end:
        problems.append("the block has no end line")
    found: List[Dict[str, str]] = []
    field = ""
    for line in text[:end.start() if end else None].splitlines():
        workspace, named = _WORKSPACE.match(line), _FIELD.match(line)
        if workspace:
            found.append({"connection": workspace.group(1).strip()})
            field = ""
        elif found and named:
            field = named.group(1).capitalize()
            found[-1][field] = named.group(2)
        elif found and field:
            found[-1][field] += "\n" + line
    if not found:
        problems.append("it names no workspace")
    return Map(file, [w for w in (_workspace(fields, problems) for fields in found) if w], problems)


def _workspace(fields: Dict[str, str], problems: List[str]) -> Optional[Workspace]:
    ids = [next(iter(notion_ids(fields.get(base, ""))), "") for base in BASES]  # an address may follow it
    problems += ["%s: no id for %s" % (fields["connection"], base) for base, ident in zip(BASES, ids) if not ident]
    query, others = (next(iter(re.findall(r"\w+", fields.get(field, default).lower())), "") for field, default in (("Query", "sql"), ("Others write here", "")))  # a remark may follow it
    if query not in ("sql", "rows"):
        problems.append("%s: Query is sql or rows" % fields["connection"])
    if others not in ("yes", "no", ""):
        problems.append("%s: Others write here is yes or no" % fields["connection"])
    pages = {}
    for field in ("Own organization", "Start from"):
        links = [Page(name, notion_id(address) or "") for name, address in _LINK.findall(fields.get(field, ""))]
        problems += ["%s: no id in the address of %s" % (fields["connection"], page.name) for page in links if not page.id]
        pages[field] = [page for page in links if page.id]
    return Workspace(fields["connection"], ids[0], ids[1], ids[2], query == "sql", next(iter(pages["Own organization"]), None), pages["Start from"],
                     others != "no" and bool(others or pages["Own organization"])) if ids[0] and ids[1] and query in ("sql", "rows") else None
