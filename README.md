# Frea — A personal AI orchestrator

**One persona. Many agents. One interface.**

![Blotcat as Frea conducting a model on trumpet, HeLa tools on violin, and Herdr agents on drums](assets/frea-illustrations/01-frea-orchestra.png)

Frea coordinates models, tools, and agents through a unified persona. Your chosen provider runs the model, HeLa supplies MCP tools, and optional Herdr Core (`hc`) manages sub-agent terminals. Local tools run with your OS permissions.

[Quick start](#quick-start) · [Coordinator](docs/coordinator.md) · [Configuration](docs/configuration.md) · [TUI gallery](docs/assets/frea/README.md) · [Troubleshooting](docs/troubleshooting.md)

## Quick start

From the repository root, use Python 3.13 and Bash. If you already have a provisioned virtual environment, skip creation and installation.

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
export PATH="$PWD/src:$PATH"
frea --help
frea --ask
```

Inside Frea, open `/connect` to select a provider and `/status` to verify the active model. The default uses `OPENROUTER_API_KEY`. Set your [provider credential](docs/configuration.md#native-model) before launching chat. You can browse menus and run `frea agents status` without a model key.

The PATH change lasts for this shell. To keep it, add the absolute path of the checkout’s `src` directory to PATH in your shell profile. Run `frea --ask` from the project you want to work on. The launcher uses Frea’s virtual environment and preserves your working directory. Local tools and workers can access files with your OS permissions.

## Native agents and split terminals

Use `frea split opencode+hela shell` to open [OpenCode with selected HeLa tools](docs/hela.md#opencode-with-hela) beside a shell. See [how Frea coordinates HC, OpenCode and tmux](docs/meta-harness.md).

Open `/harness` in Frea to install or sign in to OpenCode, Claude Code, Codex or Gemini CLI. Use `/spawn` for one terminal or `/split` to build a tiled view. These commands also work directly from your shell without a Frea model key.

```bash
frea harness
frea spawn codex
frea split opencode claude shell
frea split shell shell
```

Split view needs Herdr Core and tmux. Press **Ctrl+B**, then **D** to detach. [Installation, login and resuming panes](docs/terminal.md#native-agent-workspaces)

Use `/tasks` for the [shared project board](docs/coordinator.md#shared-tasks) and live HC status. Preview [automatic HeLa routing](docs/hela.md#automatic-routing) with `/hela route TASK`.

## Choose a workflow

| Goal | In the terminal UI |
|---|---|
| Let Frea plan the work | Ask a question or describe the task in plain language |
| Preview a worker choice | `/agents route Review this diff` |
| Send a task to a specific HC worker first | `/coordinate @reviewer Review this diff` |
| Start a background job and read it yourself | `/agents run reviewer Review this diff`, then `/agents read t1` using the returned address |
| Work directly in an external session | `/connect codex` or `/connect gemini`, then `/agent frea` to return |
| Browse HeLa tools | `/hela tools` |
| Save and restore native conversations | `/save NAME` and `/sessions` |

**New to delegation?** Start with the [one-worker walkthrough](docs/coordinator.md#set-up-one-worker). Frea discovers installed HC templates at startup. Without HC, native conversations and local tools still work. Explicit `/coordinate` requests require a worker.

**Check permissions before delegating.** Use `/mode` to choose Ask, Coordinator or YOLO. Passing `--templates` with matching templates can enable automatic delegation. Add `--ask` to review requests. YOLO also approves native shell, file and MCP calls. See the [permission rules](docs/configuration.md#permissions).

## Guides

- [Terminal, persona and sessions](docs/terminal.md) · [36 screenshots](docs/assets/frea/README.md)
- [Coordinator and background workers](docs/coordinator.md)
- [HeLa installation and diagnostics](docs/hela.md)
- [Configuration, routing and automation](docs/configuration.md)
- [Troubleshooting](docs/troubleshooting.md)

## Development

```sh
python -m pip install -r requirements-dev.txt ruff==0.6.9
ruff check .
pytest --deselect tests/test_commands.py::test_handle_slash_command_skills --deselect tests/test_providers.py::test_get_vault_secret_live
```

These exclusions match CI. The two tests depend on local skills and vault access.
