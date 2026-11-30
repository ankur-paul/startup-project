# The chat agent runs on the Claude API Tool Runner inside our backend

We considered a Claude Code-style harness (the Claude Agent SDK) and Anthropic-hosted Managed Agents. We chose the Claude API Tool Runner inside the Python backend instead. Every tool the agent needs is an Answer Bank operation in our own code. Web search runs on Anthropic's side, and export is plain code, so there is nothing for a sandbox or file and terminal tools to do. We also have to store chat history ourselves, because chemistry Questions asked in chat are saved to the Answer Bank. The bank operations live in one module, so an MCP server can wrap the same functions later.

## Considered Options

- **Claude Agent SDK**: ships file, terminal and code-editing tools built for coding work, which this product doesn't use.
- **Managed Agents**: hosted loop, per-session sandbox and session history, but it's in beta, charges for runtime on top of tokens, and every bank tool call would travel back to our backend anyway. Worth revisiting if we need long-running hosted sessions.
