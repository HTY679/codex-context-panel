using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Runtime.InteropServices;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using Json = System.Collections.Generic.Dictionary<string, object>;

namespace ContextPanel
{
    // The window covers only the rendered portion of the free space in Summary.
    // It never becomes the foreground window, including while dragging its scroll thumb.
    internal sealed class PanelWindow : Window
    {
        [DllImport("user32.dll")] static extern int GetWindowLong(IntPtr hwnd, int index);
        [DllImport("user32.dll")] static extern int SetWindowLong(IntPtr hwnd, int index, int value);
        [DllImport("user32.dll")] static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int w, int h, uint flags);
        [DllImport("user32.dll")] static extern uint GetDpiForWindow(IntPtr hwnd);

        const int ExStyle = -20, NoActivate = 0x08000000, ToolWindow = 0x80;
        const uint KeepZAndFocus = 0x0014; // SWP_NOZORDER | SWP_NOACTIVATE
        readonly Grid root = new Grid();
        readonly StackPanel header = new StackPanel();
        readonly StackPanel document = new StackPanel { Margin = new Thickness(4, 0, 12, 6) };
        readonly ScrollViewer viewer = new ScrollViewer {
            CanContentScroll = false, Focusable = false, VerticalScrollBarVisibility = ScrollBarVisibility.Hidden,
            HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled, Background = Brushes.Transparent
        };
        readonly Canvas rail = new Canvas { Width = 10, HorizontalAlignment = HorizontalAlignment.Right,
            Background = Brushes.Transparent, Cursor = Cursors.Hand, Visibility = Visibility.Collapsed };
        readonly Border thumb = new Border { Width = 4, CornerRadius = new CornerRadius(2) };
        readonly Dictionary<string, FrameworkElement> anchors = new Dictionary<string, FrameworkElement>();
        readonly JavaScriptSerializer serializer = new JavaScriptSerializer { MaxJsonLength = 4194304 };
        static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        IntPtr hwnd;
        int px, py, pw, ph, lastWidth, lastHeight;
        double scale = 1, grab;
        bool compact, dark;
        UiText ui = UiText.Default;
        string detail, section, fingerprint;
        Json data = new Json();
        Brush ink, muted, hover, track, blue, mint;
        Brush[] palette;
        public bool Expanded { get; private set; }
        public event Action ExpansionChanged;
        internal double ScrollLimit { get { return viewer.ScrollableHeight; } }
        internal double ScrollOffset { get { return viewer.VerticalOffset; } }

        public PanelWindow()
        {
            Title = ui["Codex 上下文面板", "Codex Context Panel"];
            ShowActivated = false;
            ShowInTaskbar = false;
            WindowStyle = WindowStyle.None;
            ResizeMode = ResizeMode.NoResize;
            Topmost = true;
            Focusable = false;
            Width = Height = 1;
            FontFamily = new FontFamily("Segoe UI, Microsoft YaHei UI");
            TextOptions.SetTextFormattingMode(this, TextFormattingMode.Display);
            UseLayoutRounding = true;
            root.RowDefinitions.Add(new RowDefinition { Height = GridLength.Auto });
            root.RowDefinitions.Add(new RowDefinition());
            root.Children.Add(header);
            viewer.Content = document;
            Grid.SetRow(viewer, 1);
            root.Children.Add(viewer);
            Grid.SetRow(rail, 1);
            rail.Children.Add(thumb);
            Canvas.SetLeft(thumb, 3);
            root.Children.Add(rail);
            Content = root;
            viewer.ScrollChanged += delegate { UpdateThumb(); };
            PreviewMouseWheel += delegate(object sender, MouseWheelEventArgs e) {
                if (Expanded && ScrollLimit > 0) { Wheel(e.Delta); e.Handled = true; }
            };
            rail.MouseLeftButtonDown += delegate(object sender, MouseButtonEventArgs e) {
                double y = e.GetPosition(rail).Y, t = Canvas.GetTop(thumb);
                grab = y >= t && y < t + thumb.Height ? y - t : thumb.Height / 2;
                if (rail.CaptureMouse()) Drag(y);
                e.Handled = true;
            };
            rail.MouseMove += delegate(object sender, MouseEventArgs e) {
                if (rail.IsMouseCaptured) Drag(e.GetPosition(rail).Y);
            };
            rail.MouseLeftButtonUp += delegate { rail.ReleaseMouseCapture(); };
            SetTheme(false);
        }

