// Build as a second entry point with WardWidget.cs; no installation or global singleton.
using System;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Threading;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using WorkstationNetKit;

static class WindowsSmoke
{
    static WardWindow win;
    static readonly BindingFlags Flags = BindingFlags.Instance | BindingFlags.NonPublic;
    static object Field(string name) { return win.GetType().GetField(name, Flags).GetValue(win); }
    static object Call(string name) { return win.GetType().GetMethod(name, Flags).Invoke(win, null); }
    static void Check(bool ok, string label) { if (!ok) throw new Exception(label); }
    static void Click(string field)
    {
        var b = (Button)Field(field);
        Check(b.IsEnabled && b.Visibility == Visibility.Visible, field + " unavailable");
        b.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
    }
    static void Until(Func<bool> condition, string label)
    {
        var clock = Stopwatch.StartNew();
        while (!condition() && clock.ElapsedMilliseconds < 6500) Pump();
        Check(condition(), label);
    }
    static void Capture(string root, string name, double scale)
    {
        var view = (Grid)win.Content;
        var size = new Size(win.Width, win.Height);
        view.Measure(size);
        view.Arrange(new Rect(size));
        view.UpdateLayout();
        var pixels = new RenderTargetBitmap((int)(size.Width * scale), (int)(size.Height * scale),
            96 * scale, 96 * scale, PixelFormats.Pbgra32);
        pixels.Render(view);
        var png = new PngBitmapEncoder();
        png.Frames.Add(BitmapFrame.Create(pixels));
        using (var output = File.Create(Path.Combine(root, name + ".png"))) png.Save(output);
    }
    static void Pump()
    {
        var frame = new DispatcherFrame();
        Dispatcher.CurrentDispatcher.BeginInvoke(DispatcherPriority.Background,
            new Action(delegate { frame.Continue = false; }));
        Dispatcher.PushFrame(frame);
        Thread.Sleep(12);
    }

#if WARD_WEBVIEW
    static void Inside(string root, bool devices)
    {
        var before=Application.Current.Windows.Count;
        var selected=(string)Field("_selected");
        Click(devices?"_addButton":"_settingsButton");
        Check((bool)Field("_showSettings") && !((Canvas)Field("_sheet")).IsVisible, "home not replaced in place");
        var proc=(Process)Field("_owner");
        Check(proc!=null,"no owner");
        int pid=proc.Id;
        var watch=Stopwatch.StartNew();
        while (((TextBlock)Field("_insideMessage")).IsVisible && watch.ElapsedMilliseconds<24000) Pump();
        var view=Field("_browser") as Microsoft.Web.WebView2.Wpf.WebView2CompositionControl;
        Check(view!=null && view.CoreWebView2!=null && !((TextBlock)Field("_insideMessage")).IsVisible,
              "settings did not load: "+((TextBlock)Field("_setupNotice")).Text);
        var core=view.CoreWebView2;
        Check(Application.Current.Windows.Count==before && view.IsVisible && Window.GetWindow(view)==win,
              "settings escaped this window");
        string section=devices?"fleet":"overview";
        var url=new Uri(core.Source);
        Check(url.Host=="127.0.0.1" && url.Fragment=="#"+section && url.Query.Contains("panel=1"),"wrong entry");
        Until(()=>File.Exists(Path.Combine(root,"overview-read")), "settings never requested the summary");
        if (!devices) {
            watch.Restart();
            while (watch.ElapsedMilliseconds<650) Pump();
            Capture(root,"settings",2);
            Capture(root,"overview",1);
            using (var png=File.Create(Path.Combine(root,"inside.png"))) {
                var snap=core.CapturePreviewAsync(Microsoft.Web.WebView2.Core.CoreWebView2CapturePreviewImageFormat.Png,png);
                Until(()=>snap.IsCompleted,"capture did not finish");
                snap.GetAwaiter().GetResult();
            }
        }
        var check=core.ExecuteScriptAsync(@"(()=>{
          const d=document,r=d.documentElement,id=k=>d.getElementById(k);
          if (r.dataset.panel!=='inside'||r.dataset.screen!=='"+section+@"'||!id('looks').hidden) return 'entry';
          if (d.querySelectorAll('.hud-row').length<6||d.body.scrollWidth>innerWidth+1) return 'readings';
          const url=location.href;
          for(const k of ['inspect','setup','fleet','overview']){
            d.querySelector('[data-view='+k+']').click();
            if(id('view-'+k).hidden||r.dataset.screen!==k||location.href!==url) return k;
          }
          return 'ok';
        })()");
        Until(()=>check.IsCompleted,"settings page unresponsive");
        Check(check.Result=="\"ok\"","incorrect in-window navigation "+check.Result);
        Click("_backButton");
        Until(()=>File.Exists(Path.Combine(root,"closed-"+pid)),"return left an orphan server");
        Check(Field("_browser")==null && Field("_owner")==null && ((Canvas)Field("_sheet")).IsVisible &&
              (string)Field("_selected")==selected && Application.Current.Windows.Count==before,
              "return lost selection or changed windows");
    }
