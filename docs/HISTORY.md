# Version history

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
