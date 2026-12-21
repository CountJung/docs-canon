# Publishing a release

The installable skill lives in [skills/docs-canon](../skills/docs-canon/). Keep repository metadata, release automation and local settings outside that directory. The Git tag identifies the source. The release ZIP contains only the skill, with a single `docs-canon/` folder at the top.

## Prepare

1. Choose a version in `MAJOR.MINOR.PATCH` form. Use a patch for compatible fixes, a minor for compatible features and a major for breaking changes. Never move a published tag.
2. Review [open work](TODO.md). Update the package manual, `BOARD_VERSION` in `scripts/check_docs.py`, the client version in `scripts/board_chat.py` and the download links in the [repository README](../README.md). Write the release notes in [HISTORY.md](HISTORY.md).
3. Review the exact file list, license, contact details, generated files and potential credentials. Do not include personal settings, private tasks, logs, test captures or Git metadata.
4. From the repository root, run the commands below. Use `python3` if needed. For screen or behavior changes also exercise the affected board workflows. Separate simulated provider replies from actual service tests.

```sh
python -I -B -S -X utf8 skills/docs-canon/scripts/doctor.py
python -I -B -S -X utf8 skills/docs-canon/scripts/check_docs.py . --strict-warnings
git diff --cached --check
git ls-files skills/docs-canon
```

## Hosted verification

The [verification workflow](../.github/workflows/verify.yml) runs on main, codex branches, pull requests and manual dispatch. Verify the exact commit on Windows, Ubuntu, Apple silicon and Intel macOS. The [installer check](../.github/verify_release.py) compares the ZIP to Git and runs two installations in a temporary profile. The [browser check](../.github/test_board_ui.py) exercises the local board in Chromium, Firefox and WebKit. Keep provider credentials out of CI. WebKit coverage does not certify Safari or screen capture permission dialogs. Release 1.4.6 uses the requested patch increment.

## Package and publish

After independent review, commit the approved files. Inspect the commits being pushed. Create an annotated `vMAJOR.MINOR.PATCH` tag on that exact commit. For example, replace the version and use Git to export the tagged subdirectory.

```sh
git archive --format=zip --prefix=docs-canon/ -o docs-canon-X.Y.Z.zip vX.Y.Z:skills/docs-canon
```

Test the extracted ZIP with a clean user profile. Verify that the files equal the tagged tree and calculate SHA-256 for the ZIP. Publish a GitHub release from the verified tag, attaching `docs-canon-X.Y.Z.zip` and `SHA256SUMS`. Verify the public README, license, topics, tag commit, asset download and checksum from a signed-out client. Publish a new patch version for any correction to released files.
