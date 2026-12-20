using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Automation;
using Microsoft.Win32;

namespace ContextPanel
{
    // All coordinates are physical screen pixels, including on a negative-origin monitor.
    internal sealed class Anchor
    {
        public int X, Y, Width, Height;
        public bool Dark;
        public bool? English;
    }

    internal static class Locator
    {
        [StructLayout(LayoutKind.Sequential)]
        private struct ClientBounds { public int Left, Top, Right, Bottom; }

        [StructLayout(LayoutKind.Sequential)]
        private struct Origin { public int X, Y; }

        [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr hwnd, out ClientBounds rect);
        [DllImport("user32.dll")] private static extern bool ClientToScreen(IntPtr hwnd, ref Origin point);
        [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr hwnd);
        [DllImport("user32.dll")] private static extern uint GetDpiForWindow(IntPtr hwnd);

        // Values identify English (true) or Chinese (false) only for native Summary labels.
        private static readonly Dictionary<string, bool> Headings = new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase) {
            { "Summary", true }, { "摘要", false }, { "概览", false }, { "概覽", false }
        };
        private static readonly Dictionary<string, bool> Sections = new Dictionary<string, bool>(StringComparer.OrdinalIgnoreCase) {
            { "Changes", true }, { "Subagents", true }, { "Sub-agents", true }, { "Sub agents", true }, { "Sources", true },
            { "更改", false }, { "变更", false }, { "變更", false }, { "子智能体", false }, { "子智能體", false },
            { "子智慧體", false }, { "子代理", false }, { "来源", false }, { "來源", false }
        };

        // Retain only the classifications and geometry, never conversation text or URLs.
        private sealed class Item
        {
            internal Rect Box;
            internal bool Heading, Section, Marker, Layout, English;

            internal Item(Rect box, string name, string css, bool layout)
            {
                Box = box;
                string label = (name ?? "").Trim();
                Heading = Headings.TryGetValue(label, out English);
                Section = !Heading && Sections.TryGetValue(label, out English);
                Marker = css != null && (" " + css + " ").IndexOf(" group/summary-panel ",
                    StringComparison.Ordinal) >= 0;
                Layout = layout;
            }
        }

        private static bool RightPane(Rect win, Rect box, double scale)
        {
            return !box.IsEmpty && box.Width >= 208 * scale && box.Width <= win.Width * .72 &&
                   box.Height >= 132 * scale && box.Left >= win.Left &&
                   Math.Abs(win.Right - box.Right) <= 20 * scale &&
                   box.Top >= win.Top - 3 * scale && box.Top <= win.Top + 166 * scale;
        }

        private static Anchor Measure(Rect win, Rect zone, List<Item> rows, double scale)
        {
            if (!RightPane(win, zone, scale)) return null;
            double bottom = Math.Min(win.Bottom, zone.Bottom);
            double used = zone.Top;
            double titleY = Double.PositiveInfinity, sectionY = Double.NegativeInfinity;
            bool panelClass = false;
            bool? titleEnglish = null, sectionEnglish = null;
            foreach (Item row in rows)
            {
                Rect b = row.Box;
                if (b.IsEmpty || b.Bottom < zone.Top || b.Top >= bottom ||
                    b.Right < zone.Left || b.Left > zone.Right) continue;
                if (row.Marker && Math.Abs(b.Left - zone.Left) <= 20 * scale &&
                    Math.Abs(b.Right - zone.Right) <= 20 * scale &&
                    Math.Abs(b.Top - zone.Top) <= 70 * scale) panelClass = true;

                // Chromium can expose the title as plain text, a button or a named group.
                if (b.Left >= zone.Left - 4 * scale && b.Left <= zone.Left + 92 * scale &&
                    b.Height <= 72 * scale)
                {
                    if (row.Heading && b.Top <= zone.Top + 72 * scale && b.Top < titleY) {
                        titleY = b.Top;
                        titleEnglish = row.English;
                    }
                    if (row.Section && b.Top > sectionY) {
                        sectionY = b.Top;
                        sectionEnglish = row.English;
                    }
                }

                // Ignore tall viewport wrappers; actual controls, even unnamed ones, reserve space.
                if (row.Layout && b.Height >= .55 * zone.Height &&
                    b.Bottom >= bottom - 25 * scale) continue;
                used = Math.Max(used, b.Bottom);
            }

            // No heuristic based on a single text match or on window width alone.
            if (!panelClass && !(sectionY > titleY + 9 * scale)) return null;
            if (used < zone.Top + 20 * scale) return null;
            double margin = Math.Max(8 * scale, Math.Min(14 * scale, zone.Width * .07 - 6 * scale));
            int x = (int)Math.Ceiling(zone.Left + margin);
            int y = (int)Math.Ceiling(used + 7 * scale);
            int width = (int)Math.Floor(Math.Min(win.Right, zone.Right) - margin) - x;
            int height = (int)Math.Floor(bottom - 10 * scale) - y;
            if (height < 80 * scale || width < 184 * scale) return null;
            return new Anchor { X = x, Y = y, Width = width, Height = height, English = titleEnglish ?? sectionEnglish };
        }

