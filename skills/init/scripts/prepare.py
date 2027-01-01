#!/usr/bin/env python3
"""What the skill « init » needs exact. Nothing here reaches Notion: the agent does, with its own connection.

    prepare.py write <folder> --private | --public   puts the block, whose lines are given on the standard input, in the repository's files
    prepare.py query <Entities> <Memory> [--others]  the input of notion-query-data-sources that tries SQL; --others where others write too
    prepare.py guide --entities <id> <address> …     the text of the page for agents without abrain
    prepare.py version                               the « Guide version » that this text bears

Standard library only."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "hooks")]
sys.dont_write_bytecode = True  # the plugin's folder stays as it was installed

import hosts  # noqa: E402
import repo_map  # noqa: E402
import start  # noqa: E402

BLOCK = r"%s\n.*?%s(?:\n|\Z)" % (repo_map.BEGIN, repo_map.END)
OLD = r"^<!-- abrain setup v\d+ -->[ \t]*\n.*?^<!-- abrain setup end -->[ \t]*(?:\n|\Z)"  # the lines of 0.7.0
OWN = ("**Our own organization** is [%s](%s). Its memories (closing days, rates, ways of working) apply to every project, linked or not: "
       "run the query on it too when you plan or quote.")
IMPORT = re.compile(r"(?:^|\s)@(?:\./)?AGENTS\.md(?=\s|$)")


def find(pattern, text):
    return re.search(pattern, text, re.MULTILINE | re.DOTALL)


def without(pattern, text):
    """The text without these lines, nor the blank one before them."""
    return re.sub(r"(?:(?<=\n)\n)?" + pattern, "", text, flags=re.MULTILINE | re.DOTALL)


def load(path):
    """Bytes that are not UTF-8 go through as they are; ``save`` puts the file's own ends of line back."""
    return path.read_bytes().decode("utf-8-sig", "surrogateescape").replace("\r\n", "\n") if path.is_file() else ""


def save(path, text):
    """Written beside, then put in its place: a disk that is full takes nothing of the file away."""
    ends = b"\r\n" if path.is_file() and b"\r\n" in path.read_bytes() else b"\n"
    beside = path.with_name(path.name + ".abrain")
    try:
        beside.write_bytes(text.encode("utf-8", "surrogateescape").replace(b"\n", ends))
        if path.is_file():
            shutil.copymode(path, beside)
        os.replace(beside, path)
    except OSError as error:
        if beside.exists():
            beside.unlink()
        sys.exit("%s is as it was: %s" % (path.name, error.strerror))


