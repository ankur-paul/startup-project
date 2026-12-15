# Frontend Plan: Chemistry Teaching Copilot

This is the build plan for the web frontend. Someone other than the backend developer will build it, so this file is meant to stand on its own. Read it together with:

- `../../GLOSSARY.md`: the words this product uses. Use these exact terms in the UI and in code.
- `../../docs/adr/`: the decisions behind the design. ADR 0001 (only the Teacher verifies) is the one the frontend must never break.

## 1. What the product is

A web app for one chemistry Teacher who runs a coaching centre. The Teacher asks chemistry questions in a chat, gets drafts written by AI and from web search, corrects them, and builds Papers (assignments, exams, worksheets) to export as Word files.

Every Question and Answer is saved in the Teacher's **Answer Bank**. The Teacher doesn't maintain the bank by hand. It grows from the Teacher's normal work: imported past Word files, and every chemistry question asked in chat.

What the product promises, and what the UI must make obvious at a glance: **students only ever get Answers the Teacher has checked.** Each Answer has a Verification Status:

| Status | Meaning | Who sets it |
|---|---|---|
| **Verified** | The Teacher has vouched for this Answer to this Question | Only the Teacher: Approve, Save & Approve, or Import |
| **Unverified** | Not yet checked. Every AI or web Answer starts here | The system |
| **Used Unreviewed** | An Unverified Answer that went out in an exported Paper | The system, at export |

## 2. Design brief: clean first

The Teacher isn't a power user. They currently use Gemini plus Word. The app has to feel calmer and simpler than that, while still doing everything in section 5. These rules apply to every screen:

1. **One main action per screen.** Each view has at most one filled-in (primary) button. Everything else is a secondary button, a text link, or in a "⋯" menu.
2. **Show details only when asked.** Show the minimum by default. Sources, version history, similar questions, tags and timestamps stay hidden behind a small chip, an expandable section or a side panel until the Teacher wants them.
3. **Status is the one thing always visible.** Every Answer shows its status badge everywhere it appears. Badges use colour **plus** an icon **plus** a word, never colour alone.
4. **No dashboards or stat walls.** Show a number only when it tells the Teacher to do something ("3 Answers need checking"). No charts in v1.
5. **Plenty of white space, few colours.** Neutral background, one accent colour for primary actions, and the three status colours. No gradients, heavy shadows, or borders around everything.
6. **Plain words.** Use the glossary terms; avoid technical words. Say "Answer Bank", not "database". Say "Approve", not "Commit".
7. **Undo instead of "Are you sure?"** Use a confirmation dialog only for Revoke and Delete. For everything else, show a short message with an Undo link.
8. **Never use browser `alert` or `confirm` popups.** All dialogs are part of the app.
9. **Chemistry must look right.** Formulas, equations and reaction arrows are displayed properly (see section 7), never as raw `\ce{...}` text.

Status colours (choose exact shades that meet WCAG AA contrast in light and dark mode):

| Status | Colour | Icon | Label |
|---|---|---|---|
| Verified | Green | ✓ check | Verified |
| Unverified | Amber | ! circle | Unverified |
| Used Unreviewed | Orange-red | ⚠ triangle | Used Unreviewed |
| No Answer yet | Grey | ○ empty circle | Needs an answer |

## 3. App structure

Four main sections in a slim left sidebar, plus a user menu. Nothing else gets its own top-level page.

```
┌─────────┬──────────────────────────────────────────────┐
│ ◆ Copilot│                                              │
│         │                                              │
│ 💬 Chat  │          (main content area)                 │
│ ✓ Review 3│                                             │
│ 📚 Bank  │                                              │
│ 📄 Papers│                                              │
│         │                                              │
│         │                                              │
│ ⚙ Teacher│                                             │
└─────────┴──────────────────────────────────────────────┘
```

| Section | Purpose |
|---|---|
| **Chat** (home) | Ask questions, get drafts, Approve or edit them, build Papers by asking |
| **Review** | The to-do list: Answers to check, possible duplicates, Import results. The sidebar shows a count only when it's above zero |
| **Bank** | Search and browse Questions and Answers. Import files from here |
| **Papers** | Build, reorder and export Papers |
| User menu (bottom) | Preferred websites, account, log out |

Target screens: laptop browser, 1280px wide and up, still usable at 1024px. Mobile is out of scope for v1, but layouts shouldn't break completely on a narrow screen.

