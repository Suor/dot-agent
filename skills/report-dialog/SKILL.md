---
name: report-dialog
description: Work with a local report.html whose items carry a dialog with the user (their notes, Claude's replies). TRIGGER when the user says they left notes/messages in a report, asks to answer or act on them, or asks for a report with notes.
---

# Reports with dialogs

Reports are a local standalone `report.html`, never Artifacts, in Russian. Only a report that asks for it is bilingual
(the bbm mods' bug and suggestion reports): every visible text in `data-en`, ru default, `?lang=en`.

A new report starts from `template.html` here: a working page with everything below (notes and server sync, «↩ N»,
the keys, images in replies, in-place refresh, cards with ↑/↓); its comments say what to replace. A report built from
data regenerates it with a script (e.g. `~/projects/bbm/mods/_scripts/feedback_report.py`, which made the template).

## Page

- Items of a big topic are grouped into panes (cards) with ↑/↓ to move one first/last; the order is shared, kept in
  the server's `prefs` (localStorage only for a file:// page). An item is one line (id, chips, title); the rest opens
  on a click.
- A status is a chip `st-*` in the item's line, its words defined per topic (open, fixed, not a bug, postponed,
  watching…); a fix not yet shipped gets `st-fixed st-unrel` («исправлен, не выпущен»). A severity chip goes next to it.
- A card's count line and bar are computed from its items' status chips by `cards.html`, which the server puts into
  every page with the `st-*` chip looks (a status's colour, bar segment and order are its one `st-*` rule there), so
  they follow every status change, live. A page opened as a file has neither. A button left of a card's ↑↓ sorts its
  items by number, reversed, or by status (the rule's `--sort`, which orders the bar too), remembered per viewer and card.
- Item ids are stable (topic prefix + number) and kept with the data; a `#id` link opens every enclosing `<details>`.
- «раскрыть все» / «свернуть все» in the header; a click on an open item's text folds it (delayed, so a double-click
  or a selection doesn't); a double-click on a card's header widens it to two columns, remembered per viewer.

A floating bar in the bottom-right corner holds «↩ N», the count of items with an unread reply (hidden at 0; a click
opens the enclosing `<details>` and scrolls the first one's unread reply to the centre; Alt+↓ does the same, Alt+↑ collapses every `<details>`), and, in server mode, the
Send button. Reference code: `~/ideco/_retro/report.html` (`updateUnread`). Ctrl+Enter in a note box sends at once.

## Storage

Each item (e.g. a bug, by a stable id) has a thread: the user's messages and Claude's replies by time. A user message
is fixed once taken into work or answered; only text after that is editable. Thread states on the item's marker and
in the header counts: ✎ new, ↗ sent (server mode), ⏳ in progress (taken), ↩ answered unread, ✓ read (marked when the reply is seen).

- `localStorage['<prefix>-thread']`: `{id: [{text, ts}]}` — the user's messages, only in their browser.
- `<script type="application/json" id="note-replies">` in the page: `{id: [{re, q, text, textEn, ts}]}` — Claude's
  replies; `re` = ts of the user message answered, `q` = its text.
- `<script type="application/json" id="note-taken">` in the page: `{id: [{ts, q}]}` — the user's messages Claude has
  read and taken into work; the page fixes them like answered ones until the reply comes.
- `localStorage['<prefix>-read']`: `{id: ts of the last reply read}`; set by the page when a reply is seen.

The bbtest report uses the prefix `bbreport`; its notes script documents the formats in its first lines.

## Server mode

`server.py` here serves reports with their dialogs kept on the server; its docstring has the API. One process on
port 8790 serves every report registered in `~/.config/report-dialog/sites/<name>.json`
(`server.py add <name> --path /<slug> --report … --data <dir> --root <dir>`, `server.py remove <name>`); `/` lists
them with their dialogs' states. `connect` starts the server unless it runs: it matters only while a session listens.
Site paths may nest (`/hackmack/ICS-1` under `/hackmack`); the longest match serves the request.
A card with `data-dialog-api="<site>/api"` keeps its items' dialogs on that site, so one page can sum up several
sites and each message still reaches its own site's owner.

- `<data>/dialog.json` `{thread, replies, taken, read, prefs}` replaces both the localStorage keys and the inline blocks:
  the server puts its replies and taken into the page it serves. It is seeded from the page's blocks on `add`; after
  that the inline blocks of that report are ignored.
- `prefs` holds the page's shared settings (pane order), written through `/api/sync` `{prefs: {key: value}}`.
- The page writes every edit to localStorage first, under keys prefixed with the API path, and syncs it to the server;
  its «Отправить (N)» button marks the pending messages `sent` and appends one line per message to
  `<data>/events.jsonl`: `{"type": "sent", id, ts, text, at}`.
- The server takes a message itself once the owner's transcript shows the model got it: typed into its pane, or
  printed by `connect`/`watch` and read; `replies.py --store <data>/dialog.json REPLIES` replies; the page shows both
  within 5 s.
- A sent message's line shows how far it got: ✓ отправлено, ✓✓ доставлено (printed or typed into the pane),
  ✓✓ прочитано (taken), ✓✓ в работе (taken and the owner seen working since, kept until the reply), with «сессии нет»
  next to it while the owner session is gone.
- Messages left in a file:// page's localStorage stay in that origin: read them as below and POST them to the
  site's `/api/import`.

## Connect

On "connect /<slug>" the session becomes the site's owner, refused while another live session owns it: `server.py connect <slug>` records it in
`<data>/owner.json` and prints the backlog, sent messages not yet taken or answered, as `events.jsonl` lines under a
«New messages on …» heading; act on them.

- `--via claude` (default outside herdr): then run `server.py watch <slug>` as a background Bash; it exits printing new messages,
  re-run it after acting on each batch. Exit 3 means another session owns the site: stop.
- `--via herdr` (default in a herdr pane): the server types new messages into the pane with `herdr agent prompt` at once, even mid-turn (Claude Code queues it); works
  for any agent herdr recognizes. `--pane <id>` makes another pane's agent the owner instead of the caller.
  A message waits while the human has text typed in Claude's input box; the page says so at the message.
- While the owner is gone, messages queue for the next `connect`; `/` shows "no session" or "session … ended", the
  page marks sent messages, a typed note and Send with «сессии нет». `server.py disconnect <slug>` drops the owner.

## Reading the user's messages (file mode)

From the user's yandex-browser, in a background tab (see the `browser` skill): `Target.createTarget` with
`background: true`, `Runtime.evaluate` of the thread key, close the tab. Unanswered = messages with no reply whose
`re` is their ts. Save a copy under the project's `work/`. Or the user pastes the page's "copy" export.
Right after reading, write them to `#note-taken` so they stop being editable.

## Acting

Each unanswered message is a request or a question: fix, investigate or answer it — in subagents, verified the
project's usual way, nothing committed unless asked. Details go to the project's docs (e.g. `FOUND_BUGS.md`), not
into the reply.

What acting changes on the page (an item's status, text, counts) shows in the open page within seconds, as replies
do: regenerate it at once, and a served page refreshes such parts in place without a reload, keeping open items and
notes; a new or removed item or card reloads it, keeping open items and scroll (reference: `~/projects/bbm/mods/_scripts/feedback_report.py`, the in-place sync script).

## Replying

One reply per answered message, appended to its item's list in `#note-replies` with `re` and `q` set; a new reply to
an already answered message rewords it in place and keeps its `ts`. Can't answer in full at once: an interim reply
(`replies.py --interim`, `interim: true`) says what you did, whom you passed it to and when the answer comes; the
message stays ⏳ in progress until the closing plain reply, which is appended once it is resolved. Write them with `replies.py` here (its
docstring has the formats); `--take` writes `#note-taken`. `report_shot.py` here screenshots the page over CDP.

Text per the `writing` skill, "PR review replies": one sentence, first person, past tense — «Починил: …»,
«Не баг: …», «Посмотрел: …»; a question gets a direct answer, plus at most one short question back when a decision
is the user's. Russian in `text`; `textEn` only on a bilingual page.

Everything about an item goes in its reply — results, numbers, tables, questions for the user — not in the chat: in
this mode the user reads the page, not the session. `|`-rows in a reply render as a table.

Asked to show something, show it in the reply: `![alt](path)` renders the image inline, path relative to the report
(served under `<site>/f/`); never a bare link to an image. The page builds the `<img>` via DOM, as the server rewrites
every literal `src` attribute (reference: `patch_notes` in `~/projects/bbm/mods/_scripts/feedback_report.py`).
A reply with several points puts each on its own line as `1)` / `-`; the page renders them as a list, its `li` reset
to `display: list-item` (an item's own `li` styles, e.g. a grid, would squeeze it).

Never write the user's localStorage. When testing the page against it, back up the keys first and restore them
exactly; check the page headless with `agent-browser`.
A served page shares its state with the reader through `dialog.json`: a headless check that scrolls to a reply marks
it read, one that clicks ↑/↓ reorders the reader's cards (`prefs`). Back up `read` and `prefs` before it, restore them after,
and don't click controls that write `prefs`. Each change to the page's code reloads the reader's open tab: batch such changes,
don't make one just to test; the page keeps their open items and scroll across that reload.
