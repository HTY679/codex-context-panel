---
name: context-panel
description: 在 Mac 版 Codex 原生「摘要」区域启动、检查或停止上下文用量和任务明细的附着视图。用户请求打开上下文面板、显示上下文分组或停止该视图时使用。
---

# 摘要中的上下文

A per-user LaunchAgent normally starts this view when Codex opens. No command is needed during ordinary use. To inspect the observer run `"$HOME/.codex/skills/context-panel/scripts/panelctl" agent status`. Verify both its `trusted` field and the panel state. The observer can be ready while the Summary is hidden.

Use the following command when asked to open the panel manually. It reuses a running panel.

```sh
"$HOME/.codex/skills/context-panel/scripts/panelctl" start
```

Check the same command with `status` after about one second. If the initial state is transient, retry once. Only `state=attached` means the view is visible, and only in the foreground Codex chat. It is a transparent macOS attachment below the built-in Summary groups. It follows the foreground local conversation when its window title and route match. Clicking 上下文 expands details. No browser tab or debug connection is needed.

If `inactive`, it waits for Codex to be in front. At launch, `starting`, `waiting-window` or `waiting-interface` can appear briefly. The locator requests the missing accessibility tree from the Codex process and retries on its own. `interfaceRequests` counts these requests for that process. Do not toggle system permissions or restart Codex to force detection. For `no-summary` or `no-space`, the user can open the pinned 摘要 and leave space below its existing groups. For `waiting-route`, a matching local chat record is required. If `trusted` is false, report the missing macOS Accessibility permission. Only run `stop` if asked to stop the attachment. Use `restart --via-agent` after a code update if the observer is enabled and trusted. Otherwise use `restart`. The chart shows cached and fresh input and free context space, plus a recent request trend when expanded. Do not treat the trend as cumulative usage.

The expanded 上下文组成 section estimates the latest measured request input and counts cached tokens once. Click 其他 to see the breakdown of this remainder. Percentages inside that detail refer to 其他. Image costs, opaque compaction summaries and estimation differences remain under 未细分. Use these local estimates only to explain context occupancy.

Click 读取文件 or 工具调用 for the latest input's per-file or per-tool estimates ranked by token count. Percentages refer to the selected category. Repeated readings and calls are aggregated. Ambiguous multi-file output appears as 合并读取. Numeric head or tail boundaries are estimates. Unresolved nested tool sequences retain their outer name.

The native scroll area shows task goals and completion events in chronological order. 关键决策 groups explicit decisions by their task. Git 分支 appears only for a linked repository and reads locally available branches without fetching or modifying Git state.

For explicit requests to disable or re-enable automatic startup, use the installed `panelctl agent disable` or `panelctl agent enable`. A manual stop lasts for the current Codex process. If the helper lacks approval, ask the user to enable Codex 上下文助手 under macOS Privacy & Security → Accessibility. Do not change the permission yourself.

To inspect the installed version and automatic updates, run `"$HOME/.codex/skills/context-panel/scripts/panelctl" update status`. Right-click the Context header for automatic updates and manual checks. The updater checks GitHub for a signed stable release about once a day and applies verified packages when Codex is in the background. Only change this preference when asked, with `panelctl update enable` or `panelctl update disable`. An explicit `panelctl update check` checks for a new release and queues it if updates are enabled.