        private static Anchor MatchPane(Rect client, Rect outer, List<Item> rows, double scale)
        {
            // A two-column view can expose a shared container before the actual
            // right-hand landmark. Only use a narrower strip when it has its own
            // geometry and passes the same independent heading/section checks.
            foreach (Item row in rows)
            {
                Rect candidate = row.Box;
                if (!row.Layout || candidate.Left <= outer.Left + 18 * scale ||
                    !RightPane(client, candidate, scale) || !outer.Contains(candidate)) continue;
                Anchor narrow = Measure(client, candidate, rows, scale);
                if (narrow != null) return narrow;
            }
            return Measure(client, outer, rows, scale);
        }

        private sealed class Scan
        {
            private readonly CacheRequest cache = new CacheRequest();
            private readonly TreeWalker tree = TreeWalker.RawViewWalker;
            private readonly Rect client;
            private readonly double scale;
            private readonly Stopwatch elapsed = Stopwatch.StartNew();
            private int remaining = 340;
            private bool incomplete;

            internal Scan(Rect bounds, double dpiScale)
            {
                client = bounds;
                scale = dpiScale;
                cache.TreeFilter = Automation.RawViewCondition;
                cache.TreeScope = TreeScope.Element;
                cache.Add(AutomationElement.BoundingRectangleProperty);
                cache.Add(AutomationElement.ControlTypeProperty);
                cache.Add(AutomationElement.ClassNameProperty);
                cache.Add(AutomationElement.NameProperty);
                cache.Add(AutomationElement.IsOffscreenProperty);
            }

            // Scan only the right edge until reaching a pane. Inside it, visit the whole
            // visible subtree; truncating here could place the overlay over native controls.
            internal Anchor Search(AutomationElement node, int depth, List<Item> rows)
            {
                if (depth > 36 || remaining <= 0 || elapsed.ElapsedMilliseconds > 900)
                {
                    incomplete = true;
                    return null;
                }
                for (AutomationElement el = tree.GetLastChild(node, cache); el != null;
                     el = tree.GetPreviousSibling(el, cache))
                {
                    if (--remaining <= 0 || elapsed.ElapsedMilliseconds > 900)
                    {
                        incomplete = true;
                        return null;
                    }
                    var props = el.Cached;
                    Rect b = props.BoundingRectangle;
                    bool hasBounds = !b.IsEmpty && b.Width > 0 && b.Height > 0;
                    if (hasBounds && (!b.IntersectsWith(client) || props.IsOffscreen)) continue;
                    ControlType role = props.ControlType;
                    bool layout = role == ControlType.Group || role == ControlType.Pane ||
                                  role == ControlType.Custom || role == ControlType.Document ||
                                  role == ControlType.Window;
                    bool leaf = role == ControlType.Text || role == ControlType.Image ||
                                role == ControlType.Edit || role == ControlType.Button ||
                                role == ControlType.Hyperlink || role == ControlType.ScrollBar;
                    if (rows != null)
                    {
                        if (hasBounds) rows.Add(new Item(b, props.Name, props.ClassName, layout));
                        if (!leaf) Search(el, depth + 1, rows);
                    }
                    else if (!leaf)
                    {
                        if (hasBounds && (b.Right < client.Right - 20 * scale ||
                            b.Width < 208 * scale || b.Top > client.Top + 166 * scale)) continue;
                        if (hasBounds && RightPane(client, b, scale))
                        {
                            var children = new List<Item> { new Item(b, props.Name, props.ClassName, true) };
                            Search(el, depth + 1, children);
                            if (incomplete) return null;
                            Anchor found = MatchPane(client, b, children, scale);
                            if (found != null) return found;
                        }
                        else
                        {
                            Anchor found = Search(el, depth + 1, null);
                            if (found != null) return found;
                        }
                    }
                    if (incomplete) return null;
                }
                return null;
            }
        }

