# Open work

Use [GitHub Issues](https://github.com/CountJung/docs-canon/issues) to propose a change. Track accepted work here with a stable ID. Move completed work to [version history](HISTORY.md).

| Status | ID | Task | Next | Owner | Acceptance | Evidence |
| --- | --- | --- | --- | --- | --- | --- |
| Backlog | [QA-1](#qa-1) | Verify a clean macOS installation | Install the release ZIP in a disposable macOS profile | Maintainer | Installer, link and board lifecycle pass | Bash syntax checked on Windows. Native run pending. |
| Backlog | [QA-2](#qa-2) | Verify a clean Linux installation | Install the release ZIP in a disposable Linux profile | Maintainer | Install, start, stop and reinstall pass | Bash syntax checked on Windows. Native run pending. |

### QA-1

The Windows release check covered Bash syntax. On macOS, verify the installer, the shared skill link, board startup and shutdown. Use synthetic project data and keep provider messaging off.

### QA-2

On Linux, verify those same operations with a clean profile. Check that a second installation with unchanged files preserves the existing skill.
