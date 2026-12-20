using System;
using System.IO;
using System.Windows;
using System.Threading;
using System.Windows.Interop;
using System.Windows.Controls;
using System.Windows.Threading;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace ContextPanel
{
    internal static class SelfTest
    {
        static bool HasText(DependencyObject parent, string expected)
        {
            var label=parent as TextBlock;
            if (label!=null) return label.Text==expected;
            for (int i=0; i<VisualTreeHelper.GetChildrenCount(parent); i++)
                if (HasText(VisualTreeHelper.GetChild(parent,i),expected)) return true;
            return false;
        }

        static void Capture(PanelWindow panel,string path)
        {
            panel.UpdateLayout();
            var image=new RenderTargetBitmap((int)Math.Ceiling(panel.ActualWidth),(int)Math.Ceiling(panel.ActualHeight),
                96,96,PixelFormats.Pbgra32);
            image.Render((Visual)panel.Content);
            var png=new PngBitmapEncoder();
            png.Frames.Add(BitmapFrame.Create(image));
            using (var output=File.Create(path)) png.Save(output);
        }

        // Exercise the actual desktop UI Automation API from a separate MTA with a live
        // WPF message pump, without needing a Codex account or a real conversation.
        static Anchor Locate(Window window)
        {
            IntPtr hwnd = new WindowInteropHelper(window).Handle;
            var frame = new DispatcherFrame();
            var dispatcher = Dispatcher.CurrentDispatcher;
            Anchor result = null;
            Exception problem = null;
            ThreadPool.QueueUserWorkItem(delegate {
                try { result = Locator.Find(hwnd); }
                catch (Exception ex) { problem = ex; }
                finally { dispatcher.BeginInvoke(new Action(delegate { frame.Continue=false; })); }
            });
            var timer = new DispatcherTimer { Interval=TimeSpan.FromSeconds(8) };
            timer.Tick += delegate { problem=new TimeoutException("UI Automation timeout"); frame.Continue=false; };
            timer.Start();
            Dispatcher.PushFrame(frame);
            timer.Stop();
            if (problem!=null) throw problem;
            return result;
        }

        static void TestWindow()
        {
            var host=new Window {Left=4,Top=4, Width=820, Height=580, Title="Fixture", ShowInTaskbar=false,
                                 WindowStartupLocation=WindowStartupLocation.Manual, WindowStyle=WindowStyle.None};
            var rows=new StackPanel {Margin=new Thickness(15,4,8,0)};
            var title=new TextBlock {Text="摘要", Height=30};
            rows.Children.Add(title);
            var label=new TextBlock {Text="来源", Margin=new Thickness(0,30,0,0), Height=24};
            rows.Children.Add(label);
            var last=new Button {Content="Fixture",Margin=new Thickness(0,5,0,0),Height=32};
            rows.Children.Add(last);
            var group=new GroupBox {Width=288,HorizontalAlignment=HorizontalAlignment.Right,
                HorizontalContentAlignment=HorizontalAlignment.Stretch, VerticalContentAlignment=VerticalAlignment.Top,
                Content=rows, Margin=new Thickness(0,36,2,0)};
            host.Content=group;
            host.Show();
            host.UpdateLayout();
            try {
                Anchor anchor=Locate(host);
                Point edge=last.PointToScreen(new Point(0,last.ActualHeight));
                if (anchor==null || anchor.English!=false || anchor.Y<edge.Y || anchor.Width<180)
                    throw new Exception("UIA failed to locate the free area below native controls.");
                title.Text="Summary";
                label.Text="Sources";
                host.UpdateLayout();
                anchor=Locate(host);
                if (anchor==null || anchor.English!=true) throw new Exception("UIA missed the switch to English.");
                label.Text="Other";
                host.UpdateLayout();
                if (Locate(host)!=null) throw new Exception("UIA accepted an unrelated panel.");
            } finally { host.Close(); }
        }

        internal static int Run(string root)
        {
            string log=Path.Combine(root,"test.log");
            try {
                // No system settings, login entry, global shortcut or user session reads.
                var app=new Application {ShutdownMode=ShutdownMode.OnExplicitShutdown};
                Locator.SelfTest();
                File.WriteAllText(log,"Summary geometry and DPI checks passed\n");
                TestWindow();
                File.AppendAllText(log,"Live UI Automation on synthetic summary and unrelated window passed\n");
                string installed=Path.Combine(root,"离线 测试");
                Program.Stage(installed);
                Program.Stage(installed);
                string payload=Path.Combine(root,"payload");
                Directory.Move(Path.Combine(installed,"payload"),payload);
                using (var feed=new Feed(payload)) feed.Check();
                File.AppendAllText(log,"First install, repeat install, embedded feed and relocation passed\n");
                var demo=Feed.Parse(File.ReadAllText(Path.Combine(payload,"demo.json")));
                var panel=new PanelWindow();
                panel.Place(30,30,290,360);
                panel.UpdateData(demo,false,UiText.Chinese);
                panel.Show();
                panel.Toggle("context");
                panel.Toggle("files");
                if (!panel.Expanded || panel.ScrollLimit<1) throw new Exception("Missing scroll area");
                panel.Toggle("goals");
                panel.ScrollBy(-9999);
                panel.ScrollBy(150);
                if (panel.ScrollOffset<1) throw new Exception("Scroll did not advance");
                double offset=panel.ScrollOffset;
                // Same snapshot and theme: language alone must redraw, including nested lists.
                foreach (var ui in new[] {UiText.English,UiText.Chinese}) {
                    panel.UpdateData(demo,false,ui);
                    if (!panel.Expanded || Math.Abs(panel.ScrollOffset-Math.Min(offset,panel.ScrollLimit))>1 ||
                        !HasText(panel,ui["上下文","Context"]) || !HasText(panel,ui["任务目标","Task goals"]) ||
                        !HasText(panel,"src/Editor.swift") || !HasText(panel,"查看上下文组成"))
                        throw new Exception("Language switch lost labels, original content, expansion or scroll position");
                }
                panel.Toggle("goals");
                panel.ScrollBy(-9999);
                panel.Place(30,30,290,710);
                Capture(panel,Path.Combine(root,"preview-files.png"));
                panel.UpdateData(demo,false,UiText.English);
                Capture(panel,Path.Combine(root,"preview-files-en.png"));
                panel.Toggle("tools");
                panel.UpdateData(demo,true,UiText.Chinese);
                Capture(panel,Path.Combine(root,"preview-tools.png"));
                panel.UpdateData(demo,true,UiText.English);
                if (!HasText(panel,"Tool") || !HasText(panel,"exec_command")) throw new Exception("Tool details lost");
                Capture(panel,Path.Combine(root,"preview-tools-en.png"));
                foreach(var group in new[]{"other","goals","recent","decisions","done","todo","git"}) panel.Toggle(group);
                panel.ResetPanel();
                if (panel.Expanded) throw new Exception("Conversation state retained");
                panel.Close();
                app.Shutdown();
                File.AppendAllText(log,"WPF Chinese/English switching, light/dark, expandable groups, scroll and reset passed\n");
                return 0;
            } catch (Exception ex) {
                File.AppendAllText(log,ex.ToString());
                return 1;
            }
        }
    }
}
