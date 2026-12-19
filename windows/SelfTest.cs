using System;
using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace ContextPanel
{
    internal static class SelfTest
    {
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

        internal static int Run(string root)
        {
            string log=Path.Combine(root,"test.log");
            try {
                // No system settings, login entry, global shortcut or user session reads.
                var app=new Application {ShutdownMode=ShutdownMode.OnExplicitShutdown};
                Locator.SelfTest();
                File.WriteAllText(log,"Summary geometry and DPI checks passed\n");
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
                panel.UpdateData(demo,false);
                panel.Show();
                panel.Toggle("context");
                panel.Toggle("files");
                if (!panel.Expanded || panel.ScrollLimit<1) throw new Exception("Missing scroll area");
                panel.ScrollBy(150);
                if (panel.ScrollOffset<1) throw new Exception("Scroll did not advance");
                panel.ScrollBy(-9999);
                panel.Place(30,30,290,710);
                Capture(panel,Path.Combine(root,"preview-files.png"));
                panel.Toggle("tools");
                panel.UpdateData(demo,true);
                Capture(panel,Path.Combine(root,"preview-tools.png"));
                foreach(var group in new[]{"other","goals","recent","decisions","done","todo","git"}) panel.Toggle(group);
                panel.ResetPanel();
                if (panel.Expanded) throw new Exception("Conversation state retained");
                panel.Close();
                app.Shutdown();
                File.AppendAllText(log,"WPF light/dark, expandable groups, scroll and reset passed\n");
                return 0;
            } catch (Exception ex) {
                File.AppendAllText(log,ex.ToString());
                return 1;
            }
        }
    }
}
