---
name: changelog
description: |
  Draft new CHANGELOG or DEVLOG entries from the changes since the last release or entry.
  TRIGGER: "update CHANGELOG", "write a devlog entry", drafting release notes.
  SKIP: commit messages and PR text (`writing`, `pr`).
---

Draft entries for the changes not yet in the log:

1. Collect: commits since the last release tag or log entry (`git log --oneline <tag>..`),
   uncommitted changes, and what the top of the log already says.
2. Only what differs from the last release: a fix to something added after it is part of that
   thing, not an entry. Check against the tag when unsure.
3. Group first: related commits make one feature, one line. Several distinct parts go after a
   colon: `- skills for lizards: poison weapons, the last one gets Last Stand`. Don't
   over-consolidate: separate things are separate lines, not halves of one line joined by a comma.
4. Write for the project's audience:
   - a dev tool: name the feature as in the code, `translate getKilledString()`, `walk ... dir ...`;
   - anything for players: what the player sees and enjoys, informal, no implementation.
5. Each line `- <verb> ...`: terse, what it does now, no syntax, examples, mechanism or
   consequences retold. Lowercase start, no dot at the end.
6. Abstract the minor ones into their purpose: `updated russian pack`,
   `updated TRANSLATING instructions, split away russian specific part`. Drop the trivial.
7. Order from bigger to smaller, fixes last. Category headers (`Extractor:`, `Фиксы:`, `Доки:`,
   `Тулинг:`) only as the log already uses them, or when two or more items fit one.
8. Language, wording and headers as in the entries below.

Placement: new lines go above the user's topmost section (`NEXT`, `DONE` or a dated one); never
edit, reorder or merge into the user's lines and never write `DONE`. A line that duplicates or is
covered by theirs is not added. Older entries are not touched.