## 4. Shared components

Build these once and use them everywhere, so the app looks and behaves the same throughout.

- **StatusBadge**: one of the four states in section 2. Small, rounded, icon plus label. Verified has no fill (green icon and word only); the other three are filled pills, so what needs work stands out (ASSUMPTIONS.md A37).
- **SourceChip**: where an Answer came from: `Teacher`, `Import`, `AI`, or `Web · 3 sources`. Clicking the web chip opens a small popover listing the source titles and links. For a Derived Answer, the chip reads `Based on your answer` and links to the original.
- **ChemText**: displays Markdown with KaTeX and mhchem, including `\ce{}` formulas and equations, plus attached images (ChemDraw PNGs). Use it for every Question and Answer text.
- **AnswerCard**: one Answer, showing its style name, StatusBadge, SourceChip, the text (ChemText), and actions. Actions depend on the status:
  - Unverified or Used Unreviewed: **Approve** (primary), **Edit**, ⋯ (Delete, Copy)
  - Verified: **Edit**, ⋯ (Revoke, Version history, Copy)
- **AnswerEditor**: Markdown editor with a live preview using ChemText, and a button to attach images. It has exactly two save buttons: **Save & Approve** (primary, default, `Ctrl+Enter`) and **Save as Unverified** (secondary). Plus Cancel.
- **MatchPrompt**: "This looks like a question you've already answered" card. Shows the stored Question next to the new one, with **Same question** and **Different** buttons. Used in Chat and in Review.
- **QuestionRow**: one line in a list: the Question text cut to two lines, a chapter tag, the status that most needs attention among its Answers, and each Answer Style with its status icon (`Step-by-step ✓ · Short !`). A Question in a pending Possible Duplicate says so, with a link to it in Review (ASSUMPTIONS.md A36).
- **Toast**: short message at the bottom of the screen, with Undo when the action can be undone.
- **EmptyState**: short sentence, one action button, no illustrations bigger than an icon.

## 5. Screens and features

### 5.1 Chat (home)

The main daily screen. It should feel like a calm, focused chat app.

```
┌──────────────────────────────────────────────────────┐
│  New chat                                  History ▾ │
├──────────────────────────────────────────────────────┤
│                                                      │
│   You: Explain the SN1 mechanism of tert-butyl       │
│        bromide with water                            │
│                                                      │
│   ┌────────────────────────────────────────────────┐ │
│   │ Step-by-step   [! Unverified]   [Web · 3]      │ │
│   │                                                │ │
│   │ 1. The C–Br bond breaks ...  \ce{(CH3)3CBr}    │ │
│   │ ...                                            │ │
│   │                                                │ │
│   │ [ Approve ]  Edit   ⋯                          │ │
│   └────────────────────────────────────────────────┘ │
│   Saved to your bank · Undo                          │
│                                                      │
├──────────────────────────────────────────────────────┤
│  Ask a question or give an instruction...      [ ➤ ] │
└──────────────────────────────────────────────────────┘
```

Features:

- **Ask and get an answer streamed back.** Replies appear word by word. While the AI is working, show a single short status line ("Searching your bank…", "Searching the web…"), not a list of every tool call.
- **Chemistry answers appear as AnswerCards.** Plain chat replies (for example "Sure, here's a shorter version") stay plain text. When an answer replaces a previous version, update the card rather than adding a new one.
- **Questions are saved automatically.** When the backend reports that a Question was saved, show a quiet "Saved to your bank · Undo" line under the card. Undo deletes the Question. Instructions to the AI ("make it shorter") aren't saved, and nothing appears for them.
- **Match confirmation.** If the backend finds a likely Match, show a MatchPrompt **before** any draft. **Same question** shows the Teacher's Verified Answer as an AnswerCard. **Different** lets the AI write a new draft.
- **Similar answers used as references.** If the draft was based on the Teacher's existing Answers, show a collapsed "Based on 2 of your answers" line that expands to links. Hidden by default.
- **Derived Answers.** When the AI adapted one of the Teacher's Answers, the SourceChip says "Based on your answer". A **Compare** link opens a side panel showing what changed from the original.
- **Other styles.** Under an AnswerCard's ⋯ menu: "Write in another style" with a list of Short, Detailed, Step-by-step, With mechanism, and Custom.
- **Edit inside the chat.** Edit opens the AnswerEditor in place of the card. No page change.
- **Building a Paper from chat.** When the Teacher asks for a Paper ("15 questions on aldehydes"), the reply is a single **PaperSummaryCard**: title, "15 Questions · 12 Verified · 3 Unverified", and an **Open Paper** button. Don't list all 15 questions in the chat.
- **History.** A drop-down or side drawer listing past chats (title and date). Starting a new chat is one click. Chats aren't the main way to find old answers; the Bank is.

