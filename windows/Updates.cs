using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

namespace ContextPanel
{
    // Only the signed manifest can supply a version, byte count and SHA-256.
    // Neither the host nor the relative asset path is supplied by the server.
    internal sealed class Release
    {
        const string Repo = "https://github.com/HTY679/codex-context-panel/releases/";
        internal const string Latest = Repo+"latest/download/updates-v1.txt";
        const int MaxBytes = 64*1024*1024;
        internal const string SemVer = @"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}";
        internal readonly Version Version;
        readonly string digest;
        internal readonly int Size;
        internal string Asset { get { return Repo+"download/v"+Version+"/Codex-Context-Panel-Windows-x64.exe"; } }

        internal Release(byte[] manifest)
        {
            if (manifest.Length>4096 || Array.Exists(manifest,b=>b>127)) throw new InvalidDataException();
            string[] lines=Encoding.ASCII.GetString(manifest).Split('\n');
            if (lines.Length!=6 || lines[0]!="codex-context-panel-v1" || lines[5]!="" ||
                !Regex.IsMatch(lines[1],@"\A"+SemVer+@"\z") ||
                !Regex.IsMatch(lines[4],@"\A[A-Za-z0-9+/]{512}\z")) throw new InvalidDataException();
            for (int i=2; i<=3; i++)
                if (!Regex.IsMatch(lines[i],@"\A[1-9][0-9]{0,7} [0-9a-f]{64}\z") ||
                    Int32.Parse(lines[i].Split(' ')[0],CultureInfo.InvariantCulture)>MaxBytes) throw new InvalidDataException();

            byte[] body=Encoding.ASCII.GetBytes(String.Join("\n",lines,0,4)+"\n");
            using (var rsa=new RSACryptoServiceProvider(new CspParameters(24) {Flags=CspProviderFlags.CreateEphemeralKey})) {
                rsa.ImportParameters(new RSAParameters {
                    Modulus=Convert.FromBase64String(ReleaseKey.Modulus), Exponent=new byte[]{1,0,1}
                });
                if (!rsa.VerifyData(body,"SHA256",Convert.FromBase64String(lines[4]))) throw new InvalidDataException();
            }
            Version=new Version(lines[1]);
            var windows=lines[3].Split(' ');
            Size=Int32.Parse(windows[0],CultureInfo.InvariantCulture);
            digest=windows[1];
        }

        internal bool Matches(Stream data)
        {
            if (data.Length!=Size) return false;
            data.Position=0;
            using (var sha=SHA256.Create())
                return String.Equals(BitConverter.ToString(sha.ComputeHash(data)).Replace("-",""),digest,StringComparison.OrdinalIgnoreCase);
        }

        internal static bool Allowed(Uri url)
        {
            return url.IsAbsoluteUri && url.Scheme==Uri.UriSchemeHttps && url.IsDefaultPort && url.UserInfo=="" &&
                (url.Host=="github.com" || url.Host=="release-assets.githubusercontent.com" ||
                 url.Host=="objects.githubusercontent.com" || url.Host=="github-releases.githubusercontent.com");
        }

        internal static void Download(string address, Stream output, int limit)
        {
            var url=new Uri(address);
            var time=Stopwatch.StartNew();
            ServicePointManager.SecurityProtocol=SecurityProtocolType.Tls12;
            for (int redirects=0; redirects<=4 && Allowed(url); redirects++) {
                if (time.ElapsedMilliseconds>90000) throw new TimeoutException();
                var request=(HttpWebRequest)WebRequest.Create(url);
                request.AllowAutoRedirect=false;
                request.UserAgent="Codex-Context-Panel";
                request.Timeout=15000;
                request.ReadWriteTimeout=15000;
                request.UseDefaultCredentials=false;
                request.CachePolicy=new System.Net.Cache.RequestCachePolicy(System.Net.Cache.RequestCacheLevel.NoCacheNoStore);
                using (var response=(HttpWebResponse)request.GetResponse()) {
                    int code=(int)response.StatusCode;
                    if (code==301 || code==302 || code==303 || code==307 || code==308) {
                        url=new Uri(url,response.Headers["Location"]);
                        continue;
                    }
                    if (code!=200 || response.ContentLength>limit) throw new InvalidDataException();
                    using (var body=response.GetResponseStream()) {
                        byte[] block=new byte[32768];
                        int n;
                        while ((n=body.Read(block,0,block.Length))>0) {
                            if (time.ElapsedMilliseconds>90000) throw new TimeoutException();
                            if (output.Length+n>limit) throw new InvalidDataException();
                            output.Write(block,0,n);
                        }
                        return;
                    }
                }
            }
            throw new InvalidDataException();
        }
    }

