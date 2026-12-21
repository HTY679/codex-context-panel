# Codex Context Panel

**简体中文** · [English](README.en.md)

在 Windows 和 macOS 版 Codex 的右侧「摘要」里查看当前对话的上下文用量。展开后可以按 token 数找出占用最多的文件和工具，回顾任务、决策和已完成的工作。

| 系统 | 独立安装包 | 使用方法 |
| --- | --- | --- |
| Windows 11 或 Windows 10 22H2，x64 | **[下载 Windows EXE（7.42 MB）](https://github.com/HTY679/codex-context-panel/releases/download/v1.5.1/Codex-Context-Panel-Windows-x64.exe)** · [SHA-256](https://github.com/HTY679/codex-context-panel/releases/download/v1.5.1/Codex-Context-Panel-Windows-x64.exe.sha256) | 双击运行，右键托盘图标管理 |
| macOS 13 及以上，Apple Silicon | **[下载 macOS ZIP（5.00 MB）](https://github.com/HTY679/codex-context-panel/releases/download/v1.5.1/Codex-Context-Panel-macOS-arm64.zip)** · [SHA-256](https://github.com/HTY679/codex-context-panel/releases/download/v1.5.1/Codex-Context-Panel-macOS-arm64.zip.sha256) | 解压后双击 Codex Context Panel.app |

**面板会跟随 Codex 切换中英文。** 右侧「摘要」的标题或分组改为英文时，「上下文」会变成「Context」。首次识别到标题之前，面板和安装程序一样使用系统语言（非中文系统显示英文）。对话原文、文件名、工具名和分支名保持原样。[查看英文界面](README.en.md)

两版都内置运行环境和离线词表，无需另装 Python、Git 或开发工具。下载后可以断网安装。[安装说明](#安装) · [更新记录](https://github.com/HTY679/codex-context-panel/releases)

<p>
  <img src="docs/screenshots/读取文件排行.png" alt="按占用从高到低查看文件" width="286">
  <img src="docs/screenshots/工具调用排行.png" alt="按占用从高到低查看工具调用" width="286">
</p>

预览均使用模拟数据。[深色模式](docs/screenshots/深色避让.png) · [任务时间线](docs/screenshots/目标时间线示例.png) · [决策树](docs/screenshots/决策树示例.png) · [Git 分支](docs/screenshots/分支示例.png)

## 功能

- 查看最近一次请求的输入、缓存、剩余窗口和压缩次数，以及最近 18 次请求的变化。
- 点击「读取文件」「工具调用」「其他」展开明细。文件和工具按占用降序排列，百分比以所选类别为分母。
- 按本地时间查看任务目标和完成记录。决策树按用户任务归组，关联远端的仓库还会显示本机已有的 Git 分支。
- 跟随前台会话、随 Codex 启动。顶部用量区固定，内容超出高度时可滚动或拖动滑块。

## 自动更新

**旧版用户只需手动安装一次 v1.5.0 或更高版本。** 此后默认每天向 GitHub 检查一次正式版。发现新版后，等 Codex 切到后台再安装，更新只会重启面板。正在使用的 Codex 和登录启动设置不受影响。

- **macOS** 用户右键「上下文」标题，**Windows** 用户右键系统托盘里的面板图标。
- 菜单里可以查看版本和状态，点「检查更新」或取消勾选「自动更新」。关闭后，手动检查只提示有无新版。
- 自动更新会验证发布清单的签名和安装包的 SHA-256。网络异常或校验失败时继续使用原版，稍后重试。检查更新只请求 GitHub 的发布文件，不发送对话、文件名或用量。

## 安装

### Windows x64

<p>
  <img src="docs/screenshots/windows-files.png" alt="Windows 浅色模式的文件排行" width="290">
  <img src="docs/screenshots/windows-tools.png" alt="Windows 深色模式的工具排行" width="290">
</p>

上图使用模拟会话，由 Windows 原生面板渲染。

1. [下载 Windows 独立版](https://github.com/HTY679/codex-context-panel/releases/download/v1.5.1/Codex-Context-Panel-Windows-x64.exe)，双击运行。它会安装到当前账户，在任务栏通知区域显示图标。无需管理员权限或命令行。
2. 打开 Codex 桌面端的本地对话，固定右侧「摘要」，在原有内容下方点击「上下文」。待产生第一条用量记录后即可查看统计。
3. 右键托盘图标可查看状态、更改「登录 Windows 时启动助手」或退出。默认登录时启动助手，前台 Codex 窗口匹配后才显示面板。重复打开安装程序可重新启动助手。

Windows 版面向 Intel 和 AMD 的 x64 设备，使用[系统内置的 .NET Framework](https://learn.microsoft.com/zh-cn/dotnet/framework/get-started/system-requirements) 和 Windows UI 自动化。内置 CPython 3.14.11、SQLite、tiktoken 和词表。EXE 尚未使用发布者证书签名，请核对下载来源和校验文件。已在 Windows 构建机上验证模拟窗口和会话，真实 Codex 的界面结构、语言和版本可能影响定位。

**没有出现面板时**，先右键托盘图标查看状态。确保是前台本地对话，摘要为中文或英文界面，原有内容下方至少留出约 80 个逻辑像素。若窗口标题过于笼统、对话重名或本地索引不匹配，面板会隐藏，避免误显示其他对话。请使用默认的本机 `%USERPROFILE%\.codex` 目录，暂不读取网络盘和重定向的目录。

**卸载**时，先在托盘菜单取消登录启动并退出，再删除 `%LOCALAPPDATA%\CodexContextPanel`。请保留存放 Codex 对话的 `.codex` 目录。

### macOS

1. [下载安装包](https://github.com/HTY679/codex-context-panel/releases/latest/download/Codex-Context-Panel-macOS-arm64.zip)，解压后双击 **Codex Context Panel.app**。安装窗口会显示进度，无需打开终端。
2. 首次使用时打开 Codex，按安装窗口提示进入「系统设置 → 隐私与安全性 → 辅助功能」，允许 **Codex 上下文助手**。这项权限用于定位右侧摘要。
3. 在 Codex 桌面端打开本地对话，固定右侧「摘要」，点击「上下文」。以后会随 Codex 启动，可以删除下载的 ZIP 和解压出来的安装应用。

安装包包含编译好的面板、启动助手、独立的 Python 环境、分词器和词表，使用 macOS 自带的 SQLite。解压后可以离线安装，无需管理员权限，不会更改系统 Python。若关闭自动更新，也可以双击新版安装应用手动升级。从 v1.0 升级会替换旧版助手，macOS 可能要求重新确认辅助功能权限。

**如果 macOS 阻止打开**，本版使用本地签名，未经 Apple 公证。请核对下载来源和校验文件，参考 [Apple 的说明](https://support.apple.com/zh-cn/102445) 判断是否允许打开该应用。无需关闭系统安全保护。[查看安装窗口源码](native/Installer.swift) · [查看安装逻辑](scripts/packaged_install.py)

<details>
<summary>可选的终端安装和兼容性检查</summary>

确认信任[安装脚本](https://github.com/HTY679/codex-context-panel/blob/v1.5.1/install.sh)后，执行以下命令。脚本下载 v1.5.1，校验 SHA-256 后打开同一个安装窗口。

```sh
curl -fsSL https://raw.githubusercontent.com/HTY679/codex-context-panel/v1.5.1/install.sh | /bin/bash
```

若只想自检，请在解压目录中执行以下命令。它不会安装或注册启动项。

```sh
"./Codex Context Panel.app/Contents/MacOS/InstallPanel" --check
```

</details>

macOS 安装应用将技能放入 `~/.codex/skills/context-panel/`。启动助手位于 `~/Applications/Codex 上下文助手.app`，通过当前用户的 LaunchAgent 跟随 Codex 启动。助手使用辅助功能定位摘要，在旁边绘制无边框视图，不修改 Codex 安装包。客户端界面结构变化后可能需要适配。

## macOS 状态和管理

```sh
S="$HOME/.codex/skills/context-panel/scripts"
"$S/panelctl" agent status
"$S/panelctl" status
```

启动助手的 `trusted` 为 `true` 表示已获授权，面板的 `state` 为 `attached` 表示当前可见。关闭自启动可执行 `"$S/panelctl" agent disable`。更多操作和故障排查见[使用说明](使用说明.md)。

**首次打开 Codex 时**，如果窗口先于摘要加载，面板会自动等待并重新定位。让本地对话保持在前台，固定右侧「摘要」，下方留出空位即可。无需来回切换应用。手动收起摘要或切换到其他标签时，面板会隐藏。

## 数据与估算

从 v1.3.0 起，安装包只保留面板用到的运行模块。两版使用同一份无损压缩的词表，测试会将还原后的 199,998 条记录逐一与原表比对。

当前原生面板在本机读取 Codex 会话日志和只读索引。Git 信息来自本地分支和远程跟踪记录。面板不会上传对话或联网拉取分支。展开内容可能含有任务文字、文件名和分支名，分享屏幕前可收起。

输入总量来自本地用量记录，缓存只计一次。分类按现有计数和本地分词结果估算。无法分开的多文件输出会合并显示，部分图片、压缩摘要和格式开销归入「未细分」。这些估算用于理解上下文占用，不适合作为计费依据。

## 发布自动更新

维护者在两端构建、验证后，将两个安装包及对应的校验文件放入 `dist/`，再按[发布说明](docs/releases.md)生成签名清单并上传。只有包含有效签名清单的正式版才会触发自动更新。

## 开发与验证

Windows 开发者可在 x64 Windows 上用 Python 3.10 或更新版本执行 `python -I -B -X utf8 windows/build.py`。脚本校验 [CPython 嵌入包](https://www.python.org/ftp/python/3.14.11/) 和 [tiktoken wheel](https://pypi.org/project/tiktoken/0.12.0/#files)，使用系统 .NET Framework 编译器构建 WPF 应用，把 EXE、校验文件和模拟预览输出到 `dist/`。自动化测试使用临时目录和模拟数据。[查看 Windows 构建](https://github.com/HTY679/codex-context-panel/actions/workflows/windows.yml)。

macOS 开发者需要 Xcode Command Line Tools。保留的 `./Install.command` 用于从源码编译，需 Apple 的 Python 3.9 和源码附带的旧版扩展。普通用户请下载上方独立安装包。

```sh
/usr/bin/python3 -B -Werror -m unittest discover -s tests
sh tests/scroll/run.sh
/usr/bin/python3 -I -B tests/preview/render.py
/usr/bin/python3 -I -B scripts/build_release.py
/usr/bin/python3 -I -B tests/check_release.py
```

在 Mac 上可用 `sh tests/cold_start/run.sh "/path/to/Google Chrome for Testing.app"` 单独测试冷启动。测试使用临时配置和本地页面，覆盖延迟加载、摘要重建与进程更换。运行测试的终端需要辅助功能权限。

打包脚本从 Git 暂存区中选取源码与词表，首次构建会下载并校验固定版本的 CPython 源码与分词器。脚本会在临时目录中编译运行环境，在 `dist/` 下生成 ZIP 与 SHA-256 校验文件。安装测试使用临时用户目录和模拟启动服务，覆盖独立环境、文件与工具排行、升级及回滚。发布新版时请同步更新 `install.sh` 中的版本、校验值和上方命令的版本。

渲染脚本默认只读取 [demo.json](tests/preview/demo.json)，生成文档中的静态示例。加上 `--current-thread` 时会使用当前本地会话，生成的个人预览仅写入已忽略的 `output/`。早期浏览器版本的 `panel.py` 与 `web/` 保留用于回归测试和旧版迁移。

## 依赖与致谢

macOS 独立版使用 [CPython 3.13.18 官方源码](https://www.python.org/downloads/release/python-31318/) 编译解释器，随包提供面板所需的模块，许可文件随包存放在 `scripts/runtime/licenses/`。源码安装和独立安装分别使用适配自身 Python 版本的扩展。

两版均内置 [tiktoken 0.12.0](https://github.com/openai/tiktoken) 的对应平台扩展、Python 包和 [o200k_base 词表](https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken)，保留其 [MIT 许可](vendor/tiktoken-0.12.0.dist-info/licenses/LICENSE)。用量与趋势展示参考了 [dsh-context](https://github.com/bowenliang123/dsh-context#readme)。
