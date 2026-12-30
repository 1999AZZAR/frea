# Frea — A personal AI orchestrator

**One persona. Many agents. One interface.**

![Blotcat as Frea conducting a model on trumpet, HeLa tools on violin, and Herdr agents on drums](assets/frea-illustrations/01-frea-orchestra.png)

Frea coordinates models, tools, and agents through a unified persona. Your chosen provider runs the model, HeLa supplies MCP tools, and optional Herdr Core (`hc`) manages sub-agent terminals. Local tools run with your OS permissions.

## Coordinate a task

Frea discovers Herdr Core and its installed templates at startup. It asks the native model to delegate specialist work through HC and to handle conversation and HeLa tools directly. Ordinary prompts still follow the model’s judgment. For a guaranteed HC attempt, use **/coordinate**. It sends the task to a worker first and passes the report to your model for synthesis. If the worker is unavailable or you decline, the explicit command stops.

```text
/agents status
/agents route Review the current diff
/coordinate Review the current diff
/coordinate @reviewer Check the error paths in src/tui.py
/agents jobs
/agents history
```

The route preview does not launch anything. **/agents status** distinguishes detected CLI binaries from usable template names. Authentication and status reporting belong to each harness. **/agents jobs** lists project terminals. **/agents history** shows the last 30 delegation outcomes in this conversation. The model can call `agent_status` for worker states without reading transcripts. For a background job that you manage directly, use `/agents run TEMPLATE TASK`.

### Configure routing

Add a `coordinator` section to `~/.config/frea/config.json`. Replace the example template names with your own.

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

## Choose how much Frea can do on its own

Start in a trusted directory. Use **/mode** to pick a policy, or pass a startup flag. Discovery uses Ask by default. Providing a trusted list with the `--templates` flag selects Coordinator unless overridden by a mode flag or configured auto-approval.

| Flag | Native model requests |
|---|---|
| `--ask` | Ask before sensitive tools and delegation, overriding config |
| `--coordinator` | Automatically approve enabled Herdr tasks. Keep native shell, writes and MCP calls subject to approval |
| `--yolo` (also `-y` or `--yes`) | Automatically approve all native tool requests, including shell commands, file changes, MCP and enabled delegation |

```sh
src/frea --coordinator --templates reviewer,researcher
src/frea --yolo --templates reviewer,tester -p "Review the diff and check test coverage in parallel"
```

**/yolo on** asks once before switching. **/yolo off** or **/mode ask** restores normal approvals immediately. The footer shows elevated modes. Changes last across chats and model switches until you change mode or exit. They do not rewrite config. External CLI permissions and direct **/hela** and **/agents** commands keep their own confirmation rules.

`--templates` overrides `FREA_HC_TEMPLATES`. Use your own installed template names. A child runs with its own permissions and can modify files or spend quota even in Coordinator mode. With two or more enabled templates, Frea can call `delegate_team` for independent tasks. Use separate files or read-only tasks because children share the workspace. One batch approval in Ask covers all listed jobs. Partial failures preserve completed reports. Inspect **/agents list** before retrying.

## Inside the terminal

- **/agents** refreshes project terminal status every three seconds while open. Filter by name or status, then select a terminal to inspect its output. With delegation enabled, Frea suggests a matching role for common English and Indonesian review, research, coding and testing requests. The model decides whether to delegate. Existing approvals still apply.
- **/save NAME** saves a new plaintext snapshot of completed native turns under `$XDG_STATE_HOME/frea/sessions` (default `~/.local/state/frea/sessions`). Choose a new name for each snapshot. Avoid saving sensitive conversations. **/sessions** lists snapshots for the current directory. **/sessions NAME** asks before restoring into the current model and persona. **/resume** returns to the prior conversation when available.
- **/usage** shows native provider token and cost totals since launch, including intermediate model calls. Coverage counts identify missing measurements. External CLI and sub-agent usage is excluded. Wide terminals show reported tokens in the footer (`+` means partial coverage) and cost when fully reported.

## Personalize Frea

Run `src/frea persona` or use **/persona** to see the active directory and filenames. A fresh setup creates `~/.config/frea/persona/IDENTITY.md` (under `$XDG_CONFIG_HOME` when set). Edit it and use **/persona reload** to start a fresh context. The native loop keeps the same persona when switching model providers. Connecting a separate Codex or Gemini CLI hands control to that CLI until **/agent frea**.

Frea reads `IDENTITY.md`, `SOUL.md`, `USER.md`, `RTK.md` and `AGENTS.md` in order. These instructions go to the selected model provider. Keep secrets out of them. `FREA_PERSONA_DIR` overrides the config directory. Existing installations can keep using `~/agent_persona` until the config persona is populated.

## Delegate with Herdr Core