        protected override void OnSourceInitialized(EventArgs e)
        {
            base.OnSourceInitialized(e);
            hwnd = new WindowInteropHelper(this).Handle;
            SetWindowLong(hwnd, ExStyle, GetWindowLong(hwnd, ExStyle) | NoActivate | ToolWindow);
            HwndSource.FromHwnd(hwnd).AddHook(Messages);
        }

        IntPtr Messages(IntPtr window, int message, IntPtr w, IntPtr l, ref bool handled)
        {
            if (message == 0x21) { handled = true; return new IntPtr(3); } // MA_NOACTIVATE
            if (message == 0x20A && Expanded && ScrollLimit > 0) {
                // Route WM_MOUSEWHEEL once over the entire panel, including the fixed header.
                Wheel(unchecked((short)(w.ToInt64() >> 16)));
                handled = true;
            }
            return IntPtr.Zero;
        }

        void Wheel(int delta)
        {
            int lines = SystemParameters.WheelScrollLines;
            ScrollBy(-delta / 120.0 * (lines < 0 ? viewer.ViewportHeight : lines * 18.0));
        }

        void UpdateThumb()
        {
            double h = viewer.ViewportHeight;
            if (!Expanded || ScrollLimit < 0.5 || h < 1) {
                rail.Visibility = Visibility.Collapsed;
                return;
            }
            rail.Visibility = Visibility.Visible;
            thumb.Height = Math.Min(h, Math.Max(24, h * h / viewer.ExtentHeight));
            Canvas.SetTop(thumb, (h - thumb.Height) * ScrollOffset / ScrollLimit);
        }

        void Drag(double y)
        {
            double travel = viewer.ViewportHeight - thumb.Height;
            if (travel > 0) ScrollBy((y - grab) * ScrollLimit / travel - ScrollOffset);
        }

        internal void ScrollBy(double pixels)
        {
            viewer.ScrollToVerticalOffset(Math.Max(0, Math.Min(ScrollLimit, ScrollOffset + pixels)));
            viewer.UpdateLayout();
            UpdateThumb();
        }

        public void Place(int x, int y, int width, int height)
        {
            if (width <= 0 || height <= 0) { Hide(); return; }
            if (hwnd == IntPtr.Zero) new WindowInteropHelper(this).EnsureHandle();
            bool move = x != px || y != py || pw == 0;
            // Move before measuring so the current monitor supplies the scale.
            if (move) SetWindowPos(hwnd, IntPtr.Zero, x, y, 0, 0, KeepZAndFocus | 1);
            double dpi = GetDpiForWindow(hwnd);
            double nextScale = dpi > 0 ? dpi / 96.0 : 1;
            if (!move && pw == width && ph == height && nextScale == scale) return;
            px = x; py = y; pw = width; ph = height; scale = nextScale;
            if (move) lastWidth = 0;
            RenderPanel(null);
        }

        public void ResetPanel()
        {
            data = new Json();
            fingerprint = detail = section = null;
            Expanded = false;
            anchors.Clear();
            header.Children.Clear();
            document.Children.Clear();
            viewer.ScrollToTop();
            rail.Visibility = Visibility.Collapsed;
        }

        public void UpdateData(Json snapshot, bool dark, UiText language)
        {
            if (snapshot == null || snapshot.Count == 0) { ResetPanel(); return; }
            string key = serializer.Serialize(snapshot);
            if (fingerprint == key && this.dark == dark && ui == language) return;
            if (Value(snapshot, "serial") != Value(data, "serial")) ResetPanel();
            ui = language;
            Title = ui["Codex 上下文面板", "Codex Context Panel"];
            data = snapshot;
            fingerprint = key;
            if (this.dark != dark) SetTheme(dark);
            RenderPanel(null);
        }

