# A page too long for one fetch

Read when a fetch returns, in place of the page, the file it was saved to: the page is over Claude Code's size limit. It is read in that file, then edited like any other.

1. The file is a JSON object whose `text` holds the page. Print that `text` to a scratch file (`jq -r .text`) and read it in parts, to its end.
2. Send `update_content` on the passages that change, each `old_str` copied from it; for a compiled truth, `old_str` is the whole text of the section, character for character. `replace_content` would erase what you missed.
3. Fetch again before changing a passage twice.
