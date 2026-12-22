# Version history

## Unreleased

### RELAY-1 — Ordered chat · 2026-12-22 (Done)

[Ordered relay](../skills/docs-canon/README.md#순차-자동-전달) collects text from 2–8 steps. The first reply went only to Claude. The final three greetings included one reported model ID and two explicitly requested IDs.

| Field | Result |
| --- | --- |
| Owner | Codex |
| Evidence | Passed one live submission with four replies in order from Codex → Claude Code → Antigravity → Codex. Offline tests passed for cancellation, partial results, consent, sensitive text, model attribution and redraws. |

### ARCHIVE-1 — Earlier completions and holds · 2026-12-22 (Done)

[Older cards](../skills/docs-canon/README.md#오래된-카드-찾기) stay searchable in separate sections for earlier completions and long-term holds. Dates and workflow states stay in the original documents.

| Field | Result |
| --- | --- |
| Owner | Codex |
| Evidence | English and Korean Chromium checks passed for totals, expansion, search and opening a card. Regression tests passed for date boundaries and unknown dates. |

### OFFICE-1 (Done)

Start an [office workflow](../skills/docs-canon/references/office.md) in a document folder without Git. Accounting, reporting, legal, medical and general office work each start with four cards. The owner decides whether to approve the result. Tests cover all five workflows, existing files, translated views and unfinished prerequisites.

### OFFICE-2 (Done)

Find installed skills first. For missing capabilities, compare public directories locally. Review a standalone guide and its license before adding it to one project. A trial import of a public meeting guide found the same files on a second run and left them unchanged.

### OFFICE-3 (Done)

Humanize is on by default for document prose. The board adds editing guidance to worker and report steps, leaving the selected task skill in place. A local Chromium check switched editing off and back on for an accounting card and a project card. No messages went to AI providers.

## v1.5.0

Run a batch from the board or the command line. Review its scope, pause at a safe boundary or interrupt the current process, then inspect the checkpoint before resuming. The local journal upgrades separately from the skill. A new change request reopens the board without restarting paused work. At task intake, agents look for a relevant procedure and create a focused project skill if needed.

[Release and hosted verification](https://github.com/CountJung/docs-canon/releases/tag/v1.5.0) · [Usage and recovery](../skills/docs-canon/README.md#150-일괄-실행)

The Windows package passed 211 regression tests with no skips. Browser checks ran on Chromium, Firefox and WebKit. Local project checks ran on the working board. Provider replies and limits were simulated. No subscription messages were sent.

### BATCH-1 — Select and order batches (Done)

- Owner: Maintainer
- Evidence: Passed range, selection, custom task, duplicate ID, dependency and stale plan tests.

### BATCH-2 — Pause and resume workflows (Done)

- Owner: Maintainer
- Evidence: The local board paused after one of seven cards. Reload and explicit approval resumed the run to seven of seven. Child process interruption and stop passed in temporary projects.

### BATCH-3 — Preserve checkpoints across upgrades (Done)

- Owner: Maintainer
- Evidence: Passed migration of a paused run, backup, rollback, incompatible database, stale writer and interrupted run tests.

### BATCH-4 — Reuse collaboration steps (Done)

- Owner: Maintainer
- Evidence: Simulated plan, edit, review, rework, verification and approval produced the expected file. Project skill discovery passed.

### BATCH-5 — Check the project and preserve results (Done)

- Owner: Maintainer
- Evidence: Real local commands passed. A failed check, a changed output and uncertain finalization each prevented automatic continuation.

### BATCH-6 — Enforce workflow limits (Done)

- Owner: Maintainer
- Evidence: Call limits, simulated quota exhaustion, review stops, changed scope and independent work past a blocked card passed.

### BATCH-7 — Restore the board and verify the release path (Done)

- Owner: Maintainer
- Evidence: Browser restart, wide desktop layouts and CLI recovery passed. Clean profile checks now run the queue, restart and read the same run on each hosted OS.

## v1.4.7

Choose a model on the card, then prepare a message or assign a workflow. Review the proposed files and recipients before execution. Switch between open windows without losing drafts. Dashboard counts follow the active filters. The skill now explains when to update an existing procedure or create a project skill.

[Release and verification results](https://github.com/CountJung/docs-canon/releases/tag/v1.4.7)

The Windows package checks passed 186 tests. Local Chromium, Firefox and WebKit checks covered desktop and mobile widths, with English and Korean across the suite. Workflow replies were simulated. No subscription messages were sent.

### BOARD-4 — Route a card to the selected agent and model (Done)

- Owner: Maintainer
- Evidence: Card and model routing passed in both languages. A repeated handoff preserved the user’s notes and the workflow kept its first model after a template change.

### FLOW-3 — Review the sharing scope before running a workflow (Done)

- Owner: Maintainer
- Evidence: Sharing checks passed. The execution button stayed disabled until all relevant confirmations were checked. Changing the scope invalidated approval. Stopping a tab during discovery prevented a late start.

### FLOW-4 — Make reference and editable files optional (Done)

- Owner: Maintainer
- Evidence: File scope tests passed. Local selection preserved explicit read access. Tests covered ignored or sensitive files, no match, a proposed new path, preview changes and reviewed edits before applying.

### BOARD-5 — Move and switch between open board windows (Done)

- Owner: Maintainer
- Evidence: Pointer and keyboard movement, focus switching, minimization, Escape and isolated drafts passed. The narrow screen keeps model selection above the two actions.
- Firefox initially pushed the actions below the viewport on tall cards. Scrolling inside the window kept both buttons fully visible in all three local browsers.

### SKILL-1 — Preserve reusable fixes in relevant skills (Done)

- Owner: Maintainer
- Evidence: The document checks passed. The entry point and task checklist link to the existing skill update and new project skill procedure. Reviewed first discovery, duplicate, permission and repeat cases.

### BOARD-6 — Match dashboard totals with the current lanes (Done)

- Owner: Maintainer
- Evidence: Browser count checks passed. The working project displayed 16 cards across two populated lanes during verification. Search, filtering, zero results and folded columns matched the dashboard.

### REL-2 — Prepare the 1.4.7 release (Done)

- Owner: Maintainer
- Evidence: The Windows checkout and installed package each passed 186 tests. Codex, Claude Code and Antigravity started and reused the 1.4.7 board. After restarting the project board, Firefox kept the title and both actions in view when a long card scrolled to the bottom. Both actions kept the selected model. Execution remained disabled before sharing confirmation.

## v1.4.6

[Hosted verification](https://github.com/CountJung/docs-canon/actions/runs/50748196252) ran against package commit `296b933`. Chromium, Firefox and WebKit passed the browser checks. Provider replies were simulated. No subscription messages were sent.

### CI-1 — Test the release on GitHub Actions (Done)

- Owner: Maintainer
- Evidence: All six jobs passed. Windows ran 180 tests twice. Both macOS and both Ubuntu jobs passed 177 tests per installation and skipped three Windows-only checks.

### FLOW-1 — Stop a plan that needs user input (Done)

- Owner: Maintainer
- Evidence: Planner checks passed. The built-in docs-canon guidance stays in the assigned role. A blocked plan or a user decision stops execution before the worker runs.

### FLOW-2 — Limit each step to its assigned materials (Done)

- Owner: Maintainer
- Evidence: Scope tests passed for read and edit access, review diffs and targeted rework. The preview freezes the selected recipients and attachments until you edit the plan.

### BOARD-1 — Select project files in the side panel (Done)

- Owner: Maintainer
- Evidence: Tree, search, file preview and assignment checks passed. The browser excludes ignored files, sensitive paths and links that could lead outside the project.

### BOARD-2 — Review screenshots before sharing (Done)

- Owner: Maintainer
- Evidence: Paste, preview, redaction and recipient checks passed. Codex and Claude Code accept images. Antigravity uses text. The system screen picker requires manual permission.

### BOARD-3 — Fold long card lists and workflow steps (Done)

- Owner: Maintainer
- Evidence: Lane, checklist and middle-step controls passed browser checks. The local project board fit widths of 375, 768, 1280 and 1920 pixels.

### QA-1 — Install and restart on macOS (Done)

- Owner: Maintainer
- Evidence: Apple silicon and Intel jobs passed clean installation, unchanged reinstallation, shared skill links and board startup, reuse and shutdown. Multiline rules now use the environment in awk. The local server skips reverse DNS.

### QA-2 — Install and restart on Linux (Done)

- Owner: Maintainer
- Evidence: Ubuntu 22.04 with Python 3.9 and Ubuntu 24.04 with Python 3.13 passed installation, reinstallation, shared skill links and the board lifecycle.

### REL-1 — Prepare the 1.4.6 release (Done)

- Owner: Maintainer
- Evidence: All 45 package files passed Git comparison. Local checks passed through the Codex, Claude Code and Antigravity entries. See the [release ZIP and checksum](https://github.com/CountJung/docs-canon/releases/tag/v1.4.6).

## v1.4.5

The first GitHub release packages the existing docs-canon skill, checker and local board. Earlier feature notes are in the [skill manual](../skills/docs-canon/README.md).

- Customize per-card planning, implementation, review, bounded rework and verification. Review the file diff before applying it.
- Start from existing Markdown or initialize missing task documents. Keep task IDs across handoffs and translated documents.
- Use English or Korean menus and request additional document languages.

### PUB-1 — Public package validation (Done)

Packaging checks passed on Windows. A clean installation ran 158 tests without skips. A separate simulated English locale passed 99 checker and initialization tests. No live subscription messages were sent in these checks.

[GitHub releases and checksums](https://github.com/CountJung/docs-canon/releases) · [Release procedure](RELEASING.md)