Install [Herdr Core](https://github.com/herdrdev/herdr-core) on PATH and configure a trusted [agent template](https://github.com/herdrdev/herdr-core/blob/HEAD/docs/templates.md) such as `reviewer`. Configure the child CLI's own authentication. Run these examples from the same working directory, substituting the returned terminal address for `t1`.

```sh
src/frea agents templates
src/frea agents run reviewer "Review the current diff without editing files"
src/frea agents list
src/frea agents read t1
src/frea agents send t1 "Summarize the highest priority issue"
src/frea agents interrupt t1
```

In the TUI, open **/agents** to search project terminals and installed templates. Pick a terminal to read its output or a template to draft a task. Type the task and press Enter to review it. **Auto allowed** means the model may request that template under your approval settings. **Manual** means only you can select it through this menu. The same CLI arguments also work after **/agents**. Run, send and interrupt require confirmation there. Manual commands work independently of model delegation. The adapter passes your task without adding conversation history or persona files. Herdr manages execution and terminal state. Directory labels filter the list and targets, but provide no sandbox. A template can access workspace files and run commands. After a timeout, check the list before retrying.

### Let Frea choose sub-agents

Run `FREA_HC_TEMPLATES=reviewer,researcher src/frea` with your own installed template names. This enables the native model's `delegate_agent` tool. Without an explicit list Frea discovers valid installed HC templates. Precedence is `--templates`, then the environment, then config. An empty list disables model delegation. Frea skips this tool inside an HC terminal to avoid recursive delegation.

The model chooses a template and drafts a task. Review it before approving. Existing auto-approval settings also apply here. Each approved task can run tools and consume a separate model quota. Its report (last 12,000 characters) goes back to your model provider for synthesis. Use only trusted templates. Frea allows up to three child tasks per user turn, sequentially or in parallel, and closes delegation for that turn on rejection or failure. HC checks in after 45 seconds. A timeout or cancelling Frea can leave work running. Check `/agents list` and use `/agents interrupt t1` if needed.

## Quick start

Use Python 3.13, as in CI. From the repository root run

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python src/main.py
```

If the environment was provisioned by Codex, activate the existing .venv and skip installation. Open **/connect** in an interactive terminal. Browsing help and choosing an agent do not require a model API key.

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

## Work directly with HeLa

After setup, add the launcher to your [shell path](docs/alias.md). From the Frea checkout, try these commands without a model or API key.

```sh
export PATH="$PWD/src:$PATH"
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

## HeLa tools enabled by default

Frea's local agent detects one managed [HeLa MCP](https://hela.my.id/) stdio runtime in `$XDG_DATA_HOME/hela/installations/*-runtime` (default `~/.local/share/hela/installations/*-runtime`). HeLa provides tools and keeps its own workspace and memory. Your selected chat provider stays active. Codex and Gemini CLI manage their own MCP settings.

For a fresh machine, follow the [official installation guide](https://github.com/Hela-Ecosystem/hela-mcp-ecosystem/blob/master/docs/installation.md). From the HeLa ecosystem checkout, the lightweight profile tested here uses

```sh
node setup.mjs --mode runtime --profile minimal --client skip --non-interactive --without-model --without-system-deps
```

Restart Frea and use **/mcp** to toggle hela-runtime or **/status** to inspect registered tools. Tool calls require confirmation unless you enable auto-approval. Tool definitions and results can be sent to the active model provider. Frea does not install software during startup or pass model API keys to the discovered process.

- If several profiles are installed or the prefix is custom, set `FREA_HELA_PREFIX` to an absolute installation directory containing .hela-install.json.
- Set `FREA_HELA_PREFIX=off` to skip hela-runtime. An explicit HeLa MCP entry takes precedence over automatic discovery. HTTP and incomplete installations are skipped.
- With no installation, Frea runs normally without HeLa.

## Working in the TUI

- **Enter** sends. **Esc then Enter** inserts a newline. The editor grows to six lines. Use **PgUp/PgDn** to scroll and **Ctrl+O** to fold a card.
- **/status** shows the active provider or external connection. Token and quota information is shown when reported by Codex. **/model** opens the picker. Switching local models clears the session. Explicit gateway model identifiers include `zen/MODEL` and `kilo/MODEL`. Unknown local model IDs may resolve to OpenRouter. Check /status before sending private material.
- **/clear** clears the screen. **/new** starts a fresh conversation. **/resume** switches to the previous conversation within the same connection if supported. Local history stays in memory unless explicitly saved. Frea sends up to 20 prior successful user/assistant messages. **/compact** trims local history to ten messages. External agents manage their own context.
- **Ctrl+C** during work requests cancellation. External interruption closes the connection. Local network reads may wait for the next chunk or timeout. Background jobs can outlive a turn. Cancellation cannot undo completed changes. While idle Ctrl+C clears your draft or exits if empty.
- Review permission prompts with PgUp/PgDn. **N** rejects, **Y** approves once. Local writes, shell execution and MCP calls require approval by default. External agents decide which operations require a request. Frea declines unsupported permission requests.
- **/help**, **/skills**, **/mcp**, **/expand**, **/collapse** and **/exit** provide additional controls.

## Configuration and automation

Frea reads config.json and tui.json under `$XDG_CONFIG_HOME/frea` or `~/.config/frea`. The default local model is openrouter/auto. Set credentials in your environment before launch. Other supported names include GEMINI_API_KEY, GROQ_API_KEY, OPENCODE_API_KEY and KILO_API_KEY. Sending prompts to a gateway is subject to that gateway's own routing policy.

Example tui.json

```json
{
  "motion": "normal",
  "animation_fps": 8,
  "stream_interval_ms": 50
}
```

Use reduced or off for static activity labels. Streaming still updates the answer. Frame rate is capped at 15 and the flush interval is bounded to 20–200 ms. Non-interactive runs use the local agent without TUI animation or external sign-in.

```sh
python src/main.py --help
python src/main.py -m gpt-4o -p "Explain this repository"
```

Use --yolo or --yes only when you intend to approve all native tool requests.

## Development

```sh
python -m pip install -r requirements-dev.txt ruff==0.6.9
ruff check .
pytest --deselect tests/test_commands.py::test_handle_slash_command_skills --deselect tests/test_providers.py::test_get_vault_secret_live
```

These exclusions match CI and require the maintainer's skills and vault. See the [TUI audit and benchmark](docs/audit-tui-ux.md) for implementation notes. The original interface is documented below for historical reference.

<details>
<summary>Legacy Gemini interface and demo</summary>


## Table Of Content

1. [Overview](#Overview)
2. [Features](#Features)
3. [Setup](#Setup)
    - [Prerequisites](#Prerequisites)
    - [Installation](#Installation)
4. [Usage](#Usage)
    - [Running the Application](#Running-the-Application)
    - [Special Commands](#Special-Commands)
    - [Example Interaction](#Example-Interaction)
    - [Multi-Line Input](#Multi-Line-Input)
    - [Running Subprocess Commands](#Running-Subprocess-Commands)
5. [Configuration](#Configuration)
    - [Initial Configuration](#Initial-Configuration)
    - [Reconfiguration](#Reconfiguration)
6. [Developer Notes](#Developer-Notes)
    - [Code Structure](#Code-Structure)
    - [Functions](#Functions)
    - [Safety Settings](#Safety-Settings)
7. [Flowchart](#Flowchart)
8. [Demo](#Demo)

## Overview

Frea is an interactive terminal-based chat application powered by Google's generative AI, designed to provide seamless user interactions with advanced natural language processing capabilities. This application offers a variety of features, including multi-line input, special commands, and a customizable loading animation.

## Features

- **Interactive Chat Interface**: Engage in dynamic conversations with a generative AI model.
- **Customization**: Configure API keys, loading styles, and instruction files via `config.ini`.
- **Special Commands**: Use commands like `exit`, `clear`, `reset`, `print`, `reconfigure`, and `help`.
- **Multi-Line Input**: Easily handle multi-line user inputs.
- **Loading Animations**: Enjoy visually appealing loading animations while waiting for responses.
- **Safety Settings**: Ensure content safety with predefined thresholds for harmful content categories.
- **Conversation Log**: Save conversation logs to a file.
- **Model Switching**: Easily switch between different AI models.

## Setup

### Prerequisites

- Gemini API key
- Python 3.8 or later
- Required Python packages listed in `requirements.txt`

### Installation

1. **Clone the Repository**:
    ```bash
    git clone https://github.com/1999AZZAR/frea.git
    cd frea
    ```
2. **Create a virtual env**:
    ```bash
    python3 -m venv .venv
    ```
3. **Activate the venv**:
    ```bash
    source .venv/bin/activate
    ```

4. **Install Dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

5. **Run the code**:
    ```bash
    cd code
    python main.py
    ```

6. **Configuration**:
    - On the first run, the application will prompt for the API key, loading style, and instruction file path.
    - These settings will be saved in a `config.ini` file for future use.

## Usage

### Running the Application

To start the Frea application, run:

```bash
cd src
python main.py
```

### Special Commands

- **exit**: Exit the application.
- **clear**: Clear the terminal screen.
- **reset**: Reset the chat session.
- **print**: Save the conversation log to a file.
- **reconfigure**: Reconfigure the settings.
- **help**: Display help information.
- **model**: Switch between models and services.

### Example Interaction

Upon running the application, you will see a prompt to enter your message:

```plaintext
╭─ User
╰─> Hello, how are you?
```

The application will respond after processing your input, showing a loading animation in the meantime.

### Multi-Line Input

To enter multi-line messages, end each line with a backslash (`\`):

```plaintext
╭─ User
╰─> This is a multi-line \
input example.
```

### Running Subprocess Commands

You can run system commands by prefixing them with `run `:

```plaintext
╭─ User
╰─> run ls -la
```

## Configuration

### Initial Configuration

On the first run, the application will guide you through creating a `config.ini` file:

```plaintext
╭─ Frea
╰─> No Configuration found. Creating configuration file.
Enter the API key: your_api_key_here
Enter the loading style (e.g., L1): L1
Enter the path to the instruction file: /path/to/instruction_file.txt
Configuration saved successfully!
```

You can get your own Gemini API key from [here](https://aistudio.google.com/app/apikey).

### Reconfiguration

To update the configuration at any time, use the `reconfigure` command within the application.

## Developer Notes

### Code Structure

- **Color**: Contains ANSI escape codes for terminal colors.
- **GeminiChatConfig**: Handles configuration, API initialization, and command processing.
- **GeminiChat**: Main class to run the chat application.

### Functions

- **cursor_hide()**: Hides the terminal cursor.
- **cursor_show()**: Shows the terminal cursor.
- **remove_emojis(text)**: Removes emojis from text.
- **run_subprocess(command)**: Executes a system command.
- **generate_chat()**: Main loop to handle user input and generate AI responses.

### Safety Settings

The application includes predefined safety settings to block harmful content categories:

- Harassment
- Hate Speech
- Sexually Explicit
- Dangerous Content

These settings can be adjusted in the `gemini_safety_settings` method.

## Flowchart

```mermaid
---
config:
  layout: elk
---
stateDiagram
  direction LR
  state HandleSpecialCommand {
    direction TB
    [*] --> CheckCommandType
    CheckCommandType --> ExitCommand:"exit"
    CheckCommandType --> ResetCommand:"reset"
    CheckCommandType --> ClearCommand:"clear"
    CheckCommandType --> HelpCommand:"help"
    CheckCommandType --> ReconfigureCommand:"recon"
    CheckCommandType --> SaveCommand:"save"
    CheckCommandType --> PrintCommand:"print"
    CheckCommandType --> ModelCommand:"model"
    ExitCommand --> [*]
    ResetCommand --> [*]
    ClearCommand --> [*]
    HelpCommand --> [*]
    ReconfigureCommand --> [*]
    SaveCommand --> [*]
    PrintCommand --> [*]
    ModelCommand --> [*]
    ExitCommand
    ResetCommand
    ClearCommand
    HelpCommand
    ReconfigureCommand
    SaveCommand
    PrintCommand
    ModelCommand
[*]    CheckCommandType
[*]  }
  state ProcessUserInput {
    direction TB
    SendMessageToAI --> DisplayResponse:Receive AI response
    [*] --> SendMessageToAI
    SendMessageToAI --> DisplayResponse
    DisplayResponse --> [*]
    SendMessageToAI
    DisplayResponse
[*][*]  }
  [*] --> Initialization
  Initialization --> ConfigurationLoaded:Load configuration
  ConfigurationLoaded --> ChatInitialized:Initialize chat session
  ChatInitialized --> WaitingForInput:Wait for user input
  WaitingForInput --> HandleSpecialCommand:User enters special command
  WaitingForInput --> HandleSubprocessCommand:User enters subprocess command
  WaitingForInput --> ProcessUserInput:User enters regular input
  HandleSpecialCommand --> ExitCommand:Command is "exit"
  HandleSpecialCommand --> ResetCommand:Command is "reset"
  HandleSpecialCommand --> ClearCommand:Command is "clear"
  HandleSpecialCommand --> HelpCommand:Command is "help"
  HandleSpecialCommand --> ReconfigureCommand:Command is "recon"
  HandleSpecialCommand --> SaveCommand:Command is "save"
  HandleSpecialCommand --> PrintCommand:Command is "print"
  HandleSpecialCommand --> ModelCommand:Command is "model"
  ExitCommand --> [*]:Exit application
  ResetCommand --> ChatInitialized:Reset chat session
  ClearCommand --> WaitingForInput:Clear terminal screen
  HelpCommand --> WaitingForInput:Display help information
  ReconfigureCommand --> ConfigurationLoaded:Reconfigure settings
  SaveCommand --> WaitingForInput:Save chat history
  PrintCommand --> WaitingForInput:Print chat history
  ModelCommand --> ChatInitialized:Change AI model
  HandleSubprocessCommand --> WaitingForInput:Execute subprocess command
  ProcessUserInput --> SendMessageToAI:Send user input to AI
  DisplayResponse --> WaitingForInput:Display response and wait for next input
```

## Demo

[![asciicast](https://asciinema.org/a/663984.svg)](https://asciinema.org/a/663984)

> note:
> You can incorporate Frea into your bash terminal by following [this step](docs/alias.md).

</details>
