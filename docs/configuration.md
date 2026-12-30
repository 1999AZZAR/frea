# Configuration reference

[Quick start](../README.md#quick-start) · [Terminal settings](terminal.md#display-settings) · [Worker setup](coordinator.md)

Frea reads `~/.config/frea/config.json`, or `$XDG_CONFIG_HOME/frea/config.json` when set. Use `-c PATH` for a different native run configuration. Persona files and display settings still use their own locations. Restart after editing.

## Native model

The default model is `openrouter/auto`. Use `-m MODEL` for one launch. Supply the matching credential through the environment before starting Frea. Keep keys out of project files, saved conversations and shell history.

| Provider | Environment variable |
|---|---|
| OpenRouter | `OPENROUTER_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| Gemini API | `GEMINI_API_KEY` |
| Groq | `GROQ_API_KEY` |
| OpenCode | `OPENCODE_API_KEY` |
| Kilo | `KILO_API_KEY` |

## Worker routing

Merge the following section into your existing config. The names refer to installed HC templates. The example restricts the available templates and prefers Claude for reviews, with a second choice if the Claude template is absent.

```json
{
  "coordinator": {
    "templates": ["codex", "claude", "gemini", "reviewer"],
    "routes": {
      "coder": ["codex"],
      "reviewer": ["claude", "reviewer"],
      "researcher": ["gemini"],
      "tester": ["codex"]
    },
    "max_agents": 3,
    "turn_tokens": 0,
    "reuse": true
  }
}
```

Routes prefer the first available matching template, then the role name. The defaults prefer Codex or OpenCode for coding, Claude for review, Gemini for research, and a tester template for testing. An ambiguous explicit request needs `@TEMPLATE` when several templates are available. Missing HC or an empty catalog leaves ordinary local tools available. Frea will not resubmit a task after uncertain delivery.

`max_agents` limits each turn to 1–3 child tasks including parallel batches. A positive `turn_tokens` stops further tool calls when measured native usage reaches the threshold or the provider omits usage. This is a checkpoint after each response. A single response can exceed it, and child quotas are separate. Zero disables it.

Frea can reuse an idle worker from the same project, template and conversation. A reused worker retains context, and its recent terminal output can be returned to the native provider. Starting a new conversation clears these associations. Herdr terminals can continue running independently. Set `reuse` to false for fresh workers.

### Template selection

Frea uses the first supplied setting in this order.

1. `--templates reviewer,researcher` for this process.
2. `FREA_HC_TEMPLATES` as a comma-separated environment variable.
3. `coordinator.templates` as an array in the config file.
4. Valid installed templates reported by HC.

An empty list disables model delegation. Explicit lists restrict the model’s choices. Manual HC commands can still use other installed templates. Run `/agents status` in the active TUI to verify session-specific settings. A separate `frea agents status` invocation reads its own environment and default config.

## Permissions

The default is Ask. Passing a nonempty matching list via **`--templates` selects Coordinator** unless another mode or configured auto-approval takes priority. A template list supplied by the environment or config alone keeps Ask. Setting `auto_approve` to `true` enables YOLO. An explicit mode flag overrides the config.

| Flag | Native model requests |
|---|---|
| `--ask` | Ask before sensitive tools and delegation, overriding config |
| `--coordinator` | Automatically approve enabled Herdr tasks. Keep native shell, writes and MCP calls subject to approval |
| `--yolo` (also `-y` or `--yes`) | Automatically approve all native tool requests, including shell commands, file changes, MCP and enabled delegation |

```sh
frea --coordinator --templates reviewer,researcher
frea --yolo --templates reviewer,tester -p "Review the diff and check test coverage in parallel"
```

**/yolo on** asks once before switching. **/yolo off** or **/mode ask** restores normal approvals immediately. The footer shows elevated modes. Changes last across chats and model switches until you change mode or exit. They do not rewrite config. External CLI permissions and direct **/hela** and **/agents** commands keep their own confirmation rules.

`--templates` overrides `FREA_HC_TEMPLATES`. Use your own installed template names. A child runs with its own permissions and can modify files or spend quota even in Coordinator mode. With two or more enabled templates, Frea can call `delegate_team` for independent tasks. Use separate files or read-only tasks because children share the workspace. One batch approval in Ask covers all listed jobs. Partial failures preserve completed reports. Inspect **/agents list** before retrying.

## Automation

```sh
frea --ask -m gpt-4o -p "Explain this repository"
frea --ask --templates reviewer -p "/coordinate @reviewer Review the diff"
```

Batch mode prints the final answer and exits. Ask can prompt for input when a tool requires confirmation. Use a trusted directory and choose a policy suitable for the available input stream. External CLI sign-in is interactive.