        internal void Toggle(string key)
        {
            if (key == "context") {
                Expanded = !Expanded;
                section = detail = null;
                viewer.ScrollToTop();
                RenderPanel(null);
                var callback = ExpansionChanged;
                if (callback != null) callback();
                return;
            }
            if (!Expanded) return;
            if (key == "files" || key == "tools" || key == "other") detail = detail == key ? null : key;
            else section = section == key ? null : key;
            RenderPanel(key);
        }

        void RenderPanel(string clicked)
        {
            if (pw <= 0 || ph <= 0 || data.Count == 0) return;
            double top = Expanded ? ScrollOffset : 0;
            FrameworkElement anchor;
            if (clicked != null && anchors.TryGetValue(clicked, out anchor))
                top = anchor.TranslatePoint(new Point(), viewer).Y;
            anchors.Clear();
            header.Children.Clear();
            document.Children.Clear();
            double width = pw / scale, limit = ph / scale;
            compact = limit < (Expanded ? 154 : 94);
            BuildHeader();
            if (Expanded) BuildBody();
            viewer.Visibility = Expanded ? Visibility.Visible : Visibility.Collapsed;
            header.Measure(new Size(width, double.PositiveInfinity));
            document.Measure(new Size(width, double.PositiveInfinity));
            int height = Math.Max(1, Math.Min(ph, (int)Math.Ceiling(scale *
                (header.DesiredSize.Height + (Expanded ? document.DesiredSize.Height : 0)))));
            Width = width;
            Height = height / scale;
            if (lastWidth != pw || lastHeight != height) {
                SetWindowPos(hwnd, IntPtr.Zero, px, py, pw, height, KeepZAndFocus);
                lastWidth = pw; lastHeight = height;
            }
            root.Measure(new Size(width, Height));
            root.Arrange(new Rect(0, 0, width, Height));
            root.UpdateLayout();
            if (clicked != null && anchors.TryGetValue(clicked, out anchor)) {
                double y = anchor.TranslatePoint(new Point(), document).Y;
                double reveal = clicked == section || clicked == detail ? Math.Min(75, viewer.ViewportHeight / 2) : 0;
                top = Math.Min(y, Math.Max(y - top, y + anchor.ActualHeight + reveal - viewer.ViewportHeight));
            }
            ScrollBy(top - ScrollOffset);
        }

        static Brush ColorBrush(int rgb)
        {
            var brush = new SolidColorBrush(Color.FromRgb((byte)(rgb >> 16), (byte)(rgb >> 8), (byte)rgb));
            brush.Freeze();
            return brush;
        }

        void SetTheme(bool night)
        {
            dark = night;
            root.Background = Background = ColorBrush(dark ? 0x202020 : 0xffffff);
            ink = ColorBrush(dark ? 0xebebec : 0x191b1d);
            muted = ColorBrush(dark ? 0xb7b9be : 0x676b72);
            hover = ColorBrush(dark ? 0x303136 : 0xf3f4f5);
            track = ColorBrush(dark ? 0x44474c : 0xe3e6ea);
            thumb.Background = ColorBrush(dark ? 0x777b80 : 0xb8bcc1);
            blue = ColorBrush(dark ? 0x86adff : 0x4b78dc);
            mint = ColorBrush(dark ? 0x59ccb0 : 0x24a68a);
            palette = (dark ? new[] { 0xb69bff, 0x70baf5, 0xf6bf70, 0x52cab4, 0x8993a3 }
                            : new[] { 0x906bdd, 0x4c92d9, 0xe0a141, 0x239c89, 0xa3acba })
                            .Select(ColorBrush).ToArray();
        }

        static object Get(Json map, string key)
        {
            object v;
            return map != null && map.TryGetValue(key, out v) ? v : null;
        }

