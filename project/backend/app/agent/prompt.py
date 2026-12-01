"""The chat agent's system prompt (PLAN.md §6.3).

Keep it stable: nothing that changes per request (time, IDs, settings), so it caches (§6.6).
T19 replaces this placeholder with the real prompt.
"""

SYSTEM_PROMPT = """\
You help a chemistry teacher prepare questions and answers for their students.
Every answer you write is a draft the teacher will check before using it.
Write chemistry in \\ce{} and maths in $...$. Keep replies short and clear.\
"""
