# Terminal guide

[Quick start](../README.md#quick-start) · [Screen gallery](assets/frea/README.md) · [Coordinator](coordinator.md)

## Connections

A native provider supplies inference while Frea manages the persona and tools. A direct external session hands the conversation to another CLI. Return with `/agent frea` to coordinate workers again.

| Command | What happens |
|---|---|
| /connect codex | Starts Codex app-server over stdio. Uses the current CLI account if present. Otherwise follow the ChatGPT sign-in link |
| /connect codex device | Requests device sign-in when signed out. Open the verification page in your browser and enter the displayed code there |
| /connect gemini | Starts Gemini CLI with --acp. Sign in through the CLI first or use a method advertised by the agent with /connect gemini METHOD |
| /connect openai | Selects gpt-4o using OPENAI_API_KEY. API billing is separate from ChatGPT access |
| /connect openrouter | Selects openrouter/auto using OPENROUTER_API_KEY |
| /agent | Opens the same picker as /connect |
| /disconnect | Closes the external client and returns to Frea. The underlying CLI account stays signed in |

Install [Codex CLI](https://github.com/openai/codex) or [Gemini CLI](https://github.com/google-gemini/gemini-cli) separately on PATH for the relevant connector. The adapters are experimental. Authentication, models, limits and tool policies depend on the installed CLI and your account. Never paste keys, login links or device codes into chat. Use the CLI's own account controls to change accounts. External processes run in the current directory with a limited set of environment variables. They can still access files and their own settings. Review workspace trust and agent permissions before connecting.

## Working in the TUI

- **Enter** sends. **Esc then Enter** inserts a newline. The editor grows to six lines. Use **PgUp/PgDn** to scroll and **Ctrl+O** to fold a card.
- **/status** shows the active provider or external connection. Token and quota information is shown when reported by Codex. **/model** opens the picker. Switching local models clears the session. Explicit gateway model identifiers include `zen/MODEL` and `kilo/MODEL`. Unknown local model IDs may resolve to OpenRouter. Check /status before sending private material.
- **/clear** clears the screen. **/new** starts a fresh conversation. **/resume** switches to the previous conversation within the same connection if supported. Local history stays in memory unless explicitly saved. Frea sends up to 20 prior successful user/assistant messages. **/compact** trims local history to ten messages. External agents manage their own context.
- **Ctrl+C** during work requests cancellation. External interruption closes the connection. Local network reads may wait for the next chunk or timeout. Background jobs can outlive a turn. Cancellation cannot undo completed changes. While idle Ctrl+C clears your draft or exits if empty.
- Review permission prompts with PgUp/PgDn. **N** rejects, **Y** approves once. Local writes, shell execution and MCP calls require approval by default. External agents decide which operations require a request. Frea declines unsupported permission requests.
- **/help**, **/skills**, **/mcp**, **/expand**, **/collapse** and **/exit** provide additional controls.

## Agents, snapshots and usage

- **/agents** refreshes project terminal status every three seconds while open. Filter by name or status, then select a terminal to inspect its output. With delegation enabled, Frea suggests a matching role for common English and Indonesian review, research, coding and testing requests. The model decides whether to delegate. Existing approvals still apply.
- **/save NAME** saves a new plaintext snapshot of completed native turns under `$XDG_STATE_HOME/frea/sessions` (default `~/.local/state/frea/sessions`). Choose a new name for each snapshot. Avoid saving sensitive conversations. **/sessions** lists snapshots for the current directory. **/sessions NAME** asks before restoring into the current model and persona. **/resume** returns to the prior conversation when available.
- **/usage** shows native provider token and cost totals since launch, including intermediate model calls. Coverage counts identify missing measurements. External CLI and sub-agent usage is excluded. Wide terminals show reported tokens in the footer (`+` means partial coverage) and cost when fully reported.

## Personalize Frea

Run `src/frea persona` or use **/persona** to see the active directory and filenames. A fresh setup creates `~/.config/frea/persona/IDENTITY.md` (under `$XDG_CONFIG_HOME` when set). Edit it and use **/persona reload** to start a fresh context. The native loop keeps the same persona when switching model providers. Connecting a separate Codex or Gemini CLI hands control to that CLI until **/agent frea**.

Frea reads `IDENTITY.md`, `SOUL.md`, `USER.md`, `RTK.md` and `AGENTS.md` in order. These instructions go to the selected model provider. Keep secrets out of them. `FREA_PERSONA_DIR` overrides the config directory. Existing installations can keep using `~/agent_persona` until the config persona is populated.

## Display settings

Edit `tui.json` in the Frea configuration directory and restart. Use this example for the default animation settings.

```json
{
  "motion": "normal",
  "animation_fps": 8,
  "stream_interval_ms": 50
}
```

Use reduced or off for static activity labels. Streaming still updates the answer. Frame rate is capped at 15 and the flush interval is bounded to 20–200 ms. Non-interactive runs use the local agent without TUI animation or external sign-in.

## Piped sessions

Use `/mode` to inspect permissions and `/mode ask` or `/yolo off` to revoke automatic approval. Select elevated permissions at startup with `--coordinator` or `--yolo`. Piped input cannot raise permissions or answer native confirmation prompts. Invalid permission commands, unknown commands and failed model switches stop the stream with exit code 2.

Use `/usage`, `/agents status`, `/agents history`, `/agents jobs` and `/agents route TASK` for inspection. Both `/new` and a successful model switch clear conversation history and forget reusable HC workers. The original terminals remain available in Herdr.

## Command output limits

Foreground shell tools keep the first 32 KiB of each output stream. Background jobs keep the latest 32 KiB of combined output and mark earlier output as truncated. Frea retains the 64 most recently finished jobs in memory. Running jobs stay available until they finish. Redirect output to a file when you need the full log.

## Native agent workspaces

Use `/harness` to check what's on PATH. Choose a missing CLI to review and confirm a global npm installation, or choose an installed CLI to open its sign-in flow. Install Node.js and npm first if using this installer. You can also install a vendor's CLI yourself. Frea detects changes on PATH each time the menu opens.

| Name | npm package | Sign-in flow |
|---|---|---|
| opencode | opencode-ai | opencode auth login |
| claude | @anthropic-ai/claude-code | claude auth login |
| codex | @openai/codex | codex login |
| gemini | @google/gemini-cli | Gemini's first-run account chooser |

For example, run these commands from a terminal to install and open OpenCode. Skip installation if the CLI is already available.

```sh
frea harness install opencode
frea harness login opencode
frea spawn opencode
```

Each CLI owns its credentials, approvals, billing and conversation. Complete login in the vendor interface. Frea does not send its chat history or persona to these panes. Native CLIs can access your workspace and environment. Frea's Ask and YOLO settings do not control them. Use `/coordinate` with configured HC templates for model-directed delegation.

### Tiling and returning

Install [Herdr Core](https://github.com/herdrdev/herdr-core) and [tmux](https://github.com/tmux/tmux/wiki/Installing) on PATH. A single `/spawn` uses HC when available and otherwise runs directly until the CLI exits. Split view uses a separate tmux server displaying interactive HC terminals. No HC templates are required.

Type `/split`, select each pane in order, then choose **Open split**. You can repeat a choice. The available space in your terminal limits how many panes fit.

| In Frea | From your shell |
|---|---|
| `/spawn claude` | `frea spawn claude` |
| `/split codex shell` | `frea split codex shell` |
| `/split codex codex shell` | `frea split codex codex shell` |
| `/split shell shell` | `frea split shell shell` |
| `/split t1 t2` | `frea split t1 t2` |

Click a pane or press Ctrl+B followed by an arrow to focus it. Ctrl+B then z toggles zoom. Ctrl+B then d closes the tiled view and returns to Frea. In a single HC view, use Ctrl+\ to detach. Inside another tmux session, send Ctrl+B twice to reach the inner prefix.

Detached programs can continue working and spending quota while HC stays alive. Run `hc ls` in your shell to check live addresses, including after a partial launch failure. Reopen one with `/spawn t1`, or mix existing addresses and new panes with `/split t1 shell`. Exit programs normally to finish them. Use `hc kill t1` only when you intend to terminate that program.