        static string Value(Json map, string key) { return Convert.ToString(Get(map, key), Inv) ?? ""; }
        static long Count(Json map, string key)
        {
            long value;
            return long.TryParse(Value(map, key), out value) && value >= 0 ? value : -1;
        }
        static IEnumerable<object> Items(Json map, string key)
        {
            return Get(map, key) as IEnumerable<object> ?? Enumerable.Empty<object>();
        }
        static string Compact(long n)
        {
            if (n < 0) return "—";
            if (n < 1000) return n.ToString(Inv);
            return n >= 1000000 ? (n / 1000000.0).ToString("0.#", Inv) + "M" : (n / 1000.0).ToString("0.#", Inv) + "K";
        }
        static string Exact(long n) { return n < 0 ? "—" : n.ToString("N0", Inv); }
        static string Percent(long n, long total)
        {
            if (total <= 0 || n < 0) return "—";
            if (n == 0) return "0%";
            if (n >= total) return "100%";
            double pct = n * 100.0 / total;
            return pct < 0.1 ? "<0.1%" : (pct > 99.9 ? ">99.9%" : pct.ToString("0.0", Inv) + "%");
        }

        TextBlock Label(string text, double size, Brush color, bool wrap = false)
        {
            return new TextBlock { Text = text, Foreground = color, FontSize = size,
                VerticalAlignment = VerticalAlignment.Center, TextWrapping = wrap ? TextWrapping.Wrap : TextWrapping.NoWrap,
                TextTrimming = wrap ? TextTrimming.None : TextTrimming.CharacterEllipsis };
        }

        static DockPanel Line(FrameworkElement center, params FrameworkElement[] right)
        {
            var row = new DockPanel { LastChildFill = true };
            foreach (var child in right) { DockPanel.SetDock(child, Dock.Right); row.Children.Add(child); }
            row.Children.Add(center);
            return row;
        }

        static DockPanel Prefix(FrameworkElement left, FrameworkElement center)
        {
            var row = new DockPanel();
            DockPanel.SetDock(left, Dock.Left);
            row.Children.Add(left);
            row.Children.Add(center);
            return row;
        }

        TextBlock Metric(string text, double width, Brush color)
        {
            bool small = pw / scale < 214;
            var block = Label(text, small ? 10.5 : 11.5, color);
            if (small) width = width == 64 ? 54 : width == 47 ? 40 : width;
            block.Width = width;
            block.TextAlignment = TextAlignment.Right;
            return block;
        }

        static Border Dot(Brush brush)
        {
            return new Border { Width = 6, Height = 6, Background = brush, CornerRadius = new CornerRadius(2),
                                Margin = new Thickness(1, 0, 7, 0), VerticalAlignment = VerticalAlignment.Center };
        }

        TextBlock Chevron(bool open)
        {
            var glyph = Label(open ? "\uE70D" : "\uE76C", 9, muted);
            glyph.FontFamily = new FontFamily("Segoe MDL2 Assets");
            glyph.Margin = new Thickness(5, 0, 2, 0);
            return glyph;
        }

        Border Link(string key, string title, FrameworkElement content)
        {
            var link = new Border { Background = Brushes.Transparent, CornerRadius = new CornerRadius(5),
                                   Child = content, Cursor = Cursors.Hand };
            AutomationProperties.SetName(link, title);
            link.MouseEnter += delegate { link.Background = hover; };
            link.MouseLeave += delegate { link.Background = Brushes.Transparent; };
            link.MouseLeftButtonDown += delegate(object sender, MouseButtonEventArgs e) {
                e.Handled = true;
                Toggle(key);
            };
            anchors[key] = link;
            return link;
        }

