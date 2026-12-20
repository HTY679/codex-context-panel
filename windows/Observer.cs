using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows;
using System.Windows.Threading;
using Forms = System.Windows.Forms;
using Json = System.Collections.Generic.Dictionary<string, object>;

namespace ContextPanel
{
    internal sealed class Observer : IDisposable
    {
        [DllImport("user32.dll")] static extern IntPtr GetForegroundWindow();
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int pid);
        [DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr hwnd, StringBuilder title, int max);
        [DllImport("user32.dll")] static extern bool GetWindowRect(IntPtr hwnd, out Bounds rect);
        [StructLayout(LayoutKind.Sequential)] struct Bounds { internal int L,T,R,B; }
        sealed class Client
        {
            internal IntPtr Handle;
            internal string Title;
            internal Bounds Position;
            internal bool Current()
            {
                Bounds now;
                return GetForegroundWindow()==Handle && GetWindowRect(Handle,out now) &&
                    Position.Equals(now) && Caption(Handle)==Title;
            }
        }
        static string Caption(IntPtr handle)
        {
            var text=new StringBuilder(2048);
            GetWindowText(handle,text,text.Capacity);
            return text.ToString().Trim();
        }
        static bool IsCodex(IntPtr hwnd)
        {
            if (hwnd==IntPtr.Zero) return false;
            int pid;
            GetWindowThreadProcessId(hwnd,out pid);
            using (var process=Process.GetProcessById(pid))
                return String.Equals(process.ProcessName,"Codex",StringComparison.OrdinalIgnoreCase);
        }
        internal static bool CodexInFront()
        {
            return IsCodex(GetForegroundWindow());
        }
        static Client Foreground()
        {
            IntPtr hwnd=GetForegroundWindow();
            if (!IsCodex(hwnd)) return null;
            Bounds rect;
            if (!GetWindowRect(hwnd,out rect)) return null;
            return new Client {Handle=hwnd,Title=Caption(hwnd),Position=rect};
        }

        readonly Application app;
        readonly PanelWindow panel = new PanelWindow();
        readonly Forms.NotifyIcon icon = new Forms.NotifyIcon();
        readonly Forms.ContextMenuStrip menu = new Forms.ContextMenuStrip();
        readonly Forms.ToolStripMenuItem status = new Forms.ToolStripMenuItem();
        readonly Forms.ToolStripMenuItem help = new Forms.ToolStripMenuItem();
        readonly Forms.ToolStripMenuItem login = new Forms.ToolStripMenuItem();
        readonly Forms.ToolStripMenuItem exit = new Forms.ToolStripMenuItem();
        readonly Forms.ToolStripMenuItem autoUpdate = new Forms.ToolStripMenuItem();
        readonly Forms.ToolStripMenuItem check = new Forms.ToolStripMenuItem();
        readonly Forms.ToolStripMenuItem updateStatus = new Forms.ToolStripMenuItem();
        readonly Updates updates = new Updates(Program.Root);
        UpdateState lastUpdate;
        long nextUpdate = 15000;
        UiText tray;
        readonly DispatcherTimer timer = new DispatcherTimer();
        readonly EventWaitHandle quit;
        readonly AutoResetEvent wake = new AutoResetEvent(false);
        readonly Thread worker;
        volatile bool expanded, stopping;
        Client displayed;
        long lastGood;
        readonly Stopwatch watch=Stopwatch.StartNew();

        internal Observer(Application app,EventWaitHandle quit,bool welcome)
        {
            this.app=app;
            this.quit=quit;
            status.Enabled=false;
            menu.Items.Add(status);
            help.Click+=delegate { Welcome(); };
            menu.Items.Add(help);
            login.Checked=Program.AutoStart;
            login.Click+=delegate {
                try { Program.SetAutoStart(!login.Checked,tray); login.Checked=Program.AutoStart; }
                catch(Exception e) {MessageBox.Show(e.Message,tray["未能更改启动项","Could not change startup settings"]);}
            };
            menu.Items.Add(login);
            menu.Items.Add(new Forms.ToolStripSeparator());
            updateStatus.Enabled=false;
            menu.Items.Add(updateStatus);
            autoUpdate.Checked=updates.Enabled;
            autoUpdate.Click+=delegate {
                try {
                    updates.Enabled=!autoUpdate.Checked;
                    autoUpdate.Checked=updates.Enabled;
                    if (autoUpdate.Checked) updates.Check(updates.State==UpdateState.Available);
                } catch (Exception) {
                    MessageBox.Show(tray["无法保存更新设置。","Could not save update settings."],"Codex Context Panel");
                }
            };
            menu.Items.Add(autoUpdate);
            check.Click+=delegate { updates.Check(true); };
            menu.Items.Add(check);
            menu.Items.Add(new Forms.ToolStripSeparator());
            exit.Click+=delegate { app.Shutdown(); };
            menu.Items.Add(exit);
            icon.Icon=System.Drawing.Icon.ExtractAssociatedIcon(System.Reflection.Assembly.GetExecutingAssembly().Location);
            icon.ContextMenuStrip=menu;
            icon.DoubleClick+=delegate { Welcome(); };
            SetStatus(UiText.Default,UiText.SystemText("等待 Codex 桌面端","Waiting for Codex desktop"));
            icon.Visible=true;
            panel.ExpansionChanged+=delegate { expanded=panel.Expanded; wake.Set(); };
            timer.Interval=TimeSpan.FromMilliseconds(140);
            timer.Tick+=delegate {
                if (quit.WaitOne(0)) { app.Shutdown(); return; }
                if (watch.ElapsedMilliseconds>=nextUpdate) {
                    nextUpdate=watch.ElapsedMilliseconds+3600000;
                    updates.Check(false);
                }
                if (updates.State!=lastUpdate) UpdateStatus();
                if (displayed!=null && (!displayed.Current() || watch.ElapsedMilliseconds-lastGood>3000)) {
                    Hide(); wake.Set();
                }
            };
            timer.Start();
            worker=new Thread(Observe) { IsBackground=true, Name="Codex Summary locator" };
            worker.SetApartmentState(ApartmentState.MTA);
            worker.Start();
            if (welcome) app.Dispatcher.BeginInvoke(new Action(Welcome));
        }
        void Welcome()
        {
            MessageBox.Show(tray[
                "面板已在系统托盘运行。\n\n打开 Codex 桌面端的本地对话，固定右侧「摘要」，在下方点击「上下文」。请给面板留出显示空间。\n\n右键托盘图标可管理登录启动和自动更新。助手每天向 GitHub 检查新版，不会上传会话。",
                "Context Panel is running in the system tray.\n\nOpen a local chat in Codex desktop, pin Summary on the right and click Context below it. Leave space for the panel.\n\nRight-click the tray icon to manage startup and updates. Daily checks contact GitHub without uploading chat data."
            ]+"\n\n"+status.Text,"Codex Context Panel");
        }
        void UpdateStatus()
        {
            lastUpdate=updates.State;
            string label="";
            switch (lastUpdate) {
                case UpdateState.Checking: label=tray["正在检查…","Checking…"]; break;
                case UpdateState.Current: label=tray["已是最新版","Up to date"]; break;
                case UpdateState.Available: label=tray["发现新版","Update available"]; break;
                case UpdateState.Waiting: label=tray["切出 Codex 后更新","Ready when Codex is in the background"]; break;
                case UpdateState.Downloading: label=tray["正在下载…","Downloading…"]; break;
                case UpdateState.Installing: label=tray["正在更新…","Updating…"]; break;
                case UpdateState.Failed: label=tray["更新失败","Update failed"]; break;
            }
            updateStatus.Text="v"+Program.CurrentRelease+(label==""?"":" · "+label);
            check.Enabled=lastUpdate==UpdateState.Available || lastUpdate==UpdateState.Idle || lastUpdate==UpdateState.Failed || lastUpdate==UpdateState.Current;
        }

