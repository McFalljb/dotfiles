---
name: vault-ingest
description: "Add a talk, paper, article, book or Inbox note to the local knowledge base: write a source card, fold what matters into a playbook, then sync and check."
version: 3
created_by: agent
status: active
locked: false
pinned: false
usage_count: 0
last_used_ts: 0
evidence: ""
---

# Add something to the knowledge base (`/skill:vault-ingest`)

Use this only when the user asks to add a resource, or to clear `Agents/Inbox/`. Paths are under `~/workspace/Notes/`.

1. **Check what is there.** `libsearch search "<topic>"`, and open what overlaps. Prefer improving an existing playbook to adding one.
2. **Get the primary text:** docs, paper, slides, transcript. No summaries of summaries. If a site blocks you, use an official mirror. Never bypass a CAPTCHA. Check that you have the whole text, and list what you could not read.
3. **Write the source card:** `Library/<Domain>/sources/<slug>.md`, or put a book in `books/`.
   - Frontmatter: `type: source`, `domain:`, `updated:`.
   - One idea per `##` section, because search returns sections. Put the words someone would search for in the heading.
   - Keep every number next to where it came from (slide, page or timestamp). Mark your own inference as such. For a preprint, note its version.
   - Pick a file name no other file has, including playbooks.
   - Don't call it `INDEX.md`, `README.md` or `log.md`: search leaves those out. It also leaves out sections that are only links or headings, and sections called "References", "Further Reading", "Primary Sources", "Related Source Cards" or "Source & Attribution".
   - Keep it under 16 KB. Do not file a mirror of a whole site as a card.
4. **Update the playbook:** `Library/<Domain>/topics/<topic>.md`, 3 to 10 KB.
   - A line earns its place if it prevents a real mistake or gives a number people get wrong. Replace old lines instead of adding below them.
   - No repo names, paths or project rules. Those belong in that repo's `docs/`.
   - Link the card.
5. **Check.** Run `libsearch sync` until it says "No problems." Then search for it the way someone who does not know the file would, twice, with `LIBSEARCH_NO_LOG=1`. The new file should be in the first three results. If not, fix its headings.
6. **Report** the files written or changed, what each playbook gained or lost, the result of the check in step 5, and anything you could not read. Show the lines you removed from a playbook.

For an Inbox note: merge what is new, then move the note to `~/Deckhand/archive/inbox/`. Never delete it. If it only concerns one repo, leave it and say which repo it belongs to.

## Error Recovery
- **`sync` prints ERROR or WARNING lines:** fix the ones about files you wrote. Report the others, and don't touch those files.
- **`sync` prints a line that starts with `libsearch:`:** the index was not updated. Report the line as it is.
- **The new file doesn't show up:** run `libsearch list <word>` to see whether it is indexed, then check its name and headings against step 3.
