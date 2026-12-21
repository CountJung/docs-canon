# Open work

Use [GitHub Issues](https://github.com/CountJung/docs-canon/issues) to propose a change. Track accepted work here with a stable ID. Move completed work to [version history](HISTORY.md).

| Status | ID | Task | Next | Owner | Acceptance | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| In Progress | [CI-1](#ci-1) | Verify the release on four runners | Build the ZIP and exercise clean installs, startup and tests | Maintainer | Windows, Ubuntu and both macOS architectures pass | Workflow prepared |
| Review | [FLOW-1](#flow-1) | Stop when the planner needs input | Exercise plan, blocked and needs-user replies | Maintainer | A blocked plan never reaches a worker | Local tests passed |
| Review | [FLOW-2](#flow-2) | Scope files to each step | Restrict reads, edits, review changes and feedback | Maintainer | Only assigned steps receive content | Local tests passed |
| Review | [BOARD-1](#board-1) | Browse project files | Check the tree, search, selection and preview | Maintainer | Only allowed files can be attached | Local tests passed |
| Review | [BOARD-2](#board-2) | Attach screenshots | Check paste, drop, preview, privacy and adapter support | Maintainer | Only approved image recipients receive content | Local tests passed |
| Review | [BOARD-3](#board-3) | Collapse long lists | Check lane, checklist and step folding | Maintainer | Keep progress and urgent controls visible | Local tests passed |
| In Progress | [REL-1](#rel-1) | Publish 1.4.6 | Review documentation and verify the public ZIP | Maintainer | Tag, hash, adapters and download agree | Candidate prepared |
| Backlog | [QA-1](#qa-1) | Verify a clean macOS installation | Install the release ZIP in a disposable macOS profile | Maintainer | Installer, link and board lifecycle pass | Bash syntax checked on Windows. Native run pending. |
| Backlog | [QA-2](#qa-2) | Verify a clean Linux installation | Install the release ZIP in a disposable Linux profile | Maintainer | Install, start, stop and reinstall pass | Bash syntax checked on Windows. Native run pending. |

### QA-1

The Windows release check covered Bash syntax. On macOS, verify the installer, the shared skill link, board startup and shutdown. Use synthetic project data and keep provider messaging off.

### QA-2

On Linux, verify those same operations with a clean profile. Check that a second installation with unchanged files preserves the existing skill.

### CI-1

Verify the release on four runners. Build the ZIP and exercise clean installs, startup and tests. Windows, Ubuntu and both macOS architectures pass.

### FLOW-1

Stop when the planner needs input. Exercise plan, blocked and needs-user replies. A blocked plan never reaches a worker.

### FLOW-2

Scope files to each step. Restrict reads, edits, review changes and feedback. Only assigned steps receive content.

### BOARD-1

Browse project files. Check the tree, search, selection and preview. Only allowed files can be attached.

### BOARD-2

Attach screenshots. Check paste, drop, preview, privacy and adapter support. Only approved image recipients receive content.

### BOARD-3

Collapse long lists. Check lane, checklist and step folding. Keep progress and urgent controls visible.

### REL-1

Publish 1.4.6. Review documentation and verify the public ZIP. Tag, hash, adapters and download agree.
