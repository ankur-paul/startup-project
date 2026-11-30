# Answers come in through Word Import and our own chat app

The Answer Bank is meant to fill up from the Teacher's normal work, but that work happens in Gemini's consumer web app, which has no way for us to hook in. We capture Answers in two places: Importing the Word files the Teacher already produces (this also fills the bank on day one from past files), and our own chat app, where every chemistry Question the Teacher asks is saved automatically with its reply as an Unverified Answer.

## Considered Options

- **A browser extension that scrapes Gemini chats.** Rejected: it breaks whenever Gemini's page changes, probably goes against Gemini's terms, and the scraped answers would all be Unverified anyway.
- **Only an MCP server, plugged into the Teacher's existing AI chat app.** Deferred, not rejected: it can come later on top of the same bank tools, but it can't produce the review and Approve screens on its own.
- **Claude Desktop or claude.ai plus our MCP connector for chat, with our own web app only for approving, reviewing and exporting.** Kept as plan B. It avoids building a chat UI, but saving from chat would depend on the model choosing to call a save tool, and the Teacher would have to move to a Claude plan that supports connectors. We keep our own chat app as plan A so that every chemistry Question asked in chat is reliably saved.
