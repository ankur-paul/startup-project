# Only the Teacher can make an Answer Verified

The product exists because AI chemistry answers can't be trusted, so Verified status is created only by a Teacher action: Approve, Save & Approve after an edit, or an Import the Teacher marks as their own checked work. The AI can find, rank, reuse and adapt Answers, but anything it produces for a Question, even a word-for-word copy of a Verified Answer to a different Question, starts Unverified. Verified applies to a Question and Answer together, so a correct Answer can't carry its trust over to a Question it doesn't answer.

## Considered Options

- **Let the AI judge whether a Similar Question's Answer applies, and reuse it as Verified.** Rejected: the AI's judgment is the unreliable part, and a wrong reuse would reach students with the Teacher's stamp of approval on it.
- **Treat any Teacher edit as verification.** Rejected: fixing a typo doesn't mean the chemistry was checked. The editor offers Save & Approve (the default) and Save as Unverified instead.

## Consequences

- Approve and Revoke are buttons in the app only. They are never exposed as agent tools, or as MCP tools later on, so no model can call them.
