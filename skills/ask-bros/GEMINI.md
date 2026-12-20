# Gemini — снят из ask-bros

Как запускался, чтобы вернуть одной строкой в SKILL.md.

- Launch: `gemini --skip-trust --allowed-tools "run_shell_command(git log)" "run_shell_command(git diff)" "run_shell_command(git show)" "run_shell_command(git blame)" -p "$(cat $QFILE)"` (without the allowlist every shell call needs confirmation, which non-interactive mode auto-denies)
- Output: drop the deprecation warnings (including the `--allowed-tools` one) and "Ripgrep is not available" line at the top.
- If gemini fails with a "trusted directory" error, the `--skip-trust` flag should already cover it; if not, fall back to `GEMINI_CLI_TRUST_WORKSPACE=true gemini -p ...`.
- `--allowed-tools` is deprecated (removal in 1.0); when it goes, move the same git allowlist to a Policy Engine rule.
