using System.Globalization;

namespace ContextPanel
{
    // Use the Windows display language only until a recognized Summary is visible.
    // Immutable instances let the worker and the UI dispatch the same language per snapshot.
    internal sealed class UiText
    {
        internal static readonly UiText Chinese = new UiText(false);
        internal static readonly UiText English = new UiText(true);
        internal static readonly UiText Default = For(CultureInfo.CurrentUICulture.TwoLetterISOLanguageName != "zh");

        internal readonly bool IsEnglish;
        internal readonly string[] Categories, ShortCategories, Other, ShortOther, Sections;

        UiText(bool english)
        {
            IsEnglish = english;
            Categories = english
                ? new[] { "User messages", "Model replies", "Files read", "Tool calls", "Other" }
                : new[] { "用户消息", "模型回复", "读取文件", "工具调用", "其他" };
            ShortCategories = english ? new[] { "User", "Model", "Files", "Tools", "Other" } : Categories;
            Other = english
                ? new[] { "Tool definitions", "Skill instructions", "Memory summary", "System instructions",
                          "Project & environment", "Subagent messages", "Compaction summary", "Unattributed" }
                : new[] { "工具定义与目录", "技能说明", "记忆摘要", "系统与运行规则", "项目与环境", "子智能体消息", "压缩摘要", "未细分" };
            ShortOther = english
                ? new[] { "Tool defs", "Skills", "Memory", "Rules", "Project", "Agents", "Summary", "Unassigned" }
                : Other;
            Sections = english
                ? new[] { "Task goals", "Files read", "Key decisions", "Completed work", "To do", "Git branches" }
                : new[] { "任务目标", "已读文件", "关键决策", "已完成工作", "待完成工作", "Git 分支" };
        }

        internal static UiText For(bool english) { return english ? English : Chinese; }
        internal static string SystemText(string zh, string en) { return Default[zh, en]; }
        internal string this[string zh, string en] { get { return IsEnglish ? en : zh; } }

        internal string Format(string zh, string en, params object[] values)
        {
            return string.Format(CultureInfo.InvariantCulture, this[zh, en], values);
        }
    }
}