        void BuildHeader()
        {
            long used = Count(data, "used"), cap = Count(data, "capacity"), cache = Count(data, "cached");
            long left = used < 0 || cap <= 0 ? -1 : Math.Max(0, cap - used);
            string model = Value(data, "model").Replace("gpt-", "GPT-").Replace("-codex", " Codex")
                .Replace("-mini", " mini").Replace("-pro", " Pro").Replace("-astra", " Astra");
            if (model.Length == 0) model = ui["等待用量记录", "Waiting for usage"];
            string ratio = Percent(used, cap);
            var body = new StackPanel { Margin = new Thickness(6, 4, 9, 5) };
            string context = ui["上下文", "Context"];
            var title = Prefix(Label(context, 13, muted), Chevron(Expanded));
            string remaining = ui.Format("剩余 {0}", "{0} left", Compact(left));
            string summary = compact ? ratio + "  ·  " + remaining : model;
            var caption = Label(summary, compact && pw / scale < 210 ? 10.5 : 12, compact ? ink : muted);
            caption.TextAlignment = TextAlignment.Right;
            var first = Prefix(title, caption);
            first.MinHeight = 22;
            body.Children.Add(first);
            if (!compact) {
                var amount = Label(Compact(used), 16, ink);
                amount.FontWeight = FontWeights.SemiBold;
                var counts = Line(Prefix(amount, Label("  / " + Compact(cap), 12, muted)), Label(ratio, 13, ink));
                counts.MinHeight = 25;
                body.Children.Add(counts);
                double fraction = cap > 0 && used > 0 ? Math.Min(1, (double)used / cap) : 0;
                double cached = cache < 0 || cache > used || cap <= 0 ? fraction : Math.Min(1, (double)cache / cap);
                body.Children.Add(new Band(track, new[] { blue, mint }, new[] { cached, fraction - cached }, 5));
                long times = Count(data, "compactions");
                body.Children.Add(Line(Label(remaining, 12, muted), Label(ui.Format("压缩 {0} 次",
                    times == 1 ? "{0} compaction" : "{0} compactions", Exact(times)), 12, muted)));
            }
            var button = Link("context", context, body);
            button.ToolTip = ui.Format("最近请求输入 {0} / {1} tokens，剩余 {2}",
                "Last input · {0} / {1} tokens, {2} left", Exact(used), Exact(cap), Exact(left))
                + (cache >= 0 && used >= cache ? ui.Format("\n缓存 {0}，新输入 {1}",
                    "\nCached {0}, new input {1}", Exact(cache), Exact(used - cache)) : "")
                + ui["\n分类按最近输入估算，明细占比以所选分类为分母。",
                     "\nCategories are estimated from the last input. Each detail shows its share of the selected category."];
            header.Children.Add(button);
        }

        static readonly string[] Categories = { "user", "assistant", "files", "tools", "other" };
        static readonly string[] OtherKeys = { "definitions", "skills", "memory", "instructions", "workspace", "agents", "summary", "unknown" };

        void BuildBody()
        {
            double width = pw / scale;
            long used = Count(data, "used"), cached = Count(data, "cached");
            if (cached >= 0 && used >= cached) {
                double font = ui.IsEnglish && width < 210 ? 10.5 : 11.5;
                var legend = Line(Prefix(Dot(blue), Label(ui["缓存 ", "Cached "] + Compact(cached), font, muted)),
                    Prefix(Dot(mint), Label(ui["新输入 ", width < 248 ? "New " : "New input "] + Compact(used - cached), font, muted)));
                legend.Margin = new Thickness(2, 1, 1, 6);
                document.Children.Add(legend);
            }
            var composition = Get(data, "composition") as Json;
            long[] amounts = Categories.Select(k => Count(composition, k)).ToArray();
            if (used > 0 && amounts.All(n => n >= 0) && amounts.Sum(n => (decimal)n) == used) {
                var heading = Line(Label(ui["上下文组成", width < 210 ? "Breakdown" : "Context breakdown"], 12.5, ink),
                                   Label(ui["估算 · tokens", "Est. tokens"], 11, muted));
                heading.Margin = new Thickness(2, 6, 0, 0);
                document.Children.Add(heading);
                document.Children.Add(new Band(track, palette, amounts.Select(n => (double)n / used).ToArray(), 6));
                for (int i = 0; i < Categories.Length; i++) {
                    string name = Categories[i];
                    string title = width < (i < 2 ? 230 : 214) ? ui.ShortCategories[i] : ui.Categories[i];
                    var text = Label(title, width < 200 ? 11 : 12, muted);
                    if (title != ui.Categories[i]) text.ToolTip = ui.Categories[i];
                    var row = Line(Prefix(Dot(palette[i]), i < 2 ? (FrameworkElement)text : Prefix(text, Chevron(detail == name))),
                                   Metric(Percent(amounts[i], used), 47, muted), Metric(Exact(amounts[i]), 64, ink));
                    row.MinHeight = 24;
                    if (i < 2) document.Children.Add(row);
                    else {
                        document.Children.Add(Link(name, ui.Categories[i], row));
                        if (detail == name) BuildDetails(name, amounts[i], palette[i]);
                    }
                }
            }
            var trend = Items(data, "trend").Where(v => v is int || v is long || v is double)
                .Select(v => Convert.ToDouble(v, Inv)).ToArray();
            if (trend.Length >= 2) {
                double change = trend.Last() - trend.First();
                var heading = Line(Label(ui.Format("最近 {0} 次请求", "Last {0} requests", trend.Length), 12, muted),
                    Label(change == 0 ? ui["持平", "Unchanged"] : (change > 0 ? "+" : "−") + Compact((long)Math.Abs(change)), 12, muted));
                heading.Margin = new Thickness(2, 10, 1, 0);
                document.Children.Add(heading);
                document.Children.Add(new Sparkline(blue, trend));
            }
            BuildSections();
            if (document.Children.Count == 0)
                document.Children.Add(Label(ui["等待本地会话记录…", "Waiting for local chat data…"], 12, muted));
        }