        void SetStatus(UiText ui, string message)
        {
            if (tray==ui && status.Text==message) return;
            if (tray!=ui) {
                tray=ui;
                help.Text=ui["使用说明","How to use"];
                login.Text=ui["登录 Windows 时启动助手","Start at sign-in"];
                autoUpdate.Text=ui["自动更新","Automatic updates"];
                check.Text=ui["检查更新","Check for updates"];
                UpdateStatus();
                exit.Text=ui["退出","Quit"];
            }
            status.Text=message;
            icon.Text=ui["上下文面板 · ","Context Panel · "]+message;
        }
        void Hide()
        {
            if (panel.IsVisible) panel.Hide();
            displayed=null;
            expanded=false;
            panel.ResetPanel();
        }
        void Report(UiText ui, string message)
        {
            if (stopping) return;
            app.Dispatcher.BeginInvoke(new Action(delegate {
                if (displayed!=null) Hide();
                SetStatus(ui,message);
            }));
        }
        void Show(Client client, Anchor anchor, Json data, bool details, UiText ui)
        {
            if (stopping) return;
            app.Dispatcher.BeginInvoke(new Action(delegate {
                if (stopping || !client.Current() || details!=expanded) return;
                if (displayed!=null && (displayed.Handle!=client.Handle || displayed.Title!=client.Title)) Hide();
                panel.Place(anchor.X,anchor.Y,anchor.Width,anchor.Height);
                panel.UpdateData(data,anchor.Dark,ui);
                if (!panel.IsVisible) panel.Show();
                displayed=client;
                expanded=panel.Expanded;
                lastGood=watch.ElapsedMilliseconds;
                SetStatus(ui,ui["已定位右侧摘要","Summary detected"]);
            }));
        }
        void Observe()
        {
            using (var feed=new Feed(Program.Payload)) {
                bool bound=false;
                UiText ui=UiText.Default;
                long active=0;
                while(!stopping) {
                    try {
                        Client client=Foreground();
                        Anchor anchor=client==null ? null : Locator.Find(client.Handle);
                        if (anchor==null || !client.Current()) {
                            Report(ui,client==null ? ui["等待前台 Codex 本地对话","Bring a local Codex chat to the foreground"]
                                                   : ui["请固定右侧摘要并留出空间","Pin Summary and leave space below"]);
                            if (bound) { feed.Check(); bound=false; }
                            if (watch.ElapsedMilliseconds-active>20000) feed.Dispose();
                        } else {
                            // Missing labels must not switch a previously recognized UI back to Windows.
                            if (anchor.English.HasValue) ui=UiText.For(anchor.English.Value);
                            bool details=expanded;
                            Json data=feed.Query(details,client.Title,ui.IsEnglish);
                            active=watch.ElapsedMilliseconds;
                            bound=true;
                            if (data==null || !data.ContainsKey("serial"))
                                Report(ui,ui["等待匹配的本地对话和用量记录","Waiting for a matching chat and usage data"]);
                            else Show(client,anchor,data,details,ui);
                        }
                    }
                    catch (Exception) {
                        feed.Dispose(); bound=false;
                        Report(ui,ui["暂时无法读取摘要，正在重试","Unable to read Summary. Retrying…"]);
                    }
                    wake.WaitOne(950);
                }
            }
        }
        public void Dispose()
        {
            stopping=true;
            updates.Stop();
            timer.Stop();
            wake.Set();
            icon.Visible=false;
            icon.Dispose();
            menu.Dispose();
            panel.Close();
            if (worker.Join(1350)) wake.Dispose();
        }
    }
}