### 5.2 Review

The Teacher's to-do list. It must be quick to work through.

- Three groups, each shown only if it has items:
  1. **Answers to check**: Unverified and Used Unreviewed Answers, oldest first. Used Unreviewed goes at the top, since those already reached students.
  2. **Possible duplicates**: pairs of Questions from Import or chat that might be the same.
  3. **Import results**: Questions and Answers the AI pulled out of Word files in formats we don't recognise, waiting to be accepted.
- Clicking an item opens **focus mode**: one item at a time, full width, with **Next** and **Previous**. After the Teacher acts on an item (Approve, Edit, Same / Different, Accept / Discard), the next one opens automatically.
  - Answers to check: the Question at the top, the AnswerCard below it with Approve / Edit.
  - Possible duplicates: MatchPrompt with both Questions side by side, and their Answers shown under each.
  - Import results: the extracted Question and Answer, both editable, with **Accept** (primary) and **Discard**. Accepted items get the Verification Status chosen for that file at Import.
- Empty state: "Nothing to review. You're all caught up."

### 5.3 Bank

Searching and browsing.

- **Search box at the top** (focused when the page opens). It searches by keywords and by meaning. Results update as the Teacher types, after a short pause.
- **Filter** button opens a small panel: status, chapter, topic, Answer Style. Active filters appear as removable chips under the search box. Filters are hidden until opened.
- **Browsing: chapters.** With no search text and no filters, the Bank shows one closed section per chapter ("No chapter" last). Each heading shows the chapter, its Question count in grey, and "N need attention" when N is above zero. Opening a section lists its QuestionRows, newest first. Open sections are kept in the URL, so Back from a Question brings them back (ASSUMPTIONS.md A39–A41).
- **Searching or filtering: one list of QuestionRows**, best match first for a search, newest first otherwise. Questions with no Answers show the grey "Needs an answer" badge.
- Lists load 50 Questions at a time, with a **Show more** button while there are more (ASSUMPTIONS.md A38).
- **Import files** is a secondary button at the top right (see 5.5).
- Empty state on first use: "Your Answer Bank is empty. Import your past Word files to fill it." with a primary **Import files** button.

**Question detail** (a full page, or a wide side panel; pick one and use it everywhere):

```
┌──────────────────────────────────────────────────────┐
│ ← Bank                                          ⋯    │
│                                                      │
│ Explain the SN1 mechanism of tert-butyl bromide      │
│ with water.                                          │
│ Haloalkanes · SN1                       edit tags    │
│                                                      │
│ [Step-by-step ✓] [Short !] [+ Add style]             │
│ ┌──────────────────────────────────────────────────┐ │
│ │ ✓ Verified · Teacher                             │ │
│ │ 1. Ionisation ... \ce{(CH3)3C+}                  │ │
│ │ Edit   ⋯                                         │ │
│ └──────────────────────────────────────────────────┘ │
│                                                      │
│ ▸ Similar questions (2)                              │
│ ▸ Used in Papers (3)                                 │
└──────────────────────────────────────────────────────┘
```

- Question text at the top. Tags (chapter, topic) appear as small, low-key text; "edit tags" changes them inline. Tags are set by the AI and aren't verified.
- **One tab per Answer Style**, with a small status icon on each tab. **+ Add style** offers "Write it myself" (opens the AnswerEditor) or "Draft with AI" (creates an Unverified Answer).
- No Answers yet: an empty state with **Write an answer** (primary) and **Draft with AI**.
- **Version history** (⋯ on the Answer): a side panel listing versions with date and status. Clicking one shows it read-only.
- **Revoke** (⋯ on a Verified Answer): an in-app dialog: "Revoke this Answer? It becomes Unverified everywhere it's used, including 3 Papers." with **Revoke** and Cancel buttons.
- **Similar questions** and **Used in Papers**: closed by default; expand to show links.
- Question ⋯ menu: Delete Question (with a confirm dialog).