def anyone_reads(address):
    """Whether a remote answers when git asks with no account of this machine. No answer, or no network, proves nothing."""
    found = re.match(r"(?:(?:https?|ssh|git)://(?:[^@/]*@)?([^/:]+)(?::\d+)?/|(?:[^@/:]+@)?([^/:]{2,}):(?!/))(.+)", address)
    if not found:  # a folder
        return False
    web = "https://%s/%s" % (found.group(1) or found.group(2), found.group(3))
    try:
        return subprocess.run(["git", "-c", "credential.helper=", "ls-remote", web, "HEAD"], capture_output=True, timeout=20, cwd=os.sep,  # out of the repository, whose own settings may hold an account
                              env={"PATH": os.environ.get("PATH", ""), "HOME": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def write(folder, given, public):
    def git(*asked):
        try:
            return subprocess.run(["git", "-C", folder] + list(asked), capture_output=True, encoding="utf-8", errors="replace")
        except OSError:  # no git on this machine
            return subprocess.CompletedProcess(asked, 127, "", "")
    root = Path(git("rev-parse", "--show-toplevel").stdout.strip() or folder).resolve()
    asked = repo_map.parse("<!-- abrain:begin -->\n%s\n<!-- abrain:end -->" % given)
    if asked.problems:
        sys.exit("; ".join(asked.problems))
    remotes = {line.split()[0]: line.split()[1] for line in git("remote", "-v").stdout.splitlines() if "(fetch)" in line}
    for name in () if public else ["origin"] if "origin" in remotes else remotes:  # the public project it is a private copy of is another repository
        if anyone_reads(remotes[name]):
            sys.exit("Nothing is written: anyone can read this repository at its remote « %s ». Give --public." % name)
    # An address followed to its end: CLAUDE.md may be another name of AGENTS.md, and is then one text with it.
    agents, claude, nested, local, ignore = ((root / name).resolve() for name in ("AGENTS.md", "CLAUDE.md", ".claude/CLAUDE.md", "CLAUDE.local.md", ".gitignore"))
    was = {path: load(path) for path in (agents, claude, nested, local, ignore)}
    now, target = dict(was), local if public else agents

    old = find(BLOCK, was[agents]) or find(BLOCK, was[local])
    head = re.match(r".*\n((?:(?![-*] \*\*| *<!--).*\n)*)", old.group(0)).group(1) if old else ""  # the person's own words before the lists
    block = repo_map.block(asked.workspaces, head if head.strip() else repo_map.HEAD)
    place = find(BLOCK, now[target]) or find(OLD, now[target])
    if place:
        now[target] = now[target][:place.start()] + block + without(BLOCK, now[target][place.end():])
    else:
        now[target] += ("\n" if now[target].endswith("\n") else "\n\n" if now[target] else "") + block
    for path in now:
        now[path] = without(OLD, now[path] if path == target else without(BLOCK, now[path]))

    if public:
        kept_out = git("check-ignore", "-q", str(root / local.name)).returncode  # 0: git leaves it out; 1: git shows it, whatever .gitignore says of it before; else there is no git
        if git("ls-files", "--", str(root / local.name)).stdout:
            sys.exit("%s is in git and this repository is public: it leaves git first (git rm --cached), on the person's yes." % local.name)
        if kept_out == 1 or kept_out and local.name not in now[ignore].splitlines():  # as the last line, the one that git follows
            now[ignore] += ("\n" if now[ignore] and not now[ignore].endswith("\n") else "") + local.name + "\n"
        if was[agents] and not was[claude] and not was[nested] and not IMPORT.search(now[local]):
            now[local] = "@AGENTS.md\n\n" + now[local]  # beside a CLAUDE file, Claude Code reads AGENTS.md no more by itself: https://code.claude.com/docs/en/memory#agents-md
    elif claude != agents and not IMPORT.search(now[claude]):
        now[claude] = "@AGENTS.md\n" + ("\n" + now[claude] if now[claude].strip() else "")

    found = repo_map.parse(now[target])
    for path, text in now.items():  # a session would read it in place of this one, and in a public repository it stays published
        if [len(re.findall(mark, text, re.MULTILINE)) for mark in (repo_map.BEGIN, repo_map.END)] != [int(path == target)] * 2:
            sys.exit("Nothing is written: %s holds what is left of a block, without its begin or its end line. Take these lines out, then ask again." % path.name)
    if found.problems or found.workspaces != asked.workspaces:
        sys.exit("Nothing is written: the block would not be read back as given: a name breaks a line.")
    changed = [path for path in now if now[path] != was[path]]
    for path in changed:
        if root not in path.parents:
            sys.exit("Nothing is written: %s is outside the repository, where others read it too. Make %s a file of the repository, then ask again." % (path, path.name))
        if "\0" in now[path]:
            sys.exit("Nothing is written: %s is not in UTF-8. Save it so, then ask again." % path.name)
    for path in sorted(changed, key=lambda path: path != ignore):  # stopped half-way, it leaves no file that git would show
        save(path, now[path])
    kept = {line for text in now.values() for line in text.splitlines()}
    gone = [line + "\n" for text in was.values() for line in text.splitlines() if line.strip() and line not in kept]
    said = "\nTaken away:\n" + "".join(gone) if gone else ""
    return "Written in %s:\n%s%s" % (", ".join(str(path.relative_to(root)) for path in changed), block, said) if changed else "Nothing to change."


def query(entities, memory, sql=True, others=False):
    ids = [repo_map.notion_id(text) for text in (entities, memory)]
    if None in ids:
        sys.exit("One of the ids is not a Notion id.")
    return [json.dumps({"data": call}, ensure_ascii=False) for call in start.query(repo_map.Workspace("", ids[0], ids[1], "", sql, None, [], others))]


def calls(entities, memory, others):
    return [call.replace(start.PAGE, "PAGE_ID") for sql in (True, False) for call in query(entities, memory, sql, others)]


def version():
    """The plugin's, then the mark of the guide's own words, the same whatever fills them: a text changed without a new version is seen."""
    page = (ROOT / "pages" / "index.md").read_text(encoding="utf-8")
    return "%s-%s" % (hosts.PLUGIN["version"], hashlib.sha256("".join([page, OWN] + calls("0" * 32, "0" * 32, True)).encode("utf-8")).hexdigest()[:6])


def guide(asked):
    """pages/index.md with its placeholders filled. The ready query comes from the start text, which holds the one copy. What a person or an agent opens is a link,
    which Notion shows by its title; an id stands in the calls alone."""
    def address(given, source=""):
        ident = repo_map.notion_id(re.sub(r"[?#].*", "", given))  # the view it opens is not the database
        if not ident or ident == repo_map.notion_id(source):
            sys.exit("« %s » is not the address of a page or of a database." % given)
        return "https://app.notion.com/p/" + ident.replace("-", "")
    page, own = (ROOT / "pages" / "index.md").read_text(encoding="utf-8"), OWN % (asked.own[0], address(asked.own[1])) if asked.own else ""
    page = re.sub(r"(?s)\{\{#OTHERS\}\}(.*?)\{\{/OTHERS\}\}", r"\1" if asked.others else "", page)  # the marks that its query prints in such a workspace alone
    types = asked.types if re.search(r"\brepository\b", asked.types) else asked.types + ", repository"  # every workspace has it, one that was prepared before it once « init » has run
    values = dict(zip(("QUERY", "ROWS_ENTITIES", "ROWS_MEMORY"), calls(asked.entities[0], asked.memory[0], asked.others)), VERSION=version(), US_BLOCK=own,
                  LOCAL_SENTENCE=asked.sentence, TYPES=types, OTHERS="yes" if asked.others else "no", ENTITIES_DS=repo_map.notion_id(asked.entities[0]), MEMORY_DS=repo_map.notion_id(asked.memory[0]),
                  ENTITIES=address(*reversed(asked.entities)), MEMORY=address(*reversed(asked.memory)), TASKS=address(asked.tasks))
    return re.sub(r"\{\{(\w+)\}\}", lambda found: values[found.group(1)], page)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    writing = commands.add_parser("write")
    writing.add_argument("folder")
    seen = writing.add_mutually_exclusive_group(required=True)
    seen.add_argument("--public", action="store_true")
    seen.add_argument("--private", action="store_true")
    trying = commands.add_parser("query")
    trying.add_argument("entities")
    trying.add_argument("memory")
    trying.add_argument("--others", action="store_true")
    commands.add_parser("version")
    page = commands.add_parser("guide")
    for name in ("entities", "memory"):
        page.add_argument("--" + name, required=True, nargs=2, metavar=("<data source>", "<address of the database>"))
    for name in ("tasks", "types", "sentence"):
        page.add_argument("--" + name, required=True)
    page.add_argument("--others", action="store_true")
    page.add_argument("--own", nargs=2, metavar=("<name>", "<id>"))
    asked = parser.parse_args()
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")
    print(write(asked.folder, sys.stdin.read(), asked.public) if asked.command == "write" else guide(asked) if asked.command == "guide" else version() if asked.command == "version" else query(asked.entities, asked.memory, others=asked.others)[0])


if __name__ == "__main__":
    main()
