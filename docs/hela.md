# HeLa tools

[Quick start](../README.md#quick-start) · [Troubleshooting](troubleshooting.md)

## Install and select a runtime

Frea's local agent detects one managed [HeLa MCP](https://hela.my.id/) stdio runtime in `$XDG_DATA_HOME/hela/installations/*-runtime` (default `~/.local/share/hela/installations/*-runtime`). HeLa provides tools and keeps its own workspace and memory. Your selected chat provider stays active. Codex and Gemini CLI manage their own MCP settings.

For a fresh machine, follow the [official installation guide](https://github.com/Hela-Ecosystem/hela-mcp-ecosystem/blob/master/docs/installation.md). From the HeLa ecosystem checkout, the lightweight profile tested here uses

```sh
node setup.mjs --mode runtime --profile minimal --client skip --non-interactive --without-model --without-system-deps
```

Restart Frea and use **/mcp** to toggle hela-runtime or **/status** to inspect registered tools. Tool calls require confirmation unless you enable auto-approval. Tool definitions and results can be sent to the active model provider. Frea does not install software during startup or pass model API keys to the discovered process.

- If several profiles are installed or the prefix is custom, set `FREA_HELA_PREFIX` to an absolute installation directory containing .hela-install.json.
- Set `FREA_HELA_PREFIX=off` to skip hela-runtime. An explicit HeLa MCP entry takes precedence over automatic discovery. HTTP and incomplete installations are skipped.
- With no installation, Frea runs normally without HeLa.

## Work directly with HeLa

After the [quick start](../README.md#quick-start), try these commands without a model or API key.

```sh
frea hela profiles
frea hela status
frea hela doctor
frea hela tools mitosis
frea hela inspect hela_mitosis_list_mcp_servers
frea hela run hela_mitosis_list_mcp_servers '{}'
```

Run `frea --hela-profile minimal` to start a chat that requires this managed profile. Use `frea hela --hela-profile minimal status` to select it for a direct command. A missing required profile stops startup. With no profile flag, Frea works standalone if no single runtime is selected.

In the TUI, **/hela** shows both workspace paths and tool counts. **/hela profiles** lists installed profiles. **/hela tools** opens a searchable picker. Selecting an item shows its schema and prepares an editable JSON command. Direct calls require confirmation even when the local agent uses --yes. Their results stay outside model history. Only run tools you trust. A connected runtime can list cached tools even if a cell needs additional permissions to start.

Use **frea hela doctor** or **/hela doctor** to check the connection and approve one read-only Mitosis probe. The diagnostic hides the returned server list. A successful probe verifies only Mitosis. If it fails, check the runtime workspace and data directory permissions.

In chat, Frea exposes a local `hela_search` function. The agent can search by cell or keyword and load up to eight matching tool definitions at a time. Each search replaces the previous selection. The next user turn starts with a fresh selection. Search reads the registered catalog locally. Actual calls go through the normal approval policy.

## OpenCode with HeLa

Choose **OpenCode + HeLa** in `/spawn` or `/split`. For a side-by-side workspace, run the following from your shell after installing OpenCode, HC and tmux.

```sh
frea hela status
frea split opencode+hela shell
```

In OpenCode, check `/mcp` for the **frea** server. Try asking it to use `frea_search` for “mitosis time” and then use `frea_hela_mitosis_get_current_time` for UTC. Approve calls in OpenCode. A model account is needed for chat. Plain `opencode` panes retain their usual configuration.

### Select what a pane can call

The default bridge exposes catalog search and a timezone clock. Search returns up to eight names with descriptions and an enabled flag per page. Search never grants execution. Use an empty list for discovery only, or choose up to eight exact names from `frea hela tools`. Inspect the inputs and side effects first. The selection replaces the default for new processes.

```sh
frea hela tools time
frea hela inspect hela_mitosis_convert_time
FREA_HELA_TOOLS='' frea spawn opencode+hela
FREA_HELA_TOOLS=hela_mitosis_get_current_time,hela_mitosis_convert_time frea spawn opencode+hela
```

The bridge requires one enabled managed runtime. Choose a profile with `FREA_HELA_PROFILE` when needed. Custom server overrides, unknown names and wildcards are rejected. Existing running panes retain their original selection. To use the same surface from another trusted MCP client, configure an absolute path to `src/frea` with arguments `hela serve` and require approval in that client. This command speaks newline-delimited MCP over stdio and returns text results.

**Trust boundary.** Frea injects a process-local OpenCode configuration and requests `ask` for `frea_*`. It leaves user and project files untouched. Keep the server name `frea` free. If `OPENCODE_CONFIG_CONTENT` is already set, configure the server in your existing settings instead. The MCP bridge enforces the tool list but does not display confirmation prompts. The client owns approvals. Its shell, existing MCP servers and other permissions remain independent. Each pane starts its own runtime process and can share the same HeLa data. Avoid concurrent writes to the same resources. Never grant a broad dispatcher or shell tool on the assumption that its name restricts its effects.

## Automatic routing

Native Frea matches explicit tool names and common English and Indonesian phrases against the connected catalog at the start of each turn. It preloads up to three matching schemas. For example, `Jam berapa di Tokyo?` suggests the clock and `cek fakta` suggests the fact checker. Unmatched requests retain `hela_search`. Preview the selection with `/hela route Jam berapa di Tokyo?` or `frea hela route "Jam berapa di Tokyo?"`.

Routing does not execute tools or change approvals. The model chooses whether to call them. OpenCode's bridge keeps its explicit allowlist. To share project tasks with that client, see [shared tasks](coordinator.md#shared-tasks).