#endif

    [STAThread]
    public static int Main(string[] args)
    {
        string root = args[0];
        Check(File.Exists(Path.Combine(root, "fixture-only")), "fixture required");
        // A portable package has no author-specific launcher settings.
        string repoHint = Environment.GetEnvironmentVariable("WNK_REPO_DIR");
        try {
            Environment.SetEnvironmentVariable("WNK_REPO_DIR", null);
            var resolve = typeof(WorkstationNetKit.Program).GetMethod("ResolveRepoDir",
                BindingFlags.Static | BindingFlags.NonPublic);
            var portable = (string)resolve.Invoke(null, new object[] { null });
            if (Path.GetFullPath(portable).TrimEnd(Path.DirectorySeparatorChar) != root) {
                Console.Error.WriteLine("portable build failed to find its own bin directory");
                return 1;
            }
        } finally {
            Environment.SetEnvironmentVariable("WNK_REPO_DIR", repoHint);
        }
        var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        try
        {
            win = new WardWindow(root, args[1], Path.Combine(root, "fixture.json"), Path.Combine(root, "prefs.json"));
            win.ShowActivated = false;
            win.Topmost = false;
            var tray = (System.Windows.Forms.NotifyIcon)Field("_trayIcon");
            tray.Visible = false;
            if (args.Length == 3 && args[2] == "--idle")
            {
                File.WriteAllText(Path.Combine(root, "painted"), "ok");
                win.Left = win.Top = -10000;
                win.Show();
                var settle = Stopwatch.StartNew();
                while (settle.ElapsedMilliseconds < 3000) Pump();
                var idle = new DispatcherFrame();
                var stop = new DispatcherTimer { Interval = TimeSpan.FromMinutes(5) };
                stop.Tick += delegate { idle.Continue = false; };
                var process = Process.GetCurrentProcess();
                double cpu = process.TotalProcessorTime.TotalSeconds;
                var watch = Stopwatch.StartNew();
                stop.Start();
                Dispatcher.PushFrame(idle);
                stop.Stop();
                double seconds = watch.Elapsed.TotalSeconds;
                double used = process.TotalProcessorTime.TotalSeconds - cpu;
                Console.WriteLine("WPF elapsed={0:F2}s cpu={1:F3}s one_core={2:F3}%", seconds, used, 100*used/seconds);
                return 0;
            }
            var clock = Stopwatch.StartNew();
            bool sawLocal = false;
            while ((bool)Field("_isRefreshing") && clock.ElapsedMilliseconds < 8500)
            {
                Pump();
                var report = (FleetSnapshot)Field("_snapshot");
                if (report != null && report.Hosts.Count == 1 && !sawLocal)
                {
                    Check((bool)Field("_isRefreshing"), "partial was final");
                    Check((string)Call("CurrentMood") != "happy", "premature success");
                    Check(((string)Call("CompactStatusText")).Contains("待返回"), "missing wait state");
                    Check(!((Button)Field("_refreshControl")).IsEnabled, "refresh enabled too early");
                    sawLocal = true;
                    File.WriteAllText(Path.Combine(root, "painted"), "ok");
                }
            }
            Check(sawLocal, "local result did not reach dispatcher before final report");
            Check(!(bool)Field("_isRefreshing"), "refresh still busy");
            Check(((FleetSnapshot)Field("_snapshot")).Hosts.Count == 2, "missing final devices");
            Check(tray.Text.Contains("离线"), "missing offline indicator");
            if (WorkstationNetKit.Program.Preview)
            {
                Check(!(bool)Field("_isPetMode") && tray.Text.Contains("独立试用"), "trial not distinct");
                Capture(root, "preview", 1);
                Call("ToggleMode");
            }
            Capture(root, "pet", 1);
            Check(((Button)Field("_refreshControl")).IsEnabled, "refresh not restored");
            Call("OpenCat");
            Check(!(bool)Field("_isPetMode"), "status panel unavailable");
            Check(win.Width == 356 && win.Height == 530, "compact tray proportions");
            Check(!((Button)Field("_fixButton")).IsEnabled, "offline host has no recovery action");
            Click("_lookButton");
            Check(((Panel)Field("_looks")).Children.Count == 5 &&
                ((Panel)Field("_looks")).Visibility == Visibility.Visible, "inline appearance strip");
            Capture(root,"looks",2);
            Click("_lookButton");
            var portrait = (Image)Field("_portrait");
            var frame = portrait.Source as CroppedBitmap;
            Check(!portrait.IsHitTestVisible && frame != null && frame.SourceRect.Y >= 512, "panel must show navigator");
            Check(!((Image)Field("_spark")).IsHitTestVisible, "pin intercepts controls");
            foreach (int actor in new int[]{0,2,3,4,1}) {
                Click("_lookButton");
                var item = (Button)((Panel)Field("_looks")).Children[actor];
                item.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
                Check((int)Field("_headerActor") == actor &&
                      ((CroppedBitmap)portrait.Source).SourceRect.Y / 512 == actor, "wrong header choice");
                Capture(root,"profile-" + actor,2);
            }
            Capture(root, "card", 1);
            Capture(root, "card2x", 2);
            var first=(Button)((Panel)Field("_hostsPanel")).Children[0];
            first.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
#if WARD_WEBVIEW
            win.Left=win.Top=-10000;
            win.Show();
            win.UpdateLayout();
            Inside(root,false);
            Inside(root,true);
            Click("_settingsButton");
            int abandoned=((Process)Field("_owner")).Id;
            Click("_backButton");
            Until(()=>File.Exists(Path.Combine(root,"closed-"+abandoned)),"rapid return leaked a child");
            File.WriteAllText(Path.Combine(root,"bad-handshake"),"");
            Click("_settingsButton");
            Until(()=>((ScrollViewer)Field("_settingsPane")).IsVisible,"invalid handshake not rejected");
            Check(Field("_owner")==null && Field("_browser")==null,"invalid child was trusted");
#else
            Click("_settingsButton");
#endif
            Check(((StackPanel)Field("_setupPanel")).Children.Count > 0, "native fallback missing");
            Capture(root, "setup", 1);
            Click("_backButton");
            Check(((StackPanel)Field("_hostsPanel")).Children.Count == 2, "host rows missing");
            var tabs = (Panel)Field("_hostsPanel");
            ((Button)tabs.Children[1]).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Check(((TextBlock)Field("_dockNote")).Text.Contains("连接"), "missing offline explanation");
            Check(((Button)Field("_coast")).ToolTip.ToString().StartsWith("1 / 2"), "wrong check ratio");
            Click("_historyButton");
            Check((bool)Field("_showHistory"), "history not available");
            Capture(root,"history",2);
            Click("_returnButton");
            if (!WorkstationNetKit.Program.Preview)
            {
                File.WriteAllText(Path.Combine(root, "four"), "");
                File.WriteAllText(Path.Combine(root, "fault"), "");
                Click("_linkButton");
                Until(() => !(bool)Field("_isRefreshing"), "connection did not settle");
                Check(((FleetSnapshot)Field("_snapshot")).Hosts.Count == 4, "connected set missing");
                Check(((Button)Field("_coast")).ToolTip.ToString().StartsWith("3 / 4"), "wrong failure ratio");
                if (Environment.GetEnvironmentVariable("WNK_REQUIRE_3D") == "1")
                    Check(((Button)Field("_coast")).Background is ImageBrush, "3D surface not active");
                Capture(root, "direct", 2);
                Capture(root, "fault-view", 1);
                Click("_fixButton");
                Until(() => ((Button)Field("_confirmButton")).Visibility == Visibility.Visible, "no confirmation");
                Capture(root, "confirm", 2);
                Check(((TextBlock)Field("_dockNote")).Text.Contains("笔记本"), "target not explicit");
                Click("_cancelButton");
                Until(() => File.Exists(Path.Combine(root,"cancelled")), "cancellation did not close input");
                Check(!File.Exists(Path.Combine(root,"repaired")), "cancel wrote a repair");
                Click("_fixButton");
                Until(() => ((Button)Field("_confirmButton")).Visibility == Visibility.Visible, "second confirmation");
                Click("_confirmButton");
                Until(() => File.Exists(Path.Combine(root,"repaired")) && !(bool)Field("_isRefreshing") &&
                      ((FleetSnapshot)Field("_snapshot")).OkCount==4, "confirmed target did not return to healthy");
                Check(((TextBlock)Field("_dockNote")).Text.Contains("笔记本"), "success missing after refresh");
                Check(!File.Exists(Path.Combine(root,"open-fleet")) && !File.Exists(Path.Combine(root,"open-looks")),
                    "main actions unexpectedly opened the browser");
                Check(((Button)Field("_coast")).ToolTip.ToString().StartsWith("4 / 4"), "wrong verified ratio");
                Capture(root,"repaired",2);
                Capture(root,"home",1);
            }
            Call("ToggleMode");
            Check((bool)Field("_isPetMode"), "pet mode unavailable");
            Check(((Canvas)Field("_petCanvas")).Focusable, "mascot not keyboard accessible");
            Check(((CroppedBitmap)((Image)Field("_portrait")).Source).SourceRect.Y < 512, "wrong pet rig");
            Check(((Button)Field("_refreshControl")).RenderTransform is ScaleTransform, "no button spring");
            win.GetType().GetMethod("SetGaze", Flags).Invoke(win, new object[]{new Point(116, 0), 116.0});
            win.GetType().GetMethod("OnAnimTick", Flags).Invoke(win, new object[]{null,EventArgs.Empty});
            var gaze=(TranslateTransform)Field("_iris");
            Check(gaze.X>0 && gaze.Y<0 && ((RotateTransform)Field("_headTilt")).Angle>0, "gaze or tilt");
            Capture(root,"gaze",2);
            var dragged = win.GetType().GetMethod("PastDragThreshold", Flags);
            Check(!(bool)dragged.Invoke(win, new object[]{ new Point(0, 0) }), "a tap became a drag");
            Check((bool)dragged.Invoke(win, new object[]{ new Point(0, 100) }), "vertical drag became a tap");
            Until(()=>!(bool)Field("_isDoctorRefreshing"),"fallback still loading");
            File.WriteAllText(Path.Combine(root, "fail-read"), "simulated unavailable report");
            Call("TriggerRefresh");
            Call("TriggerDoctorRefresh");
            clock.Restart();
            while (((bool)Field("_isRefreshing") || (bool)Field("_isDoctorRefreshing")) && clock.ElapsedMilliseconds < 6500)
                Pump();
            Check(tray.Text.Contains("检查未完成"), "failure stuck in loading");
            Check(Field("_doctor") == null, "previous successful environment check not cleared");
            Call("HideToTray");
            Check(!((DispatcherTimer)Field("_animTimer")).IsEnabled, "hidden animation");
            Check(((DispatcherTimer)Field("_pollTimer")).Interval.TotalSeconds == 120, "hidden cadence");
            Console.WriteLine("PASS WPF: partial, final, coast, settings, selection, repair, mode, hidden idle");
            return 0;
        }
        catch (Exception e) { Console.Error.WriteLine(e.GetBaseException()); return 1; }
        finally { if (win != null) win.Close(); app.Shutdown(); }
    }
}
