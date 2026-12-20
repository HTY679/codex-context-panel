using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Windows;
using Microsoft.Win32;

[assembly: AssemblyTitle("Codex Context Panel")]
[assembly: AssemblyDescription("Local context usage in Codex Summary / 在 Codex 摘要中查看本地会话的上下文用量")]
[assembly: AssemblyVersion("1.4.0.0")]
[assembly: AssemblyFileVersion("1.4.0.0")]

namespace ContextPanel
{
    internal static class Program
    {
        const string Name = "CodexContextPanel";
        const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
        static readonly string Id = @"Local\" + Name + "-" + WindowsIdentity.GetCurrent().User.Value;
        static readonly string Source = Assembly.GetExecutingAssembly().Location;
        static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Name);
        static readonly string Version = "1.4.0-" + Digest();
        static readonly string Folder = Path.Combine(Root, Version);
        static readonly string Installed = Path.Combine(Folder, Name+".exe");
        internal static readonly string Payload = Path.Combine(Folder,"payload");
        static string Command { get { return "\"" + Installed + "\" --run"; } }

        static string Digest()
        {
            using (var hash = SHA256.Create())
            using (var file = File.OpenRead(Source))
                return BitConverter.ToString(hash.ComputeHash(file),0,8).Replace("-","");
        }

        internal static bool AutoStart
        {
            get { return String.Equals(Registry.GetValue(@"HKEY_CURRENT_USER\"+RunKey,Name,null) as string, Command, StringComparison.OrdinalIgnoreCase); }
        }

        internal static void SetAutoStart(bool value, UiText ui)
        {
            using (var key = Registry.CurrentUser.CreateSubKey(RunKey)) {
                string existing = key.GetValue(Name) as string;
                if (existing != null && !existing.StartsWith("\"" + Root + "\\", StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException(ui["检测到其他同名启动项，已保留原设置。",
                        "Another startup entry has the same name. Its settings were left unchanged."]);
                if (value) key.SetValue(Name,Command,RegistryValueKind.String);
                else if (AutoStart) key.DeleteValue(Name,false);
            }
        }

        internal static void Extract(string target)
        {
            if (Directory.Exists(target)) throw new IOException(UiText.SystemText("请使用空的安装位置。", "Choose a new installation folder."));
            using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Payload"))
            using (var zip = new ZipArchive(stream, ZipArchiveMode.Read))
                zip.ExtractToDirectory(target);
        }

        internal static void Stage(string destination)
        {
            if (Directory.Exists(destination)) {
                if (!File.Exists(Path.Combine(destination,"installed.txt")) ||
                    !File.Exists(Path.Combine(destination,Name+".exe")) ||
                    !File.Exists(Path.Combine(destination,@"payload\runtime\python.exe")))
                    throw new IOException(UiText.SystemText("安装目录不完整，请退出面板并移走该版本目录后再试。",
                        "The installation is incomplete. Quit the panel and move this version’s folder before trying again."));
                return;
            }
            string tmp = destination+"-"+Guid.NewGuid().ToString("N");
            Directory.CreateDirectory(tmp);
            try {
                Extract(Path.Combine(tmp,"payload"));
                File.Copy(Source, Path.Combine(tmp,Name+".exe"));
                using (var feed = new Feed(Path.Combine(tmp,"payload"))) feed.Check();
                File.WriteAllText(Path.Combine(tmp,"installed.txt"),Version);
                Directory.Move(tmp,destination);
            }
            finally { if (Directory.Exists(tmp)) Directory.Delete(tmp,true); }
        }

        static void Install()
        {
            if (Directory.Exists(Root) && (File.GetAttributes(Root) & FileAttributes.ReparsePoint) != 0)
                throw new IOException(UiText.SystemText("安装目录指向其他位置，已停止安装。",
                    "Installation stopped because the installation folder points to another location."));
            Directory.CreateDirectory(Root);
            bool fresh = !File.Exists(Path.Combine(Root,"current.txt"));
            bool enabled = fresh || Registry.GetValue(@"HKEY_CURRENT_USER\"+RunKey,Name,null) != null;
            Stage(Folder);
            using (var close = new EventWaitHandle(false,EventResetMode.AutoReset,Id+"-close")) {
                EventWaitHandle running;
                if (EventWaitHandle.TryOpenExisting(Id+"-ready",out running)) {
                    using (running) close.Set();
                }
            }
            using (var gate = new Mutex(false,Id+"-app")) {
                bool entered;
                try { entered=gate.WaitOne(6000); } catch (AbandonedMutexException) { entered=true; }
                if (!entered) throw new IOException(UiText.SystemText("旧版仍在运行，请在系统托盘中退出后重试。",
                    "An earlier version is running. Quit it from the system tray and try again."));
                gate.ReleaseMutex();
            }
            if (enabled) SetAutoStart(true, UiText.Default);
            File.WriteAllText(Path.Combine(Root,"current.txt"),Version);
            Process.Start(new ProcessStartInfo(Installed, "--run --welcome") { WorkingDirectory=Folder, UseShellExecute=false });
        }

        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length==2 && args[0]=="--self-test") return SelfTest.Run(Path.GetFullPath(args[1]));
            try {
                if (args.Length==0) {
                    using (var setup = new Mutex(false,Id+"-setup")) {
                        if (!setup.WaitOne(0)) return 0;
                        try { Install(); } finally { setup.ReleaseMutex(); }
                    }
                    return 0;
                }
                if (args[0]!="--run" || !String.Equals(Source,Installed,StringComparison.OrdinalIgnoreCase)) return 2;
                using (var gate = new Mutex(false,Id+"-app")) {
                    try { if (!gate.WaitOne(0)) return 0; } catch (AbandonedMutexException) {}
                    try {
                        using (var quit = new EventWaitHandle(false,EventResetMode.AutoReset,Id+"-close"))
                        using (var ready = new EventWaitHandle(true,EventResetMode.ManualReset,Id+"-ready")) {
                            var app = new Application { ShutdownMode=ShutdownMode.OnExplicitShutdown };
                            using (var observer = new Observer(app,quit,args.Length==2 && args[1]=="--welcome"))
                                app.Run();
                        }
                    } finally { gate.ReleaseMutex(); }
                }
                return 0;
            } catch (Exception ex) {
                MessageBox.Show(UiText.SystemText("面板未能启动。","The panel could not start. ")+ex.Message,
                    "Codex Context Panel",MessageBoxButton.OK,MessageBoxImage.Warning);
                return 1;
            }
        }
    }
}
