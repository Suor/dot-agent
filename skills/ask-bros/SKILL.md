---
name: ask-bros
description: Ask other coding-agent CLIs (currently Codex) the same question in parallel and summarize their answers. Use when the user wants second/third opinions on a design call, recommends "ask the bros", or you want independent perspectives on a non-trivial decision.
---

# Ask the bros for advice

The user wants independent opinions from the bros on the question in `$ARGUMENTS`. The only bro now is Codex;
Gemini is parked in `GEMINI.md`, GLM and Kimi in `OPENCODE.md` next to this file.

## Steps

1. **Frame the question.** If `$ARGUMENTS` is a fully-formed question, use it verbatim. If it's terse or context-dependent (e.g. "ask the bros about this approach"), draft a self-contained prompt that includes:
   - What the user is trying to decide.
   - Constraints and context the bros need (relevant code, behavior, environment).
   - Reference repo files by path ("read docs/X.md") instead of inlining their content — all CLIs run in the project dir and read files themselves; they can also inspect history with read-only git (`git log`, `git diff`, `git show`).
   - **No options, no leanings.** Never list candidate solutions, your own recommendation, or which way
     you lean — that anchors every bro to your framing and defeats the point of asking. Give the problem,
     the constraints and the facts, and let each reach its own approach. An approach already rejected goes
     in as a constraint with its reason, not as one item of a menu.
   - Explicit request for a recommendation + short rationale.
   - "Answer in bullet points, no preamble" to keep responses tight.

   Show the drafted prompt to the user only if it's ambiguous or you're unsure about scope — otherwise proceed.

2. **Write the prompt** to `ask_bros_question.txt` in your scratchpad directory (the session-specific path from your system prompt) via the Write tool. Below `$QFILE` stands for that full path.

3. **Launch all CLIs in parallel** with `run_in_background: true`. Send all Bash calls in a single message so they run concurrently.

   - Codex: `<skill-dir>/codex-latest.sh astra --sandbox read-only --skip-git-repo-check -o "$(dirname $QFILE)/codex_answer.txt" "$(cat $QFILE)" < /dev/null` (the script runs `codex exec` on the newest listed `*-astra` model, Codex having no alias for it; `sol` works the same; `--skip-git-repo-check` is needed outside git repos; `-o` writes the final answer alone to that file, next to `$QFILE` in the scratchpad; the stdin redirect keeps it from blocking on an open stdin)

4. **Wait for all task-notifications.** Do NOT poll the output files — the harness re-invokes when each finishes.

5. **Read the output files** (the paths come from the task-notification messages).

   Strip the CLI noise:
   - Codex: read the `codex_answer.txt` written by `-o` — it holds the answer alone, nothing to strip. The stdout log is only for diagnosing a failed run.

6. **Summarize for the user.** Keep it under ~400 words:
   - Each bro's recommendation and one-line rationale.
   - One or two sentences on where they agree, where they diverge.
   - Optionally: an extra opinion of yours if the bros' suggestions raise something they missed.

## Notes

- If some of the CLIs are missing on the host (`which codex` fails) — say so, run the available ones, and skip the rest.
- Codex (`--sandbox read-only`) already permits read-only shell without extra flags.
- Don't pipe the prompt as a shell argument directly — write to the temp file first. Shell quoting on long multi-line prompts is fragile.
