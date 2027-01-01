# Closing a brain by default

On a Business or Enterprise plan. Once, by a person with full access to the page that holds the bases, in the Notion app: no connection sets a share or a rule, or shows one. Give these steps in the person's language, a few at a time, and wait for their word after each. The names in their app may differ a little.

1. **The fields**: `Access` on Entities, Memory and Tasks, `Created by` on Memory. `abrain:init` adds those that are missing.
2. **Close the page that holds the bases**: Share, then both ways in. The general access goes from everyone in the workspace to the people invited alone. The members of the teamspace, on their own line, go to no access. With one of the two left, everybody still reads everything. The bases follow the page.
3. **The rules**, on each base: Share, Advanced, page access, add a rule. The form starts at « Can edit », and offers the author, « Created by », even on a base that has no such field.

   | Base | On the field | Level |
   |---|---|---|
   | Entities, Memory | `Access` | Can comment |
   | Memory | `Created by` | Can edit |
   | Tasks | `Access`, and `Created by` | Can edit |

   At « Can comment », nobody opens a page further, nor reads its past wording.
4. **The right to create**, on Memory and Tasks, for those who work there, a group of the team rather than each name: Share, the name, « No access » with the switch that lets them create pages. A new share starts at full access: the level is set before it is sent. Not on Entities: whoever does not see the closed cards would make a second one.
5. **What everybody reads**: the card of our own organization and its memories take that group in `Access`, by « Open » of this skill. The page « AGENTS WITHOUT ABRAIN » is shared with the whole workspace, to read.

When the person says that it is done, write it where the next agent looks, with `notion-update-data-source` on each of the three bases: `"statements": "ALTER COLUMN \"Access\" SET PEOPLE COMMENT 'Who may open it, besides its author and whoever has full access. Empty: nobody. The rules of Notion rest on it.'"`. The values stay.

Done when somebody else, or a second account of the person, has been refused a card that nobody opened to them. Until then say that it was not checked.