        void BuildDetails(string key, long total, Brush color)
        {
            bool other = key == "other";
            bool files = key == "files";
            string title = other ? ui["其他明细", pw / scale < 220 ? "Other" : "Other details"]
                                 : files ? ui["文件明细", "File"] : ui["工具明细", "Tool"];
            string share = ui[other ? "占其他" : files ? "占文件" : "占工具", "Share"];
            var rows = new List<Tuple<string, long>>();
            if (other) {
                var map = Get(data, "otherParts") as Json;
                for (int i = 0; i < OtherKeys.Length; ++i) {
                    long n = Count(map, OtherKeys[i]);
                    if (n > 0) rows.Add(Tuple.Create(ui.Other[i], n));
                }
            } else {
                foreach (var row in Items(data, files ? "fileParts" : "toolParts").OfType<Json>())
                    rows.Add(Tuple.Create(Value(row, "name"), Count(row, "tokens")));
            }
            var list = new StackPanel { Margin = new Thickness(14, 3, 0, 6) };
            document.Children.Add(list);
            // Never combine a previous request's ranking with the current request's totals.
            if (total <= 0 || rows.Any(r => r.Item2 <= 0 || String.IsNullOrWhiteSpace(r.Item1) || r.Item1.Any(Char.IsControl))
                    || rows.Sum(r => (decimal)r.Item2) != total) {
                list.Children.Add(Label(total <= 0 ? ui["本次输入没有相关记录。", "No matching records in this input."]
                    : ui["本次输入暂无可核对的明细。", "No verified details for this input."], 11.5, muted, true));
                return;
            }
            var heading = Line(Label(title, 11, muted), Metric(share, 47, muted), Metric("tokens", 64, muted));
            heading.MinHeight = 21;
            list.Children.Add(heading);
            foreach (var r in rows.OrderByDescending(item => item.Item2)) {
                if (other) {
                    string name = pw / scale < 260 ? ui.ShortOther[Array.IndexOf(ui.Other, r.Item1)] : r.Item1;
                    var label = Label(name, 11.5, muted, true);
                    if (name != r.Item1) label.ToolTip = r.Item1;
                    var row = Line(label,
                        Metric(Percent(r.Item2, total), 47, muted), Metric(Exact(r.Item2), 64, ink));
                    row.MinHeight = 22;
                    list.Children.Add(row);
                } else {
                    var file = Label(r.Item1, 12, ink, true);
                    file.Margin = new Thickness(0, 4, 0, 0);
                    list.Children.Add(file);
                    var bar = new Band(track, new[] { color }, new[] { (double)r.Item2 / total }, 3);
                    list.Children.Add(Line(bar, Metric(Percent(r.Item2, total), 47, muted), Metric(Exact(r.Item2), 64, ink)));
                }
            }
            if (other) {
                var flags = Items(data, "otherFlags").OfType<string>();
                string note = flags.Contains("adjusted") ? ui["估算值已按比例调整。", "Estimates were scaled proportionally."] :
                    (Count(Get(data, "otherParts") as Json, "unknown") > 0 ?
                        ui["未细分可能含图片、压缩摘要与格式开销。",
                           "Unattributed tokens may include images, compaction summaries and formatting."] : "");
                if (note.Length > 0) list.Children.Add(Label(note, 11, muted, true));
            }
        }

