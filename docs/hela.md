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
