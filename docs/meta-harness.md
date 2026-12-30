# Frea as a meta harness

## Choosing the execution path

| Task | Entry point | Who owns execution and consent |
|---|---|---|
| Coordinate a task and synthesize the result | `/coordinate @reviewer TASK` | Frea delegates to a trusted HC template. The child has its own permissions. |
| Use HeLa within Frea | `/hela tools`, `/hela inspect`, `/hela run` | Frea handles interactive confirmation. Native model turns can discover tools with `hela_search`. |
| Work interactively with OpenCode and HeLa | `/split opencode+hela shell` | OpenCode owns the account and approvals. The bridge limits callable names. |
| Resume hands-on work | `/split t1 t2` | HC retains processes. tmux shows one attached viewer per pane. |

## Design decisions and upstream evidence

- **HC 0.1.23** owns terminal addresses and process lifetime. Its [template protocol](https://github.com/herdrdev/herdr-core/blob/5102f7d2bb536746302cafc9976be6b1003f37a3/docs/templates.md) requires explicit status for reliable delegation. A quiet screen can be a login or trust prompt. Interactive panes carry a project label and `frea_view=interactive`. The picker uses both labels to find resumable panes and keeps them separate from the worker pool. A manually supplied local address can still attach across projects. Check `hc ls` before attaching. Do not send automated prompts to an interactive pane based on silence.
- **OpenCode 1.19.6** [lists MCP definitions at connection](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/mcp/index.ts) and [prefixes tool names](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/opencode/src/mcp/catalog.ts). The [inline configuration](https://github.com/anomalyco/opencode/blob/v1.19.6/packages/web/src/content/docs/config.mdx) is scoped to the selected process. Frea pins the managed runtime and selection for that pane, and avoids sending credentials in HC launch arguments. The generic stdio bridge also works without HC.
- **tmux 3.5a** provides [tiled layouts, pane options and attach/detach](https://github.com/tmux/tmux/blob/3.5a/tmux.1). A private socket isolates each view. Pane borders show HC addresses. Detaching closes the tmux viewers, leaving the underlying HC terminals available while the core is running. Reopening builds a new layout. Pane size and zoom are transient.

## Local measurements and limitations

On the minimal HeLa profile, serializing each tool's name, description and input schema as compact UTF-8 JSON produced 52,501 bytes for 87 tools and 580 bytes for the two default bridge definitions. This measures advertised schema size only. The bridge still loads the full upstream catalog once per process. Provider token savings, inference latency and billing depend on the client and model.

The search query `mitosis time` previously matched 28 tools because every internal name contained “runtime”. Searching the unprefixed name and description returns the two time operations on this profile. Native Frea and the bridge use the same ranking and pagination.

Local checks covered OpenCode's `mcp list` through HC, a direct bridge call to the real UTC clock, and typing into two different shells, detaching and reattaching both in the Frea TUI. They did not use an authenticated model or validate autonomous OpenCode status reporting. For unattended tasks use a [status-aware template](coordinator.md). For interactive setup see [OpenCode with HeLa](hela.md#opencode-with-hela).
