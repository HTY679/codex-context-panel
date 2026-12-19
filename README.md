# Codex Context Panel

在 macOS 版 Codex 的右侧「摘要」里查看当前对话的上下文用量。展开后可以按 token 数找出占用最多的文件和工具，回顾任务、决策和已完成的工作。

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

适用于 Apple Silicon Mac。启动助手最低系统版本为 macOS 13。需要 Codex 桌面端、本地会话记录和 Xcode Command Line Tools。可用 `xcode-select --install` 安装开发工具。随附的离线分词器适配 arm64 的 CPython 3.9，请用 `/usr/bin/python3 --version` 核对环境。

```sh
git clone https://github.com/HTY679/codex-context-panel.git
cd codex-context-panel
/usr/bin/python3 -I -B install.py
/usr/bin/python3 -I -B autostart.py authorize
```

首次授权请在仓库根目录执行。打开 Codex 后，在「系统设置 → 隐私与安全性 → 辅助功能」中允许「Codex 上下文助手」，然后打开一段本地对话并固定右侧的「摘要」。助手会在原有分组下方显示「上下文」。

安装脚本将技能放入 `~/.codex/skills/context-panel/`。启动助手位于 `~/Applications/Codex 上下文助手.app`，通过当前用户的 LaunchAgent 跟随 Codex 启动。助手使用辅助功能定位摘要，在旁边绘制无边框视图，不修改 Codex 安装包。客户端界面结构变化后可能需要适配。

## 状态和管理

```sh
S="$HOME/.codex/skills/context-panel/scripts"
/usr/bin/python3 -I -B "$S/autostart.py" status
/usr/bin/python3 -I -B "$S/summary.py" status
```

启动助手的 `trusted` 为 `true` 表示已获授权，面板的 `state` 为 `attached` 表示当前可见。关闭自启动可执行 `/usr/bin/python3 -I -B "$S/autostart.py" disable`。更多操作和故障排查见[使用说明](使用说明.md)。

## 数据与估算

当前原生面板在本机读取 Codex 会话日志和只读索引。Git 信息来自本地分支和远程跟踪记录。面板不会上传对话或联网拉取分支。展开内容可能含有任务文字、文件名和分支名，分享屏幕前可收起。

输入总量来自本地用量记录，缓存只计一次。分类按现有计数和本地分词结果估算。无法分开的多文件输出会合并显示，部分图片、压缩摘要和格式开销归入「未细分」。这些估算用于理解上下文占用，不适合作为计费依据。

## 开发与验证

```sh
/usr/bin/python3 -B -Werror -m unittest discover -s tests
sh tests/scroll/run.sh
/usr/bin/python3 -I -B tests/preview/render.py
```

渲染脚本默认只读取 [demo.json](tests/preview/demo.json)，生成文档中的静态示例。加上 `--current-thread` 时会使用当前本地会话，生成的个人预览仅写入已忽略的 `output/`。早期浏览器版本的 `panel.py` 与 `web/` 保留用于回归测试和旧版迁移。

## 依赖与致谢

内置 [tiktoken 0.12.0](https://github.com/openai/tiktoken) 的 macOS arm64 扩展、Python 包和 [o200k_base 词表](https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken)，保留其 [MIT 许可](vendor/tiktoken-0.12.0.dist-info/licenses/LICENSE)。用量与趋势展示参考了 [dsh-context](https://github.com/bowenliang123/dsh-context#readme)。
