using System;
using System.IO;
using System.Diagnostics;
using System.Text;
using System.Web.Script.Serialization;
using Json = System.Collections.Generic.Dictionary<string,object>;

namespace ContextPanel
{
    // The child only receives a title on a private pipe. Never expose a web port or use a shell.
    internal sealed class Feed : IDisposable
    {
        readonly string folder;
        Process child;
        internal Feed(string folder) { this.folder=folder; }
        static readonly Encoding Utf8 = new UTF8Encoding(false);

        void Start()
        {
            var info = new ProcessStartInfo(Path.Combine(folder,@"runtime\python.exe"),
                "-I -B -X utf8 summary.py feed") {
                WorkingDirectory=folder, UseShellExecute=false, CreateNoWindow=true,
                RedirectStandardInput=true, RedirectStandardOutput=true, StandardOutputEncoding=Utf8
            };
            // Restrict child DLL search and input to the local desktop user's Codex home.
            info.EnvironmentVariables["PATH"]=Environment.SystemDirectory;
            info.EnvironmentVariables["CODEX_HOME"]=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),".codex");
            child=Process.Start(info);
        }

        string Send(string message)
        {
            if (child==null) Start();
            byte[] data=Utf8.GetBytes(message+"\n");
            Stream input=child.StandardInput.BaseStream;
            input.Write(data,0,data.Length);
            input.Flush();
            var response=child.StandardOutput.ReadLineAsync();
            if (!response.Wait(12000)) throw new TimeoutException(UiText.SystemText("会话读取超时。","Reading the conversation timed out."));
            if (response.Result==null || response.Result.Length>4194304) throw new IOException(UiText.SystemText("内置运行环境未能读取会话。","The bundled reader could not load the conversation."));
            return response.Result;
        }

        internal static Json Parse(string data)
        {
            return new JavaScriptSerializer {MaxJsonLength=4194304}.DeserializeObject(data) as Json;
        }
        internal Json Query(bool expanded, string title, bool english)
        {
            var command=(expanded?"details":"stats")+(english?"-en ":" ");
            return Parse(Send(command+Convert.ToBase64String(Utf8.GetBytes(title))));
        }
        internal void Check()
        {
            if (Send("hide")!="{}") throw new IOException(UiText.SystemText("内置运行环境自检失败。","The bundled runtime failed its self-test."));
        }
        public void Dispose()
        {
            if (child==null) return;
            try {
                child.StandardInput.Close();
                if (!child.WaitForExit(800)) { child.Kill(); child.WaitForExit(2000); }
            } catch (InvalidOperationException) {} catch (IOException) {} catch (System.ComponentModel.Win32Exception) {}
            finally { child.Dispose(); child=null; }
        }
    }
}
