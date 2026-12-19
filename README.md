# Codex Context Panel

在 macOS 版 Codex 的右侧「摘要」里查看当前对话的上下文用量。展开后可以按 token 数找出占用最多的文件和工具，回顾任务、决策和已完成的工作。

**[下载 macOS 独立安装包](https://github.com/HTY679/codex-context-panel/releases/latest/download/Codex-Context-Panel-macOS-arm64.zip)** · [安装说明](#安装) · [更新记录](https://github.com/HTY679/codex-context-panel/releases) · [SHA-256](https://github.com/HTY679/codex-context-panel/releases/latest/download/Codex-Context-Panel-macOS-arm64.zip.sha256)

适用于 **Apple Silicon Mac · macOS 13 及以上**。解压后双击 **Codex Context Panel.app**。无需安装 Xcode、命令行开发工具、Python 或 Git。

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

## 安装

1. [下载安装包](https://github.com/HTY679/codex-context-panel/releases/latest/download/Codex-Context-Panel-macOS-arm64.zip)，解压后双击 **Codex Context Panel.app**。安装窗口会显示进度，无需打开终端。
2. 首次使用时打开 Codex，按安装窗口提示进入「系统设置 → 隐私与安全性 → 辅助功能」，允许 **Codex 上下文助手**。这项权限用于定位右侧摘要。
3. 在 Codex 桌面端打开本地对话，固定右侧「摘要」，点击「上下文」。以后会随 Codex 启动，可以删除下载的 ZIP 和解压出来的安装应用。

安装包包含编译好的面板、启动助手、独立的 Python 环境、SQLite、分词器和词表。解压后可以离线安装，无需管理员权限，不会更改系统 Python。更新时双击新版安装应用即可。从 v1.0 升级会替换旧版助手，macOS 可能要求重新确认辅助功能权限。

**如果 macOS 阻止打开**，本版使用本地签名，未经 Apple 公证。请核对下载来源和校验文件，参考 [Apple 的说明](https://support.apple.com/zh-cn/102445) 判断是否允许打开该应用。无需关闭系统安全保护。[查看安装窗口源码](native/Installer.swift) · [查看安装逻辑](scripts/packaged_install.py)

<details>
<summary>可选的终端安装和兼容性检查</summary>

确认信任[安装脚本](https://github.com/HTY679/codex-context-panel/blob/v1.1.0/install.sh)后，执行以下命令。脚本下载 v1.1.0，校验 SHA-256 后打开同一个安装窗口。

```sh
curl -fsSL https://raw.githubusercontent.com/HTY679/codex-context-panel/v1.1.0/install.sh | /bin/bash
```

若只想自检，请在解压目录中执行以下命令。它不会安装或注册启动项。

```sh
"./Codex Context Panel.app/Contents/MacOS/InstallPanel" --check
```

</details>

安装应用将技能放入 `~/.codex/skills/context-panel/`。启动助手位于 `~/Applications/Codex 上下文助手.app`，通过当前用户的 LaunchAgent 跟随 Codex 启动。助手使用辅助功能定位摘要，在旁边绘制无边框视图，不修改 Codex 安装包。客户端界面结构变化后可能需要适配。

## 状态和管理

```sh
S="$HOME/.codex/skills/context-panel/scripts"
"$S/panelctl" agent status
"$S/panelctl" status
```

启动助手的 `trusted` 为 `true` 表示已获授权，面板的 `state` 为 `attached` 表示当前可见。关闭自启动可执行 `"$S/panelctl" agent disable`。更多操作和故障排查见[使用说明](使用说明.md)。

## 数据与估算

当前原生面板在本机读取 Codex 会话日志和只读索引。Git 信息来自本地分支和远程跟踪记录。面板不会上传对话或联网拉取分支。展开内容可能含有任务文字、文件名和分支名，分享屏幕前可收起。

输入总量来自本地用量记录，缓存只计一次。分类按现有计数和本地分词结果估算。无法分开的多文件输出会合并显示，部分图片、压缩摘要和格式开销归入「未细分」。这些估算用于理解上下文占用，不适合作为计费依据。

## 开发与验证

仅开发者需要 Xcode Command Line Tools。保留的 `./Install.command` 用于从源码编译，需 Apple 的 Python 3.9 和源码附带的旧版扩展。普通用户请下载上方独立安装包。

```sh
/usr/bin/python3 -B -Werror -m unittest discover -s tests
sh tests/scroll/run.sh
/usr/bin/python3 -I -B tests/preview/render.py
/usr/bin/python3 -I -B scripts/build_release.py
/usr/bin/python3 -I -B tests/check_release.py
```

打包脚本从 Git 暂存区中选取源码与词表，首次构建会下载并校验固定版本的运行时、许可文件和分词器，在 `dist/` 下生成 ZIP 与 SHA-256 校验文件。安装测试使用临时用户目录和模拟启动服务，覆盖独立环境、文件与工具排行、升级及回滚。发布新版时请同步更新 `install.sh` 中的版本、校验值和上方命令的版本。

渲染脚本默认只读取 [demo.json](tests/preview/demo.json)，生成文档中的静态示例。加上 `--current-thread` 时会使用当前本地会话，生成的个人预览仅写入已忽略的 `output/`。早期浏览器版本的 `panel.py` 与 `web/` 保留用于回归测试和旧版迁移。

## 依赖与致谢

独立版内置 [python-build-standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) 的 CPython 3.13.18 与所需模块，许可文件随包存放在 `scripts/runtime/licenses/`。源码安装和独立安装分别使用适配自身 Python 版本的扩展。

内置 [tiktoken 0.12.0](https://github.com/openai/tiktoken) 的 macOS arm64 扩展、Python 包和 [o200k_base 词表](https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken)，保留其 [MIT 许可](vendor/tiktoken-0.12.0.dist-info/licenses/LICENSE)。用量与趋势展示参考了 [dsh-context](https://github.com/bowenliang123/dsh-context#readme)。
