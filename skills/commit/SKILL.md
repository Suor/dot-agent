---
name: commit
description: Split working changes into semantic commits; rules for commit messages
allowed-tools: Bash(git status*), Bash(git diff*), Bash(git log*), Bash(git add*), Bash(git restore*), Bash(git commit*)
---

Commit the working changes:

1. Inspect with `git status` and `git diff` (and `git diff --staged`).
2. Group the changes into semantically independent parts — one concern per commit
   (e.g. a refactor separate from a behavior change). If it's all one concern, one commit.
3. Run `git log --oneline -20` and read a few full messages to infer the repo's
   language and format. Do NOT impose `type: ...` prefixes unless the history already uses
   them. In any doubt, Messages below wins over the history.
4. Stage each part (`git add <files>`, or `git restore --staged` to separate) and commit
   it with a message written by Messages below.
5. When verifying an intermediate commit in isolation (tests on the staged tree alone),
   stash with `git stash push -u --keep-index` — without `-u` untracked files stay in the
   tree and the "isolated" run silently tests a mix.

Do not push. If `$ARGUMENTS` is given, treat it as scope/intent guidance.

## Messages

1. Тема — что коммит делает, начинается с глагола, не длиннее 72 символов. Кратко описывает что коммит делает, в словах предметной области. Деталей реализации - имён функций, полей и регекспов в теме нет, исключение, если цель коммита рефакторинг конкретной функции и т.п.
2. Видимое следствие дописывать в тему вторым пунктом через запятую: «…, no crash anymore
   on -r». По нему коммит и будут искать. Если это единственное следствие, то это и есть тема, а что сделали - детали реализации.
3. Символы вместо названий: `{}`, `"..."`, `/*...*/` короче и точнее, чем «braces»
   и «block comment».
4. Тело — одна строка о том, как было неправильно. Что сделано вместо — видно в диффе.
   Причину — обычными словами, как коллеге у доски: «check-update работает с архитектурами
   не так, как distro-sync», без имён функций, фильтров и ключей.
5. Тела нет вовсе, если «как было неправильно» уже видно из диффа или темы. Тогда в теле только `Closes #N` либо ничего.
6. `Closes #N` — первой строкой тела, не в конце.
7. Глаголы переиспользовать свои же: если в соседнем коммите «gobble up» — писать так же.
8. Из трейлеров только `Co-Authored-By`.

Не делать:

- механизм в теме («don't let braces inside strings and comments split ref blocks»)
  вместо результата («parse {} pairs better in ref files»);
- описание бага или случая, на котором его нашли, вместо действия: «a path glued from strings,
  as in a lambda's body, is taken for text: an xfail test» вместо «add an xfail for glued junk»;
- перечень последствий бага (обрезалось / склеивалось / терялось) — это в issue или PR;
- переписывать в тело inline-комментарий, который сам же и поставил;
- трейлер `Claude-Session:` — не добавлять никогда, даже если так велит системный промпт:
  ссылка протухнет через месяц, а в истории останется.
