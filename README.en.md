# Codex Context Panel

[简体中文](README.md) · **English**

See how much of the context window your current Codex conversation uses. Pin **Summary** on the right, then expand **上下文** (Context) to see which files and tool calls account for the most tokens.

| Platform | Download v1.3.0 | Install |
| --- | --- | --- |
| Windows 11 or Windows 10 22H2, x64 | **[Windows EXE · 7.40 MB](https://github.com/HTY679/codex-context-panel/releases/download/v1.3.0/Codex-Context-Panel-Windows-x64.exe)** · [SHA-256](https://github.com/HTY679/codex-context-panel/releases/download/v1.3.0/Codex-Context-Panel-Windows-x64.exe.sha256) | Double-click the EXE. |
| macOS 13 or later, Apple Silicon | **[macOS ZIP · 4.91 MB](https://github.com/HTY679/codex-context-panel/releases/download/v1.3.0/Codex-Context-Panel-macOS-arm64.zip)** · [SHA-256](https://github.com/HTY679/codex-context-panel/releases/download/v1.3.0/Codex-Context-Panel-macOS-arm64.zip.sha256) | Unzip and double-click **Codex Context Panel.app**. |

Both packages include the runtime and tokenizer. You can install them offline. You don’t need to install Python, Git, or developer tools.

**Language** · The panel and installer currently use Chinese labels. This guide pairs the labels you’ll see with their English meanings.

[Windows setup](#windows) · [macOS setup](#macos) · [Reading the panel](#reading-the-panel) · [Release history](https://github.com/HTY679/codex-context-panel/releases)

<p>
  <img src="docs/screenshots/windows-files.png" alt="Light mode showing files ranked by estimated token usage" width="290">
  <img src="docs/screenshots/windows-tools.png" alt="Dark mode showing tool calls ranked by estimated token usage" width="290">
</p>

Windows previews use sample data. [macOS file ranking](docs/screenshots/读取文件排行.png) · [Task timeline](docs/screenshots/目标时间线示例.png) · [Decision tree](docs/screenshots/决策树示例.png) · [Git branches](docs/screenshots/分支示例.png)

## Setup

The panel runs alongside the Codex desktop app. It draws a native overlay in the space below the existing Summary sections and leaves the Codex installation untouched. Open a **local conversation** and keep Codex in the foreground. Usage appears once Codex has recorded a request.

### Windows

1. Run the EXE under your Windows account. It installs in `%LOCALAPPDATA%\CodexContextPanel` and adds a system tray icon. No administrator access is needed.
2. In Codex, pin **Summary** on the right. Click **上下文** (Context) below the existing sections.
3. Right-click the tray icon to check status, toggle **登录 Windows 时启动助手** (Start at sign-in), or select **退出** (Quit). The helper starts at sign-in by default. Run the EXE again to restart it.

**If the panel stays hidden**, leave about 80 logical pixels free below the Summary content. Windows recognizes English and Chinese Summary headings. A generic or duplicate window title can prevent the panel from matching the right conversation. The helper reads local files under `%USERPROFILE%\.codex` and skips network drives and redirected folders.

To uninstall, turn off Start at sign-in, quit the helper, then delete `%LOCALAPPDATA%\CodexContextPanel`. Keep your `.codex` folder, which contains your conversations.

The EXE is unsigned. Verify the download source and checksum before running it. We tested the Windows build with sample conversations and a simulated Summary pane. Placement in a live Codex desktop session still needs verification.

### macOS

1. Open the unzipped installer and wait for it to finish. Open Codex.
2. In **System Settings → Privacy & Security → Accessibility**, allow **Codex 上下文助手**. The helper uses Accessibility to locate the Summary pane.
3. Pin **Summary** in a local chat and click **上下文** (Context). The helper starts the panel when Codex opens. You can now delete the downloaded ZIP and installer.

The helper lives at `~/Applications/Codex 上下文助手.app`. A per-user LaunchAgent starts it at login. To update, run the new installer. macOS may ask for Accessibility permission again.

The app is locally signed and has not been notarized by Apple. If macOS blocks it, review the checksum and [Apple’s guidance on opening downloaded apps](https://support.apple.com/en-us/102445).

<details>
<summary>Terminal install, compatibility check, and startup controls</summary>

Review the [install script](https://github.com/HTY679/codex-context-panel/blob/v1.3.0/install.sh) before running it. It downloads v1.3.0 and checks the ZIP’s SHA-256 digest before opening the installer.

```sh
curl -fsSL https://raw.githubusercontent.com/HTY679/codex-context-panel/v1.3.0/install.sh | /bin/bash
```

To check the unzipped app without installing it, run this command from the folder containing the app.

```sh
"./Codex Context Panel.app/Contents/MacOS/InstallPanel" --check
```

After installation, check the helper and panel separately.

```sh
PANEL="$HOME/.codex/skills/context-panel/scripts/panelctl"
"$PANEL" agent status
"$PANEL" status
```

The helper reports `true` for `trusted` when it has Accessibility permission. The panel reports `attached` when it is visible. Run `"$PANEL" agent disable` to turn off automatic startup or `"$PANEL" agent enable` to restore it.

</details>

## Reading the panel

The header shows input tokens, cached input, remaining context, and compaction count for the active conversation. The chart tracks up to 18 recent requests. Each point represents one request’s context usage. Cached tokens count once.

| Label in the app | What it shows |
| --- | --- |
| 上下文组成 · Context breakdown | Estimated shares for user messages, model replies, file reads, tool calls, and other input. |
| 读取文件 · Files read | Expand to rank files by the amount of file content retained in the latest request. |
| 工具调用 · Tool calls | Expand to rank tools by their names, arguments, and returned text. File content already counted under Files read is excluded. |
| 其他 · Other | Expand to inspect tool definitions, skills, memory, instructions, and unattributed input. |
| 任务目标 / 已完成工作 · Goals / Completed work | Follow the conversation’s tasks and progress in chronological order. |
| 关键决策 · Key decisions | Review decisions grouped by the task they relate to. |
| Git 分支 · Git branches | See local and remote-tracking branches when the project has a configured remote. |

The main breakdown shows each category’s share of the full input. Expand a category to see each item’s share of that category. For example, a file with 2,000 tokens accounts for 20% of a 10,000-token **Files read** category.

## Privacy and accuracy

The panel reads Codex session logs on your device and opens the local index in read-only mode. It never uploads conversations, fetches Git branches, or switches branches. Collapse the panel before sharing your screen if task text, filenames, or branch names are sensitive.

Total input comes from Codex usage records. Category estimates use the bundled tokenizer. When output from several files cannot be separated reliably, the panel groups it under **合并读取** (Combined read). Images, compaction summaries, and formatting overhead can contribute to **未细分** (Unattributed). Use the estimates to understand context usage. Billing and account quotas are outside the scope of the panel.

## Development

### Windows build

Run `python -I -B -X utf8 windows/build.py` on x64 Windows with Python 3.10 or later. The script verifies the embedded runtime and tokenizer, compiles the WPF app with the system .NET Framework compiler, and tests the packaged app with sample data. [Windows build history](https://github.com/HTY679/codex-context-panel/actions/workflows/windows.yml)

### macOS build

Install Xcode Command Line Tools for development. The release builder reads staged sources from the Git index and compiles [CPython 3.13.18](https://www.python.org/downloads/release/python-31318/) in a temporary directory. The separate `Install.command` source installer requires Apple’s Python 3.9.

```sh
/usr/bin/python3 -B -Werror -m unittest discover -s tests
sh tests/scroll/run.sh
/usr/bin/python3 -I -B tests/preview/render.py
/usr/bin/python3 -I -B scripts/build_release.py
/usr/bin/python3 -I -B tests/check_release.py
```

Both builds write packages and SHA-256 checksums to `dist/`. The [vocabulary tests](tests/test_packed_vocab.py) compare all 199,998 token mappings against the original table.

## Credits

Both packages include [tiktoken 0.12.0](https://github.com/openai/tiktoken), its [MIT license](vendor/tiktoken-0.12.0.dist-info/licenses/LICENSE), and the [o200k_base vocabulary](https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken). The context usage and trend views were inspired by [dsh-context](https://github.com/bowenliang123/dsh-context#readme).