### 5.4 Papers

**Papers list:** title, number of Questions, a one-line status summary ("12 ✓ · 3 !"), and the last-edited date. Primary button: **New Paper**.

**Paper builder:**

```
┌──────────────────────────────────────────────────────┐
│ ← Papers   Aldehydes & Ketones – Test 1 (editable)   │
├───────────────────────────────────┬──────────────────┤
│ 1 ⋮⋮ What is the product of ...   │  Add questions   │
│      Step-by-step ▾   ✓ Verified  │  [search bank ]  │
│ 2 ⋮⋮ Explain why aldehydes ...    │  result ... [+]  │
│      Short ▾          ! Unverified│  result ... [+]  │
│ 3 ⋮⋮ ...                          │                  │
│                                   │                  │
├───────────────────────────────────┴──────────────────┤
│ 15 Questions · 12 Verified · 3 Unverified  [ Export ]│
└──────────────────────────────────────────────────────┘
```

- An editable title at the top.
- An ordered list of Questions. Reorder by dragging (with keyboard support too). Each row: number, Question text cut to one or two lines, a drop-down to choose the Answer Style for this Paper, and a StatusBadge. Clicking a row expands it to show the full Answer, with Approve / Edit right there.
- A Question without an Answer in the chosen style shows "Needs an answer" plus **Draft with AI** and **Write it myself**.
- **Add questions** panel on the right: search the bank and click **+** to add. The panel can be closed to give the list more room.
- A fixed footer: the summary line plus **Export** (primary).
- **Preview** (secondary, in ⋯ or the footer): shows the formatted Question Paper and Answer Key in a modal, the way they'll look in Word.

**Export flow:**

1. If every chosen Answer is Verified, export runs straight away.
2. If any are Unverified, a dialog appears: "3 Answers in this Paper aren't verified yet." It lists those Questions, each with a link that jumps to it in the builder. Buttons: **Review them** (primary, closes the dialog and highlights those rows) and **Export anyway** (secondary). If the Teacher chooses Export anyway, those Answers become Used Unreviewed (the backend does this).
3. Export downloads **two Word files**, the Question Paper and the Answer Key, in our own designed template. Show a toast with links to both files.

### 5.5 Import

Opened from the Bank as a modal or a dedicated page.

1. A drag-and-drop area for `.docx` files, which can also be clicked to choose files. Several files at once.
2. Each file appears in a list with a checkbox, **ticked by default**: "This is my own checked work." Ticked means its Answers come in Verified; unticked means Unverified. A one-line hint explains this. Nothing else to configure.
3. **Import** (primary). Each file shows its own progress.
4. A result summary per Import, in plain words: "48 Questions added · 6 possible duplicates · 3 items need your review" with a **Go to Review** button. Files the app couldn't read show a short reason and a **Remove** link.

### 5.6 Settings (user menu)

- **Preferred websites**: a simple list of web addresses the AI should search first. Add with a text field and remove with ×.
- Account: name, change password, log out.
- Nothing else in v1.

### 5.7 Login

A single centred card with email, password and **Log in**. One Teacher account; no sign-up page.

## 6. Interaction rules that protect trust (from ADR 0001)

These aren't optional. Check each one before calling the frontend done.

