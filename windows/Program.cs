using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text.RegularExpressions;
using System.Threading;
using System.Windows;
using Microsoft.Win32;

[assembly: AssemblyTitle("Codex Context Panel")]
[assembly: AssemblyDescription("Local context usage in Codex Summary / 在 Codex 摘要中查看本地会话的上下文用量")]
[assembly: AssemblyVersion("1.5.0.0")]
[assembly: AssemblyFileVersion("1.5.0.0")]

namespace ContextPanel
{
    internal static class Program
    {
        const string Name = "CodexContextPanel";
        const string RunKey = @"Software\Microsoft\Windows\CurrentVersion\Run";
        static readonly string Id = @"Local\" + Name + "-" + WindowsIdentity.GetCurrent().User.Value;
        static readonly string Source = Assembly.GetExecutingAssembly().Location;
        internal static readonly string Root = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), Name);
        internal static readonly string Build = "1.5.0-" + Digest(Source);
        internal static readonly Version CurrentRelease = new Version(Build.Split('-')[0]);
        static readonly string CurrentFile = Path.Combine(Root,"current.txt");
        static readonly string Folder = Path.Combine(Root, Build);
        static readonly string Installed = Path.Combine(Folder, Name+".exe");
        internal static readonly string Payload = Path.Combine(Folder,"payload");
        static string Command { get { return "\"" + Installed + "\" --run"; } }

        static string Digest(string path)
        {
            using (var hash = SHA256.Create())
            using (var file = File.OpenRead(path))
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
                if ((File.GetAttributes(destination) & FileAttributes.ReparsePoint)!=0 ||
                    File.ReadAllText(Path.Combine(destination,"installed.txt"))!=Build ||
                    Digest(Path.Combine(destination,Name+".exe"))!=Digest(Source) ||
                    !File.Exists(Path.Combine(destination,@"payload\runtime\python.exe")))
                    throw new IOException(UiText.SystemText("安装目录不完整，请退出面板并移走该版本目录后再试。",
                        "The installation is incomplete. Quit the panel and move this version’s folder before trying again."));
                using (var feed = new Feed(Path.Combine(destination,"payload"))) feed.Check();
                return;
            }
            string tmp = destination+"-"+Guid.NewGuid().ToString("N");
            Directory.CreateDirectory(tmp);
            try {
                Extract(Path.Combine(tmp,"payload"));
                File.Copy(Source, Path.Combine(tmp,Name+".exe"));
                using (var feed = new Feed(Path.Combine(tmp,"payload"))) feed.Check();
                File.WriteAllText(Path.Combine(tmp,"installed.txt"),Build);
                Directory.Move(tmp,destination);
            }
            finally { if (Directory.Exists(tmp)) Directory.Delete(tmp,true); }
        }

        internal static bool StillCurrent()
        {
            return File.ReadAllText(CurrentFile)==Build;
        }

        static void WriteMarker(string path, string value)
        {
            string temporary=path+"-"+Guid.NewGuid().ToString("N");
            try {
                File.WriteAllText(temporary,value);
                if (File.Exists(path)) File.Replace(temporary,path,null);
                else File.Move(temporary,path);
            } finally { File.Delete(temporary); }
        }

        // The old executable remains available until the replacement has entered
        // its message loop. A failed hand-off must also restore the login entry.
        internal static void Activate(string marker, string previous, string next,
                                      Action<bool> setStartup, Action<bool> launch)
        {
            try {
                WriteMarker(marker,next);
                setStartup(true);
                launch(true);
            } catch {
                try { WriteMarker(marker,previous); }
                finally {
                    try { setStartup(false); }
                    finally { launch(false); }
                }
                throw;
            }
        }

        static Process StartPanel(string path, bool welcome)
        {
            return Process.Start(new ProcessStartInfo(path,welcome?"--run --welcome":"--run --quiet") {
                WorkingDirectory=Path.GetDirectoryName(path), UseShellExecute=false
            });
        }

        static void StartAndConfirm(string path)
        {
            using (var ready=new EventWaitHandle(false,EventResetMode.ManualReset,Id+"-ready"))
            using (var child=StartPanel(path,false)) {
                for (int i=0;i<150;i++) {
                    if (child.HasExited) throw new IOException();
                    if (ready.WaitOne(100) && !child.HasExited) return;
                }
                // Only the process just launched here can be stopped.
                if (!child.HasExited) { child.Kill(); child.WaitForExit(3000); }
                throw new TimeoutException();
            }
        }

        internal static bool CanUpgrade(string previous, string current, Version target)
        {
            return previous==current && Regex.IsMatch(previous,@"\A"+Release.SemVer+@"-[A-F0-9]{16}\z") &&
                   new Version(previous.Split('-')[0])<target;
        }

        static void Install(string previous)
        {
            if (Directory.Exists(Root) && (File.GetAttributes(Root) & FileAttributes.ReparsePoint) != 0)
                throw new IOException(UiText.SystemText("安装目录指向其他位置，已停止安装。",
                    "Installation stopped because the installation folder points to another location."));
            Directory.CreateDirectory(Root);
            bool updating=previous!=null;
            string oldExe=null;
            if (updating) {
                if (!CanUpgrade(previous,File.ReadAllText(CurrentFile),CurrentRelease) ||
                    !String.Equals(Path.GetDirectoryName(Source),Root,StringComparison.OrdinalIgnoreCase)) throw new InvalidOperationException();
                oldExe=Path.Combine(Root,previous,Name+".exe");
                if (!previous.EndsWith("-"+Digest(oldExe),StringComparison.Ordinal)) throw new InvalidDataException();
            }
            Stage(Folder);
            // Re-check mutable state after staging, under the same setup mutex as
            // a double-click install. Leave the running panel alone if stale.
            if (updating && (Observer.CodexInFront() || File.ReadAllText(CurrentFile)!=previous ||
                             !new Updates(Root).Enabled)) throw new InvalidOperationException();
            using (var close = new EventWaitHandle(false,EventResetMode.AutoReset,Id+"-close")) {
                EventWaitHandle running;
                if (EventWaitHandle.TryOpenExisting(Id+"-ready",out running)) {
                    using (running) close.Set();
                } else if (updating) throw new InvalidOperationException();
            }
            using (var gate = new Mutex(false,Id+"-app")) {
                bool entered;
                try { entered=gate.WaitOne(6000); } catch (AbandonedMutexException) { entered=true; }
                if (!entered) throw new IOException(UiText.SystemText("旧版仍在运行，请在系统托盘中退出后重试。",
                    "An earlier version is running. Quit it from the system tray and try again."));
                gate.ReleaseMutex();
            }
            if (!updating) {
                if (!File.Exists(CurrentFile) || Registry.GetValue(@"HKEY_CURRENT_USER\"+RunKey,Name,null)!=null)
                    SetAutoStart(true,UiText.Default);
                WriteMarker(CurrentFile,Build);
                using (StartPanel(Installed,true)) {}
                return;
            }
            string previousCommand="\""+oldExe+"\" --run";
            Activate(CurrentFile,previous,Build,delegate(bool forward) {
                using (var key=Registry.CurrentUser.OpenSubKey(RunKey,true)) {
                    if (key!=null && String.Equals(key.GetValue(Name) as string,forward?previousCommand:Command,StringComparison.OrdinalIgnoreCase))
                        key.SetValue(Name,forward?Command:previousCommand,RegistryValueKind.String);
                }
            },delegate(bool forward) {
                if (forward) StartAndConfirm(Installed);
                else using (StartPanel(oldExe,false)) {}
            });
        }

        [STAThread]
        static int Main(string[] args)
        {
            if (args.Length==2 && args[0]=="--self-test") return SelfTest.Run(Path.GetFullPath(args[1]));
            bool updating=args.Length==2 && args[0]=="--auto-update";
            try {
                if (args.Length==0 || updating) {
                    using (var setup = new Mutex(false,Id+"-setup")) {
                        try { if (!setup.WaitOne(0)) return updating?1:0; } catch (AbandonedMutexException) {}
                        try { Install(updating?args[1]:null); } finally { setup.ReleaseMutex(); }
                    }
                    return 0;
                }
                if (args[0]!="--run" || !String.Equals(Source,Installed,StringComparison.OrdinalIgnoreCase)) return 2;
                using (var gate = new Mutex(false,Id+"-app")) {
                    try { if (!gate.WaitOne(0)) return 0; } catch (AbandonedMutexException) {}
                    try {
                        using (var quit = new EventWaitHandle(false,EventResetMode.AutoReset,Id+"-close"))
                        using (var ready = new EventWaitHandle(false,EventResetMode.ManualReset,Id+"-ready")) {
                            var app = new Application { ShutdownMode=ShutdownMode.OnExplicitShutdown };
                            using (var observer = new Observer(app,quit,args.Length==2 && args[1]=="--welcome")) {
                                app.Dispatcher.BeginInvoke(new Action(delegate { ready.Set(); }));
                                app.Run();
                            }
                        }
                    } finally { gate.ReleaseMutex(); }
                }
                return 0;
            } catch (Exception ex) {
                if (updating || (args.Length==2 && args[1]=="--quiet")) return 1;
                MessageBox.Show(UiText.SystemText("面板未能启动。","The panel could not start. ")+ex.Message,
                    "Codex Context Panel",MessageBoxButton.OK,MessageBoxImage.Warning);
                return 1;
            }
        }
    }
}
