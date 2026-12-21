# Version history

## v1.4.5

The first GitHub release packages the existing docs-canon skill, checker and local board. Earlier feature notes are in the [skill manual](../skills/docs-canon/README.md).

- Customize per-card planning, implementation, review, bounded rework and verification. Review the file diff before applying it.
- Start from existing Markdown or initialize missing task documents. Keep task IDs across handoffs and translated documents.
- Use English or Korean menus and request additional document languages.

### PUB-1 — Public package validation (Done)

Packaging checks passed on Windows. A clean installation ran 158 tests without skips. A separate simulated English locale passed 99 checker and initialization tests. No live subscription messages were sent in these checks.

[GitHub releases and checksums](https://github.com/CountJung/docs-canon/releases) · [Release procedure](RELEASING.md)
