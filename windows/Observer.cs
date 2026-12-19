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
        static Client Foreground()
        {
            IntPtr hwnd=GetForegroundWindow();
            if (hwnd==IntPtr.Zero) return null;
            int pid;
            GetWindowThreadProcessId(hwnd,out pid);
            using (var process=Process.GetProcessById(pid)) {
                if (!String.Equals(process.ProcessName,"Codex",StringComparison.OrdinalIgnoreCase)) return null;
            }
            Bounds rect;
            if (!GetWindowRect(hwnd,out rect)) return null;
            return new Client {Handle=hwnd,Title=Caption(hwnd),Position=rect};
        }

        readonly Application app;
        readonly PanelWindow panel = new PanelWindow();
        readonly Forms.NotifyIcon icon = new Forms.NotifyIcon();
        readonly Forms.ContextMenuStrip menu = new Forms.ContextMenuStrip();
        readonly Forms.ToolStripMenuItem status = new Forms.ToolStripMenuItem();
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
            menu.Items.Add("使用说明",null,delegate { Welcome(); });
            var login=new Forms.ToolStripMenuItem("登录 Windows 时启动助手") { Checked=Program.AutoStart };
            login.Click+=delegate {
                try { Program.AutoStart=!login.Checked; login.Checked=Program.AutoStart; }
                catch(Exception e) {MessageBox.Show(e.Message,"未能更改启动项");}
            };
            menu.Items.Add(login);
            menu.Items.Add("退出",null,delegate { app.Shutdown(); });
            icon.Icon=System.Drawing.Icon.ExtractAssociatedIcon(System.Reflection.Assembly.GetExecutingAssembly().Location);
            icon.ContextMenuStrip=menu;
            icon.DoubleClick+=delegate { Welcome(); };
            SetStatus("等待 Codex 桌面端");
            icon.Visible=true;
            panel.ExpansionChanged+=delegate { expanded=panel.Expanded; wake.Set(); };
            timer.Interval=TimeSpan.FromMilliseconds(140);
            timer.Tick+=delegate {
                if (quit.WaitOne(0)) { app.Shutdown(); return; }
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
            MessageBox.Show("面板已在系统托盘运行。\n\n打开 Codex 桌面端的本地对话，固定右侧「摘要」，在下方点击「上下文」。请给面板留出显示空间。\n\n右键托盘图标可查看状态、管理登录启动或退出。面板只读取本机记录。\n\n"+status.Text,"Codex Context Panel");
        }
        void SetStatus(string message)
        {
            if (status.Text==message) return;
            status.Text=message;
            icon.Text="上下文面板 · "+message;
        }
        void Hide()
        {
            if (panel.IsVisible) panel.Hide();
            displayed=null;
            expanded=false;
            panel.ResetPanel();
        }
        void Report(string message)
        {
            if (stopping) return;
            app.Dispatcher.BeginInvoke(new Action(delegate {
                if (displayed!=null) Hide();
                SetStatus(message);
            }));
        }
        void Show(Client client, Anchor anchor, Json data, bool details)
        {
            if (stopping) return;
            app.Dispatcher.BeginInvoke(new Action(delegate {
                if (stopping || !client.Current() || details!=expanded) return;
                if (displayed!=null && (displayed.Handle!=client.Handle || displayed.Title!=client.Title)) Hide();
                panel.Place(anchor.X,anchor.Y,anchor.Width,anchor.Height);
                panel.UpdateData(data,anchor.Dark);
                if (!panel.IsVisible) panel.Show();
                displayed=client;
                expanded=panel.Expanded;
                lastGood=watch.ElapsedMilliseconds;
                SetStatus("已定位右侧摘要");
            }));
        }
        void Observe()
        {
            using (var feed=new Feed(Program.Payload)) {
                bool bound=false;
                long active=0;
                while(!stopping) {
                    try {
                        Client client=Foreground();
                        Anchor anchor=client==null ? null : Locator.Find(client.Handle);
                        if (anchor==null || !client.Current()) {
                            Report(client==null ? "等待前台 Codex 本地对话" : "请固定右侧摘要并留出空间");
                            if (bound) { feed.Check(); bound=false; }
                            if (watch.ElapsedMilliseconds-active>20000) feed.Dispose();
                        } else {
                            bool details=expanded;
                            Json data=feed.Query(details,client.Title);
                            active=watch.ElapsedMilliseconds;
                            bound=true;
                            if (data==null || !data.ContainsKey("serial")) Report("等待匹配的本地对话和用量记录");
                            else Show(client,anchor,data,details);
                        }
                    }
                    catch (Exception) {
                        feed.Dispose(); bound=false;
                        Report("暂时无法读取摘要，正在重试");
                    }
                    wake.WaitOne(950);
                }
            }
        }
        public void Dispose()
        {
            stopping=true;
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
