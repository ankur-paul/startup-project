# Chemistry Teaching Copilot

Helps a chemistry teacher draft answers and build assignments and papers, while making sure every answer students see is one the teacher has checked and put in their own words.

## Language

### People

**Teacher**:
The person who runs the coaching centre and owns the Answer Bank. The only person who can verify an Answer.
_Avoid_: User, admin, owner

### The bank

**Answer Bank**:
The Teacher's private collection of Questions and their Answers, built up from Imports and from daily drafting.
_Avoid_: Database, knowledge base, question bank, DB

**Question**:
A single chemistry question. It may have no Answers yet, or several.
_Avoid_: Problem, item, prompt

**Answer**:
One written answer to a Question, in one style (for example short or step-by-step). Each Answer has its own Verification Status.
_Avoid_: Solution, response, reply

**Answer Style**:
The form an Answer takes: Short, Detailed, Step-by-step, With mechanism, or a Custom style the Teacher names. A Question has at most one Answer per style.
_Avoid_: Format, type, variant

**Source**:
Where an Answer's text came from: the Teacher's own writing, an Import, the AI, or a web page.
_Avoid_: Origin, provenance

**Derived Answer**:
An Answer the AI adapted from an existing Answer to a different Question. It starts Unverified and links back to the Answer it came from.
_Avoid_: Reused answer, copied answer

**Import**:
Bringing the Teacher's existing Word files into the Answer Bank. The Answers in an imported file are Verified unless the Teacher marks the file as not checked.
_Avoid_: Upload, ingestion

### Trust

**Verification Status**:
Whether the Teacher has vouched for an Answer to a specific Question: Verified, Unverified, or Used Unreviewed.
_Avoid_: Trust level, approval state

**Verified**:
The Teacher has vouched for this Answer to this Question. It applies to the Question and Answer together, never to the Answer text alone, and only the Teacher can grant it.
_Avoid_: Approved, trusted, correct

**Approve**:
The Teacher's explicit action that makes an Answer Verified. Editing an Answer does not approve it by itself.
_Avoid_: Accept, confirm, sign off

**Revoke**:
The Teacher's action that makes a Verified Answer Unverified again, wherever it is used.
_Avoid_: Unapprove, reject

**Unverified**:
An Answer the Teacher has not vouched for. Every Answer from the AI or the web starts here.
_Avoid_: Draft, pending, AI answer

**Used Unreviewed**:
An Unverified Answer that has gone out in an exported Paper without the Teacher approving it. Still not trusted.
_Avoid_: Semi-verified, partially verified

### Matching

**Match**:
A bank Question the Teacher has confirmed is the same as a new Question, so its Verified Answers apply to the new one.
_Avoid_: Duplicate, exact match

**Similar Question**:
A bank Question related to a new one but different in substance (another compound, value or condition). Its Answers are only references for drafting.
_Avoid_: Near-match, related question

### Papers

**Paper**:
An ordered set of Questions, each with one chosen Answer, that the Teacher gives to students. Covers assignments, exam papers and worksheets.
_Avoid_: Assignment, test, worksheet, question set (as general terms)

**Question Paper**:
The exported version of a Paper with only the Questions, for students.
_Avoid_: Test sheet

**Answer Key**:
The exported version of a Paper with each Question's chosen Answer.
_Avoid_: Solutions, answer sheet
