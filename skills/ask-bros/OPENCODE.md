# GLM и Kimi через opencode — сняты из ask-bros

Были недоступны на момент снятия. Как запускались, чтобы вернуть одной строкой в SKILL.md.

- GLM: `opencode run -m opencode-go/glm-5.2 --agent plan "$(cat $QFILE)"`
- Kimi: `opencode run -m opencode-go/kimi-k2.7-code --agent plan "$(cat $QFILE)"`
- Output: drop the `> plan · <model>` header and the `→ <Tool> ...` tool-call lines (the agent may read files first); the answer is the prose after them.
- opencode's `plan` agent already permits read-only shell without extra flags.
