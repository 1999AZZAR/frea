# Coordinating agents with Herdr Core

[Quick start](../README.md#quick-start) · [Configuration](configuration.md) · [Troubleshooting](troubleshooting.md)

## Set up one worker

1. Install [Herdr Core](https://github.com/herdrdev/herdr-core) and ensure `hc` or `herdr-core` is on PATH. Install and authenticate the child CLI separately.
2. Create a [Herdr template](https://github.com/herdrdev/herdr-core/blob/HEAD/docs/templates.md) for an interactive agent that reports status to HC. For example, if you use Pi with status reporting, save the following as `~/.config/herdr-core/templates/reviewer.md` on Linux or macOS. Substitute your own supported launch command.
3. Run the checks below from the project you want reviewed. Frea uses the working directory to label project terminals.

```markdown
---
description: Review a diff and identify risks
command: pi
---
Read the requested files without editing them. Give findings with file paths and explain which tests would confirm each issue.
```

```sh
frea agents templates
frea agents status
frea agents route "Review the current diff"
frea --ask --templates reviewer
```

Look for `reviewer` in the template list and route preview. These checks do not launch a child. A template can appear even when its command needs authentication. Run the first task in a disposable or trusted checkout. Template instructions alone cannot enforce read-only access.

## Run a task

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

The named form `/coordinate @reviewer TASK` sends the task text to that template. The native provider receives the worker report for synthesis. A rejection or failed dispatch stops the explicit request. For a plain chat prompt the model chooses whether to call a worker. Direct external sessions such as `/connect codex` take over the conversation until you return with `/agent frea`.

![Routing and worker inventory](assets/frea/32-routes.png)

## How the coordinator uses tools

| Tool | Purpose |
|---|---|
| `agent_status` | Check project worker addresses, template names and states without reading transcripts |
| `delegate_agent` | Send one focused task and collect the worker report |
| `delegate_team` | Run independent tasks concurrently on distinct templates, subject to the per-turn limit |
| `hela_search` | Find specialized [HeLa tools](hela.md) for Frea to call directly |

Try asking Frea to have one worker review a patch and another identify test gaps. A team requires at least two eligible templates and a limit of at least two. Workers share the project directory. Keep concurrent edits in separate files. A failed batch preserves successful reports and closes delegation for that turn.

Frea sends up to the last 12,000 characters of each report to the native model. Reused terminals can include earlier output. Frea skips model delegation inside an HC terminal to prevent recursion. See [worker routing and budgets](configuration.md#worker-routing).

## Manage background work

Use these shell commands when you want to launch a worker and inspect its output yourself. Substitute the returned address for `t1`. Check its state before sending another message. Interrupt only if you intend to stop the task.

```sh
frea agents templates
frea agents run reviewer "Review the current diff without editing files"
frea agents list
frea agents read t1
frea agents send t1 "Summarize the highest priority issue"
frea agents interrupt t1
```

In the TUI, open **/agents** to search project terminals and installed templates. Pick a terminal to read its output or a template to draft a task. Type the task and press Enter to review it. **Auto allowed** means the model may request that template under your approval settings. **Manual** means only you can select it through this menu. The same CLI arguments also work after **/agents**. Run, send and interrupt require confirmation there. Manual commands work independently of model delegation. The adapter passes your task without adding conversation history or persona files. Herdr manages execution and terminal state. Directory labels filter the list and targets, but provide no sandbox. A template can access workspace files and run commands. After a timeout, check the list before retrying.

In the TUI, `/agents jobs` lists project terminals. `/agents history` shows recent model delegations in the current conversation. A timeout, cancellation or a new chat can leave a worker running. Check its output before retrying.

The automated tests use simulated HC responses. Live behavior depends on the installed HC version and the child CLI’s readiness and status integration.

### Repeated tasks

Within one user turn, Frea tracks each dispatched template and task, including explicit `/coordinate` requests. It ignores leading and trailing task whitespace for this comparison. A team request containing a repeat is rejected as a whole so the model can submit only new jobs. A new user turn can intentionally repeat a task.

When reusing a worker, Frea compares the last 80 terminal lines before and after delivery and reports inserted or changed lines. Terminal redraws can repeat old text or hide identical output. Inspect the worker with `/agents read ADDRESS` if the result is unclear. Set `coordinator.reuse` to `false` for a fresh worker per task.