    internal enum UpdateState { Idle, Checking, Current, Available, Waiting, Downloading, Installing, Failed }

    internal sealed class Updates
    {
        readonly string root;
        readonly string disabled, checkedAt, attemptedAt;
        volatile bool enabled;
        volatile bool stopped;
        int busy;
        internal volatile UpdateState State;

        internal Updates(string root)
        {
            this.root=root;
            disabled=Path.Combine(root,"updates-disabled");
            checkedAt=Path.Combine(root,"updates-checked");
            attemptedAt=Path.Combine(root,"updates-attempted");
            enabled=!File.Exists(disabled);
        }

        internal bool Enabled {
            get { return enabled; }
            set {
                if (value) File.Delete(disabled);
                else using (File.Open(disabled,FileMode.OpenOrCreate,FileAccess.Write)) {}
                enabled=value;
            }
        }
        internal bool Due(DateTime now)
        {
            if (!enabled) return false;
            // Persist failed attempts across a restart, including a rollback to
            // the previous helper. New builds check on their first launch.
            if (File.Exists(attemptedAt) && File.ReadAllText(attemptedAt)==Program.Build) {
                var retry=now-File.GetLastWriteTimeUtc(attemptedAt);
                return retry.TotalHours>=1 || retry.TotalHours<0;
            }
            var age=now-File.GetLastWriteTimeUtc(checkedAt);
            return age.TotalHours>=24 || age.TotalHours<0;
        }
        internal void Stop() { stopped=true; }
        internal void Check(bool manual)
        {
            if (Interlocked.CompareExchange(ref busy,1,0)!=0) return;
            ThreadPool.QueueUserWorkItem(delegate {
                try {
                    // The previous installer may have exited after its successor started.
                    CleanUp();
                    if (manual || Due(DateTime.UtcNow)) Run();
                } catch (Exception) { State=UpdateState.Failed; }
                finally { Interlocked.Exchange(ref busy,0); }
            });
        }

        void CleanUp()
        {
            foreach (string file in Directory.GetFiles(root,"update-*.exe")) {
                if (!Regex.IsMatch(Path.GetFileName(file),@"\Aupdate-[a-f0-9]{32}\.exe\z")) continue;
                try { File.Delete(file); }
                catch (IOException) {} catch (UnauthorizedAccessException) {}
            }
        }
        bool WaitUntilIdle()
        {
            while (!stopped && enabled) {
                if (!Observer.CodexInFront()) return true;
                State=UpdateState.Waiting;
                Thread.Sleep(3000);
            }
            State=UpdateState.Available;
            return false;
        }

        void Run()
        {
            State=UpdateState.Checking;
            File.WriteAllText(attemptedAt,Program.Build);
            Release release;
            using (var data=new MemoryStream()) {
                Release.Download(Release.Latest,data,4096);
                release=new Release(data.ToArray());
            }
            if (release.Version<=Program.CurrentRelease) {
                File.WriteAllText(checkedAt,"");
                File.Delete(attemptedAt);
                State=UpdateState.Current;
                return;
            }
            if (!WaitUntilIdle()) return;
            string path=Path.Combine(root,"update-"+Guid.NewGuid().ToString("N")+".exe");
            try {
                State=UpdateState.Downloading;
                using (var stream=new FileStream(path,FileMode.CreateNew,FileAccess.Write,FileShare.None))
                    Release.Download(release.Asset,stream,release.Size);
                if (!WaitUntilIdle()) return;
                // Keep the verified file read-locked through process creation.
                Process installer;
                using (var stream=File.OpenRead(path)) {
                    if (!release.Matches(stream) ||
                        AssemblyVersion(path)!=release.Version || !Program.StillCurrent()) throw new InvalidDataException();
                    State=UpdateState.Installing;
                    installer=Process.Start(new ProcessStartInfo(path, "--auto-update "+Program.Build) {
                        WorkingDirectory=root, UseShellExecute=false
                    });
                }
                // A successful hand-off closes this observer. An early exit leaves it running.
                using (installer) {
                    installer.WaitForExit();
                    if (!stopped) State=UpdateState.Failed;
                }
            } finally {
                try { File.Delete(path); } catch (IOException) {} catch (UnauthorizedAccessException) {}
            }
        }

        static Version AssemblyVersion(string path)
        {
            var v=System.Reflection.AssemblyName.GetAssemblyName(path).Version;
            return new Version(v.Major,v.Minor,v.Build);
        }
    }
}