        static readonly string[] Sections = { "goals", "recent", "decisions", "done", "todo", "git" };
        static readonly string[] Icons = { "\uE7C1", "\uE8A5", "\uE8CE", "\uE930", "\uEA3A", "\uE8D7" };

        void BuildSections()
        {
            var timeline = Get(data, "timeline") as Json;
            var repo = Get(data, "git") as Json;
            for (int i = 0; i < Sections.Length; i++) {
                string key = Sections[i];
                bool git = key == "git";
                var items = (git ? Items(repo, "branches") : Items(timeline, key)).OfType<Json>().ToList();
                if (!git && items.Count == 0)
                    items.AddRange(Items(data, key == "recent" ? "files" : key).OfType<string>()
                        .Select(v => new Json { { "text", v } }));
                if (git ? repo == null : items.Count == 0) continue;
                bool open = key == section;
                var icon = Label(Icons[i], 13, muted);
                icon.FontFamily = new FontFamily("Segoe MDL2 Assets");
                icon.Margin = new Thickness(2, 0, 9, 0);
                var count = Label(git ? Value(repo, "current") : items.Count.ToString(Inv), 12, muted);
                count.TextAlignment = TextAlignment.Right;
                count.MaxWidth = Math.Max(40, pw / scale - 140);
                var row = Line(Prefix(icon, Label(ui.Sections[i], 13, ink)), Chevron(open), count);
                row.MinHeight = 32;
                document.Children.Add(Link(key, ui.Sections[i], row));
                if (!open) continue;
                if (git) BuildBranches(repo, items);
                else if (key == "goals" || key == "done" || key == "decisions")
                    BuildHistory(items, key == "decisions");
                else foreach (var entry in items) {
                    var item = Label(Value(entry, "text"), 12, muted, true);
                    item.Margin = new Thickness(24, 1, 0, 6);
                    document.Children.Add(item);
                }
            }
        }

        static string Stamp(Json entry)
        {
            DateTimeOffset date;
            return DateTimeOffset.TryParse(Value(entry, "at"), Inv, DateTimeStyles.AssumeUniversal, out date)
                ? date.ToLocalTime().ToString("MM/dd   HH:mm", Inv) : "";
        }

        void BuildHistory(List<Json> items, bool tree)
        {
            string parent = null;
            for (int i = 0; i < items.Count; i++) {
                var entry = items[i];
                string group = Value(entry, "parent");
                if (tree && parent != group) {
                    var heading = Label(group.Length > 0 ? group : ui["当前任务", "Current task"], 12.5, ink, true);
                    heading.Margin = new Thickness(0, 0, 0, 6);
                    document.Children.Add(Prefix(new Node(blue, i > 0, true, false), heading));
                    parent = group;
                }
                var text = new StackPanel { Margin = new Thickness(0, 0, 0, 9) };
                string stamp = Stamp(entry);
                if (!tree) stamp = (i + 1).ToString("00", Inv) + "    " + stamp;
                if (stamp.Length != 0) text.Children.Add(Label(stamp, 11, muted));
                text.Children.Add(Label(Value(entry, "text"), 12, tree ? muted : ink, true));
                bool more = i + 1 < items.Count;
                document.Children.Add(Prefix(new Node(tree ? mint : blue, i > 0 || tree, more, tree), text));
            }
        }

