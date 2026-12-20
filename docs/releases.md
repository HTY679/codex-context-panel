# Publishing a signed desktop update

The installed panel checks [the latest stable manifest](https://github.com/HTY679/codex-context-panel/releases/latest/download/updates-v1.txt). GitHub prereleases and draft releases are outside this channel. Publishing a ZIP or EXE alone will leave existing installations on their current version.

1. Bump the stable `x.y.z` in `VERSION`, `windows/Program.cs` and `windows/app.manifest`. Commit the runtime sources. Build the Windows EXE using the repository workflow and download the tested `windows-x64` artifact into `dist/`.
2. On the maintainer’s Mac, run `/usr/bin/python3 -I -B scripts/build_release.py` and `/usr/bin/python3 -I -B tests/check_release.py`. The builder reads the Git index. Use the same revision for both platforms.
3. Update the version and macOS ZIP digest in `install.sh`, download links and sizes in both READMEs and the Chinese guide. Commit and push the release revision. Prepare release notes in `dist/notes.md`.
4. From the repository root, run `./scripts/publish_release.sh dist/notes.md` once. It checks the two versioned builds against their SHA-256 files, signs the manifest locally, and publishes five release assets at the current commit. Keep the asset names unchanged.
5. Verify the published files and use **Check for updates** on a previous installation. Wait for the panel to update with Codex in the background.

## Signing key

Keep the private key at `~/.config/codex-context-panel/release-signing.pem` with owner-only access. Keep a separate secure backup. Never add it to the repository, a release, or a CI artifact. Both clients verify against the public key compiled into the app. Replacing a lost key requires a manually installed version with a new trust anchor.

The manifest has five LF-terminated ASCII lines. The first four are the format identifier `codex-context-panel-v1`, the version without the leading `v`, the macOS byte count and lowercase SHA-256 separated by a single space, and the Windows byte count and SHA-256 in the same format. The last line is a base64 RSA-3072 PKCS#1 v1.5 SHA-256 signature over the first four lines including the fourth line’s LF. The clients construct download URLs from fixed repository and platform names. The signed test fixture under `tests/` contains only synthetic inputs.
