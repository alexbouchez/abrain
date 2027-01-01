# Somebody leaves

Their memories stay with the team: what was learned on a client is the company's. What is personal to them, and what was confided to them, is not.

## Before they go, with their own agent

1. This call counts and lists what they wrote. `notion-fetch` each:

```json
{"data": {"mode": "sql", "data_source_urls": ["collection://<Memory>"], "params": ["<their user id, with its dashes>"], "query": "SELECT count(*) n, group_concat(Name||' | '||ifnull(Description,'')||' | '||ifnull(Entity,'')||' | '||ifnull(Access,'closed')||' | '||url, char(10)) pages FROM [collection://<Memory>] WHERE instr([Created by], ?1)"}}
```

2. Show them in one table, and end your turn there:
   - **personal to them** (a taste, a wish, a way of working, their health, their private life) and **confided to them**: theirs to take out as they like, moved to a place of their own or deleted;
   - **a fact on a client or on the company** stays. One that they find sensitive, they may flag: a comment on it that mentions whoever runs the workspace, who decides;
   - the rest stays, without a word.
3. On their yes, act. Each deletion is asked of them again.

## Once they have gone, with the agent of whoever runs the workspace

1. `notion-get-users`, asked for their whole `user_id`, finds nobody. It answers the same of a guest: the person confirms that they have left.
2. The same list, read and sorted the same way. What is personal or was confided to them is proposed for deletion, or closed when somebody else still needs it. The person decides, on one table.
3. Their name leaves every `Access`: « Close » of [the skill](../SKILL.md), on everything that names them. Their open tasks go to somebody.
4. Their card, if they have one, says that they have left, and when.

From then on their memories are the whole team's to correct, as far as Notion lets them: in a brain closed by default, whoever has full access edits them, and the others comment. Each keeps their name on what they said.