        private static Rect Client(IntPtr hwnd)
        {
            ClientBounds bounds;
            Origin origin = new Origin();
            if (IsIconic(hwnd) || !GetClientRect(hwnd, out bounds) || !ClientToScreen(hwnd, ref origin))
                return Rect.Empty;
            return new Rect(origin.X, origin.Y, bounds.Right - bounds.Left, bounds.Bottom - bounds.Top);
        }

        // Call on a background MTA worker. A provider can disappear between any two calls.
        public static Anchor Find(IntPtr hwnd)
        {
            if (hwnd == IntPtr.Zero) return null;
            try
            {
                Rect client = Client(hwnd);
                uint dpi = GetDpiForWindow(hwnd);
                if (dpi == 0 || client.IsEmpty || client.Width < 440 * dpi / 96.0) return null;
                AutomationElement root = AutomationElement.FromHandle(hwnd);
                if (root == null) return null;
                Anchor result = new Scan(client, dpi / 96.0).Search(root, 0, null);
                if (result == null || Client(hwnd) != client || GetDpiForWindow(hwnd) != dpi) return null;
                try
                {
                    object light = Registry.GetValue(
                        @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                        "AppsUseLightTheme", 1);
                    result.Dark = light is int && (int)light == 0;
                }
                catch (System.Security.SecurityException) { }
                catch (UnauthorizedAccessException) { }
                catch (System.IO.IOException) { }
                return result;
            }
            catch (ElementNotAvailableException) { return null; }
            catch (InvalidOperationException) { return null; }
            catch (COMException) { return null; }
            catch (ArgumentException) { return null; }
            catch (UnauthorizedAccessException) { return null; }
            catch (TimeoutException) { return null; }
        }

        public static void SelfTest()
        {
            var win = new Rect(-1920, 0, 1920, 1080);
            var zone = new Rect(-450, 90, 450, 990);
            var rows = new List<Item> {
                new Item(zone, "", "", true),
                new Item(new Rect(-424, 105, 55, 24), "摘要", "", false),
                new Item(new Rect(-424, 174, 55, 24), "来源", "", false),
                new Item(new Rect(-420, 241, 202, 39), "", "", false)
            };
            Anchor a = Measure(win, zone, rows, 1.5);
            if (a == null || a.English != false || a.X != -429 || a.Y != 291 || a.Width != 408 || a.Height != 774)
                throw new InvalidOperationException("DPI and negative-origin placement");
            Anchor nested = MatchPane(win, new Rect(-910, 90, 910, 990), rows, 1.5);
            if (nested == null || nested.X != a.X || nested.Width != a.Width)
                throw new InvalidOperationException("Nested right-side landmark");
            rows.RemoveAt(2);
            if (Measure(win, zone, rows, 1.5) != null)
                throw new InvalidOperationException("A title alone is ambiguous");
            rows.Add(new Item(new Rect(-425, 185, 160, 27), "Changes", "", false));
            if (Measure(win, zone, rows, 1.5).English != false)
                throw new InvalidOperationException("Summary heading takes precedence during language changes");
            rows[1] = new Item(new Rect(-425, 101, 112, 26), "Summary", "", false);
            a = Measure(win, zone, rows, 1.5);
            if (a == null || a.English != true ||
                Measure(win, new Rect(-1400, 90, 450, 990), rows, 1.5) != null)
                throw new InvalidOperationException("Right-edge summary matching");
            rows[0] = new Item(zone, "", "group/summary-panel", true);
            rows.RemoveAt(1);
            if (Measure(win, zone, rows, 1.5).English != true)
                throw new InvalidOperationException("English section fallback");
            rows[2] = new Item(rows[2].Box, "來源", "", false);
            if (Measure(win, zone, rows, 1.5).English != false)
                throw new InvalidOperationException("Chinese section fallback");
            rows[2] = new Item(rows[2].Box, "中文 title", "", false);
            if (Measure(win, zone, rows, 1.5).English.HasValue)
                throw new InvalidOperationException("Unrecognized text must not select a language");
            rows.Add(new Item(new Rect(-425, 950, 180, 52), "Latest item", "", false));
            if (Measure(win, zone, rows, 1.5) != null)
                throw new InvalidOperationException("Insufficient room below native content");
        }
    }
}