        void BuildBranches(Json repo, List<Json> entries)
        {
            var heading = Label(Value(repo, "host") + "  ·  " + Value(repo, "repo"), 12, ink, true);
            heading.Margin = new Thickness(7, 2, 0, 6);
            document.Children.Add(heading);
            foreach (var branch in entries) {
                bool current = Object.Equals(Get(branch, "current"), true);
                string tag = current ? ui["当前", "Current"] : (Object.Equals(Get(branch, "remote"), true)
                    ? ui["远端", "Remote"] : ui["本地", "Local"]);
                var body = Line(Label(Value(branch, "name"), 12, current ? ink : muted, true),
                                Metric(tag, ui.IsEnglish ? 54 : 38, current ? mint : muted));
                body.MinHeight = 24;
                document.Children.Add(Prefix(Dot(current ? mint : blue), body));
            }
            long rest = Count(repo, "total") - entries.Count;
            if (rest > 0) document.Children.Add(Label(ui.Format("另有 {0} 个分支",
                rest == 1 ? "{0} more branch" : "{0} more branches", rest), 11, muted));
        }

        sealed class Node : FrameworkElement
        {
            readonly Brush shade;
            readonly bool above, below, branch;
            public Node(Brush color, bool start, bool end, bool child)
            {
                shade = color; above = start; below = end; branch = child;
                Width = child ? 38 : 23;
            }
            protected override void OnRender(DrawingContext ctx)
            {
                var pen = new Pen(shade, 1.3);
                double x = branch ? 27 : 9;
                ctx.PushOpacity(0.45);
                if (above || below)
                    ctx.DrawLine(pen, new Point(9, above ? 0 : 8), new Point(9, below ? ActualHeight : 8));
                if (branch) ctx.DrawLine(pen, new Point(9, 8), new Point(x, 8));
                ctx.Pop();
                ctx.DrawEllipse(shade, null, new Point(x, 8), 3.3, 3.3);
            }
        }

        sealed class Band : FrameworkElement
        {
            readonly Brush track;
            readonly Brush[] colors;
            readonly double[] fractions;
            public Band(Brush background, Brush[] shades, double[] parts, double height)
            {
                track = background; colors = shades; fractions = parts;
                Height = height;
                Margin = new Thickness(1, 6, 1, 7);
            }
            protected override void OnRender(DrawingContext ctx)
            {
                double r = ActualHeight / 2, x = 0;
                ctx.PushClip(new RectangleGeometry(new Rect(RenderSize), r, r));
                ctx.DrawRectangle(track, null, new Rect(RenderSize));
                for (int i = 0; i < fractions.Length; i++) {
                    double w = fractions[i] * ActualWidth;
                    if (w > 0) ctx.DrawRectangle(colors[i], null, new Rect(x, 0, w, ActualHeight));
                    x += w;
                }
                ctx.Pop();
            }
        }

        sealed class Sparkline : FrameworkElement
        {
            readonly Brush shade;
            readonly double[] values;
            public Sparkline(Brush color, double[] trend)
            {
                shade = color; values = trend;
                Height = 33;
                Margin = new Thickness(4, 6, 4, 10);
            }
            protected override void OnRender(DrawingContext ctx)
            {
                double low = values.Min(), high = values.Max();
                double span = Math.Max(1000, Math.Max(high - low, high * 0.05));
                double baseline = (high + low - span) / 2;
                var points = values.Select((n, i) => new Point(ActualWidth * i / (values.Length - 1),
                    ActualHeight * (1 - (n - baseline) / span))).ToArray();
                var area = new StreamGeometry();
                using (StreamGeometryContext path = area.Open()) {
                    path.BeginFigure(new Point(0, ActualHeight), true, true);
                    path.PolyLineTo(points, false, false);
                    path.LineTo(new Point(ActualWidth, ActualHeight), false, false);
                }
                ctx.PushOpacity(0.09);
                ctx.DrawGeometry(shade, null, area);
                ctx.Pop();
                var pen = new Pen(shade, 1.6);
                for (int i = 1; i < points.Length; i++) ctx.DrawLine(pen, points[i-1], points[i]);
                ctx.DrawEllipse(shade, null, points.Last(), 2.5, 2.5);
            }
        }
    }
}
