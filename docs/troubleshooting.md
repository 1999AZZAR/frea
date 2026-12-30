# Troubleshooting Frea

[Quick start](../README.md#quick-start) · [Coordinator](coordinator.md) · [Configuration](configuration.md)

## Check the active setup

Run these in a shell from the same project directory where you started Frea. They do not send a model prompt or start a worker.

```sh
frea --help
frea persona
frea agents status
frea hela profiles
```

Inside the TUI, use `/status`, `/mode` and `/agents status` to check the current session. A separate shell command does not inherit flags from an already running session.

## Worker problems

| Symptom | What to check |
|---|---|
| Backend says Local | Check that `hc` or `herdr-core` is on PATH. Run `frea agents templates`. Fix any broken templates and restart Frea. |
| A CLI is detected but has no route | Create a [matching HC template](coordinator.md#set-up-one-worker). Check its name against the configured list and any environment override. |
| A worker cannot start another agent | Frea disables model delegation inside an HC terminal to avoid recursion. Start the coordinator in a separate terminal. |
| The route is ambiguous | Preview with `/agents route TASK`, then name one enabled template with `/coordinate @reviewer TASK`. |
| Project jobs appear empty | Use the same working directory and HC session that started the job. Frea filters by directory label. |
| A worker stopped reporting progress | Check the terminal for a login prompt or a workspace trust dialog. Confirm that the child CLI supports HC status reporting. |

## Recover after a timeout

A timeout does not prove the task failed. Retrying immediately can duplicate edits or charges.

1. Run `/agents jobs` and find the terminal address.
2. Read its recent output with `/agents read t1`, replacing `t1` with that address. Use `hc attach t1` in a shell if you need to interact directly.
3. If the worker is idle, use `/agents send t1 Summarize the result`. If you need to stop it, use `/agents interrupt t1`.
4. Review the project changes before retrying. Interrupting a worker cannot undo completed writes.

## Permissions, models and usage

- **Unexpected auto-approval.** Enter `/mode ask`. Restart with `frea --ask` to override config. Check `auto_approve` and the startup flags. Each external harness controls its own permissions.
- **Native commands unavailable.** If connected to Codex or Gemini CLI, enter `/agent frea` first. Direct CLI login does not supply an API key for native model calls.
- **Usage is missing.** Check `/usage` for the fraction of responses with measurements. Missing prices do not imply free calls. A positive `turn_tokens` setting stops further tools when a provider omits usage.
- **A saved chat is missing.** Return to the original project directory and check `XDG_STATE_HOME`. Only conversations explicitly saved with `/save NAME` survive exit.

## HeLa is offline

Run `frea hela profiles` and `frea hela status`. With multiple profiles, try `frea hela --hela-profile minimal status` using an installed profile name. Check `FREA_HELA_PREFIX` and the `/mcp` toggle. After changing the environment, restart Frea and run `/hela doctor` to approve a read-only Mitosis probe. See the [HeLa guide](hela.md) for installation and workspace details.
