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

        static void Reject(byte[] manifest)
        {
            try { new Release(manifest); }
            catch (InvalidDataException) { return; }
            throw new Exception("Accepted an invalid update manifest");
        }

        static void TestUpdates(string root)
        {
            byte[] fixture=File.ReadAllBytes(Path.Combine(root,"updates-v1.txt"));
            var release=new Release(fixture);
            if (release.Version!=new Version(0,0,1) || release.Version>=Program.CurrentRelease ||
                !release.Asset.EndsWith("/v0.0.1/Codex-Context-Panel-Windows-x64.exe",StringComparison.Ordinal))
                throw new Exception("Unexpected signed fixture");
            fixture[Array.IndexOf(fixture,(byte)'1',Array.IndexOf(fixture,(byte)'\n'))]=(byte)'2';
            Reject(fixture);
            Reject(new byte[4097]);
            byte[] payload=System.Text.Encoding.ASCII.GetBytes("windows fixture\n");
            if (!release.Matches(new MemoryStream(payload))) throw new Exception("Fixture SHA-256 mismatch");
            payload[0]++;
            if (release.Matches(new MemoryStream(payload)) || release.Matches(new MemoryStream(new byte[1])))
                throw new Exception("Accepted modified payload");
            if (!Release.Allowed(new Uri(release.Asset)) || Release.Allowed(new Uri("http://github.com/")) ||
                Release.Allowed(new Uri("https://github.com.example.org/")) || Release.Allowed(new Uri("https://github.com:444/")))
                throw new Exception("Invalid redirect policy");

            var updates=new Updates(root);
            if (!updates.Enabled || !updates.Due(DateTime.UtcNow)) throw new Exception("Missing initial check");
            updates.Enabled=false;
            if (new Updates(root).Enabled || updates.Due(DateTime.UtcNow)) throw new Exception("Opt-out did not persist");
            updates.Enabled=true;
            File.WriteAllText(Path.Combine(root,"updates-checked"),"");
            if (updates.Due(DateTime.UtcNow.AddHours(23)) || !updates.Due(DateTime.UtcNow.AddHours(25)))
                throw new Exception("Unexpected update interval");
            File.WriteAllText(Path.Combine(root,"updates-attempted"),Program.Build);
            var restarted=new Updates(root);
            if (restarted.Due(DateTime.UtcNow.AddMinutes(59)) || !restarted.Due(DateTime.UtcNow.AddMinutes(61)))
                throw new Exception("Retry backoff was lost on rollback");
            string old="0.0.0-ABCDEF1234567890", next="0.0.1-ABCDEF1234567890";
            if (!Program.CanUpgrade(old,old,release.Version) || Program.CanUpgrade(old,next,release.Version) ||
                Program.CanUpgrade(next,next,release.Version) || Program.CanUpgrade(Program.Build,Program.Build,release.Version))
                throw new Exception("Stale installer or version regression");

            string marker=Path.Combine(root,"current.txt");
            File.WriteAllText(marker,old);
            bool newLogin=false, newRunning=false, restored=false;
            try {
                Program.Activate(marker,old,next,b=>newLogin=b,delegate(bool forward) {
                    if (forward) throw new IOException();
                    restored=true;
                });
            } catch (IOException) {}
            if (newLogin || !restored || File.ReadAllText(marker)!=old) throw new Exception("Failed update lost old panel");
            Program.Activate(marker,old,next,b=>newLogin=b,b=>newRunning=b);
            if (!newLogin || !newRunning || File.ReadAllText(marker)!=next) throw new Exception("Failed to activate update");
        }

        internal static int Run(string root)
        {
            string log=Path.Combine(root,"test.log");
            try {
                // No system settings, login entry, global shortcut or user session reads.
                var app=new Application {ShutdownMode=ShutdownMode.OnExplicitShutdown};
                Locator.SelfTest();
                File.WriteAllText(log,"Summary geometry and DPI checks passed\n");
                TestUpdates(root);
                File.AppendAllText(log,"Signed update, tampering, opt-out, scheduling, stale installs and rollback passed\n");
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