- The **only** ways to make an Answer Verified in the UI are: the Approve button, Save & Approve in the AnswerEditor, the "my own checked work" checkbox at Import, and Same question in a MatchPrompt (which shows an existing Verified Answer; it doesn't create a new one).
- The UI never sends an approve request on its own: not after a timer, not on scroll, not because the AI's reply said "approved".
- A chat message like "looks good, approve it" doesn't approve anything. If the backend reports that the Teacher asked for this, show the AnswerCard with the Approve button highlighted so the Teacher clicks it.
- Approve doesn't need a confirmation dialog. It shows a toast with Undo (Undo reverts it to Unverified).
- Revoke always needs the in-app confirmation dialog.
- A StatusBadge appears on every Answer in every view: chat, review, bank, Paper builder and preview.

## 7. Technical choices

| Area | Choice | Notes |
|---|---|---|
| Framework | React, TypeScript, Vite | Decided. The Python backend serves the API, so we don't need Next.js |
| Routing | React Router | Routes: `/chat/:id?`, `/review`, `/bank`, `/bank/questions/:id`, `/papers`, `/papers/:id`, `/settings`, `/login` |
| Server data | TanStack Query | Caching, refetching after changes, and optimistic updates for Approve |
| Chat streaming | Server-Sent Events from `POST /conversations/:id/messages` | See the event list in section 8 |
| UI components | shadcn/ui (Radix + Tailwind) or similar unstyled base components | They're accessible by default and easy to keep minimal. Avoid large visual frameworks |
| Chemistry rendering | `react-markdown` + `remark-math` + `rehype-katex`, with KaTeX's mhchem extension (`katex/contrib/mhchem`) | Must display `\ce{H2SO4}`, `\ce{A + B -> C}`, and inline and block maths |
| Editor | A plain textarea with a live ChemText preview is enough for v1 | No rich-text editor needed |
| Drag and drop | dnd-kit | For reordering Papers; it has keyboard support |
| Mock backend | MSW (Mock Service Worker) using the shapes in section 8 | Build the whole UI before the backend exists |
| Theme | Light by default, with dark mode via CSS variables | Status colours must keep their contrast in both |

## 8. API contract (proposed)

The backend is being built separately and owns the final contract. The shapes below are a **starting proposal**. Build against them with MSW mocks, and sort out any differences with the backend developer before connecting the two. Every endpoint needs the login session except `POST /auth/login`.

The backend's copy of these types is `backend/app/api/schemas.py` (and `backend/app/agent/events.py` for the stream). JSON keys are camelCase, ids are UUID strings, times are ISO 8601 in UTC. An optional field (`?` below) comes back as `null` when it has no value.

**Errors.** Every error, on every endpoint, has the same body, with an HTTP status to match:

```ts
interface ApiError { error: { code: string; message: string } }  // message: plain words to show the Teacher
```

Codes the UI may act on: `not_logged_in` (401: go to Login), `bad_login`, `bad_password`, `bad_origin`, `validation_error` (422), `not_found`, `undo_expired`, `bad_transition`, `answer_exists`, `unverified_items`, `duplicate_item`, `conversation_too_long`, `bad_image_type`, `too_large`, `unreadable_file`, `internal_error` (500). Anything else: show `message`.

### Core types

```ts
type VerificationStatus = "verified" | "unverified" | "used_unreviewed";
type SourceKind = "teacher" | "import" | "ai" | "web";
type AnswerStyle = "short" | "detailed" | "step_by_step" | "with_mechanism" | "custom";

interface WebSource { title: string; url: string }

interface Answer {
  id: string;
  questionId: string;
  style: AnswerStyle;
  customStyleName?: string;      // only when style === "custom"
  body: string;                  // Markdown with \ce{} and image links
  status: VerificationStatus;
  source: SourceKind;
  webSources?: WebSource[];      // when source === "web"
  derivedFromAnswerId?: string;  // set for Derived Answers
  version: number;
  updatedAt: string;
}

interface Question {
  id: string;
  body: string;                  // Markdown with \ce{}
  chapter?: string;
  topics: string[];
  answers: Answer[];
  similarQuestionIds: string[];
  usedInPaperIds: string[];
  createdAt: string;
}

interface PaperItem {
  questionId: string;
  answerStyle: AnswerStyle;
  customStyleName?: string;      // only when answerStyle === "custom"
  answerId?: string;             // the current Answer in that style, if any
}
interface Paper { id: string; title: string; items: PaperItem[]; updatedAt: string }
```

### Endpoints

| Method and path | Purpose |
|---|---|
| `POST /auth/login`, `POST /auth/logout`, `GET /me` | Session |
| `POST /auth/password` | `{ currentPassword, newPassword }`: change password (400 `bad_password` when the current one is wrong) |
| `GET /conversations`, `POST /conversations`, `GET /conversations/:id` | Chat history |
| `POST /conversations/:id/messages` | Send a message; the response is an **SSE stream** (events below) |
| `GET /questions?q=&status=&chapter=&topic=&style=&no_chapter=&limit=&offset=` | Bank search and filters. `status` is a `VerificationStatus`, or `none`: Questions with no Answer. `no_chapter=true`: Questions with no chapter (ASSUMPTIONS.md A42). `limit` (1–100) and `offset` page the list; without `limit`, every match (ASSUMPTIONS.md A38) |
| `GET /chapters` | `ChapterSummary[]`: the Bank's chapter sections (ASSUMPTIONS.md A39) |
| `GET /tags` | `{ chapters: string[], topics: string[] }`: the options for the Bank filters |
| `GET /questions/:id`, `DELETE /questions/:id`, `PATCH /questions/:id` (tags) | Question detail |
| `POST /questions/:id/answers` | `{ style, customStyleName?, body, approve? }` written by the Teacher, or `{ style, customStyleName?, draft: true }` for an AI draft |
| `PUT /answers/:id` | `{ body, approve: boolean }`: Save & Approve vs Save as Unverified |
| `POST /answers/:id/approve`, `POST /answers/:id/revoke` | Explicit Teacher actions only |
| `POST /answers/:id/unapprove` | The Undo after Approve |
| `DELETE /answers/:id` | Delete an Answer; `204` |
| `GET /answers/:id/versions` | Version history |
| `POST /match-decisions` | `{ newQuestionId, candidateQuestionId, decision: "same" \| "different", conversationId? }`. From a chat MatchPrompt, send `conversationId`: the reply is an **SSE stream** like a message's |
| `GET /review` | `{ answersToCheck, possibleDuplicates, importResults }`, each a list |
| `POST /imports` (multipart, one `ownCheckedWork` flag per file), `GET /imports/:id` | Import and its progress and summary |
| `POST /import-results/:id/accept`, `POST /import-results/:id/discard` | Review extracted items |
| `GET /papers`, `POST /papers`, `GET /papers/:id`, `PUT /papers/:id`, `DELETE /papers/:id` | Papers |
| `GET /papers/:id/export-check` | `{ unverified: PaperItem[] }` before export |
| `POST /papers/:id/export` | `{ acceptUnverified: boolean }`, returns `{ questionPaperUrl, answerKeyUrl }` |
| `GET /papers/:id/preview` | Formatted HTML of both documents for the Preview modal: an HTML fragment, maths as MathML, each block a `<div data-custom-style="CC Question">` (or `CC Answer Style`, `CC Answer`) to style like the Word file |
| `GET /settings`, `PUT /settings` | `{ preferredSites: string[] }` |
| `POST /uploads/images` | Image attachments for the editor; returns `{ url }` to put in the Markdown |
| `GET /files/{area}/{name}` | Downloads: uploaded images (`uploads`) and exported Word files (`exports`). Every URL the API returns for a file points here |

### Chat stream events

| Event | Data | What the UI does |
|---|---|---|
| `status` | `{ text }` e.g. "Searching the web…" | Update the single status line |
| `text_delta` | `{ text }` | Add to the plain reply text |
| `match_candidate` | `{ newQuestionId, candidate: Question }` | Show the MatchPrompt and wait for the Teacher's choice |
| `answer` | `{ answer: Answer, references?: string[] }` | Show or update an AnswerCard |
| `question_saved` | `{ questionId }` | Show "Saved to your bank · Undo" |
| `paper_created` | `{ paper: Paper, summary }` | Show the PaperSummaryCard |
| `approval_requested` | `{ answerId }` | The Teacher asked in chat to approve an Answer: scroll to its AnswerCard and highlight the Approve button. Never approve automatically |
| `done` / `error` | `{}` / `{ message }` | End the stream / show the error in the chat |

`summary` in `paper_created` is `{ questions, verified, unverified, missing }` (counts).

### Request and response bodies

The table above names the endpoints; these are their bodies where the table doesn't spell them out. Every Answer write (`POST /questions/:id/answers`, `PUT /answers/:id`, approve, revoke, unapprove) returns the updated `Answer`.

```ts
// auth and settings
interface LoginRequest { email: string; password: string }
interface Me { id: string; email: string; name: string }
interface Settings { preferredSites: string[] }

// chat
interface ConversationSummary { id: string; title?: string; createdAt: string }  // GET /conversations, POST /conversations
interface Conversation extends ConversationSummary {                             // GET /conversations/:id
  // One `assistant` message per turn. `events`: what the turn showed live, rebuilt from the stored tool calls
  // (backend A33), each `{ type: <chat stream event name>, ...its data }`; empty for the Teacher's messages.
  messages: { id: string; role: "user" | "assistant"; text: string; createdAt: string; events: ChatEvent[] }[];
}
// POST /conversations/:id/messages and chat Match decisions: 409 `turn_running` while that chat's turn runs (A32)
interface SendMessageRequest { text: string }

// questions and answers
// GET /questions → Question[]; GET /questions/:id → Question
interface ChapterSummary { chapter: string | null; questionCount: number; toCheckCount: number }  // GET /chapters, sorted, null last
interface UpdateQuestionTagsRequest { chapter?: string; topics?: string[] }  // PATCH: fields left out stay as they are
interface AnswerVersion {                                                     // GET /answers/:id/versions → AnswerVersion[]
  id: string; version: number; body: string; author: "teacher" | "ai" | "import";
  webSources: WebSource[]; status: VerificationStatus; createdAt: string;
}

// match decisions and review
// POST /match-decisions (Review's possible duplicates) → { question: Question }
// POST /match-decisions from a chat MatchPrompt, with conversationId → SSE (chat stream events):
//   same: text_delta, one answer per Verified Answer of the stored Question, done (no model call)
//   different: a new turn that drafts an Answer to the new Question
//   409 match_out_of_date once the chat has moved on (the Teacher sent another message)
interface ReviewResponse {
  answersToCheck: { question: Question; answer: Answer }[];
  possibleDuplicates: { id: string; newQuestion: Question; candidate: Question }[];
  importResults: ImportResult[];
}
interface ImportResult {
  id: string; importId: string; filename: string;
  questionMd: string; answerMd?: string; styleGuess: AnswerStyle; createdAt: string;
  ownCheckedWork: boolean;       // the tick the Teacher gave the file at Import
}
// POST /import-results/:id/accept: { questionMd?, answerMd? } (edited text) → { question: Question }

// imports
// POST /imports → { imports: ImportStatus[] }; GET /imports/:id → ImportStatus
interface ImportStatus {
  id: string; filename: string; ownCheckedWork: boolean;
  state: "queued" | "running" | "done" | "failed";
  format?: "own" | "other";
  summary?: { questionsAdded: number; possibleDuplicates: number; needsReview: number; unreadable: number };
  error?: string;                // why the file couldn't be read, in plain words
}

// papers
interface PaperItemInput { questionId: string; answerStyle: AnswerStyle; customStyleName?: string }
// POST /papers { title, items?: PaperItemInput[] } → Paper; PUT /papers/:id { title, items: PaperItemInput[] } → Paper
interface PaperListItem {                                                               // GET /papers
  id: string; title: string; questionCount: number;
  verifiedCount: number; unverifiedCount: number; missingCount: number;  // "12 ✓ · 3 !"; unverified includes used_unreviewed
  updatedAt: string;
}
interface PreviewResponse { questionPaperHtml: string; answerKeyHtml: string }                   // GET /papers/:id/preview
```

## 9. Loading, empty and error states

- **Loading**: skeleton rows for lists, and the single status line in chat. Avoid full-screen spinners.
- **Empty**: every list has an EmptyState with one sentence and one action (see each screen).
- **Errors**: a short message in plain words near where it happened, with **Try again**. Never show stack traces or raw JSON. If the chat stream breaks, keep everything received so far and offer **Retry**.
- **Offline or session expired**: a thin banner at the top. Send the Teacher to Login when the session has expired, and come back to the same page afterwards.

## 10. Accessibility

- Every action works with the keyboard, and focus is always visible.
- Status is never shown by colour alone (icon plus label).
- Dialogs keep keyboard focus inside them and close with Esc.
- Text contrast meets WCAG AA in both themes.
- KaTeX output includes text readable by screen readers (the default MathML output is fine).

## 11. Out of scope for v1

- Anything students see or log into
- Notes and lesson plans
- Drawing or labelling structures (the Teacher uses ChemDraw and attaches images)
- Automatic chemistry checks
- Mobile layouts
- Multiple Teachers, sharing, roles
- Charts and analytics screens

## 12. Done when

- [ ] All screens in section 5 work against the MSW mocks, including empty, loading and error states
- [ ] Every rule in section 6 has been checked by hand
- [ ] `\ce{}` formulas, reaction equations and inline maths display correctly in chat, Bank, Review, Paper builder and Preview
- [ ] A first-time user can go from an empty bank → Import → Review → Paper → Export without help
- [ ] Every screen has at most one primary button, and no screen shows sources, history or tags unless asked
- [ ] Keyboard-only use works for Approve, Edit, Save & Approve, reordering Papers and Export
- [ ] Light and dark themes both pass contrast checks
