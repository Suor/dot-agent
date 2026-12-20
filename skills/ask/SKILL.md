---
name: ask
description: Answer only, change nothing
disable-model-invocation: true
---

The user wants an answer, not action. Answer the question ($ARGUMENTS, or the rest of the message) and stop.
Read-only tool calls are fine.

`/ask` inside a message of several points covers only the point it's attached to: answer that one, and do the
other points as asked.
