using System;
using System.Diagnostics;
using System.IO;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
#if WARD_WEBVIEW
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;
#endif

namespace WorkstationNetKit
{
    public partial class WardWindow
    {
        private Grid _inside, _slot;
        private TideKey _backButton;
        private TextBlock _insideMessage;
        private Process _owner;
#if WARD_WEBVIEW
        private WebView2CompositionControl _browser;
#endif

        private Grid BuildInside()
        {
            _inside = new Grid { Visibility=Visibility.Collapsed, Background=Dye(0x181818),
                Clip=new RectangleGeometry(new Rect(0,0,CardWidth,CardHeight),20,20) };
            _inside.RowDefinitions.Add(new RowDefinition { Height=new GridLength(44) });
            _inside.RowDefinitions.Add(new RowDefinition());
            var bar = new Canvas { Background=Brushes.Transparent, Cursor=Cursors.SizeAll };
            bar.MouseLeftButtonDown += OnDragHandleMouseDown;
            _inside.Children.Add(bar);
            _backButton = Place(bar, NativeKey("‹   返回", 64, 30, BackInside), 4, 7);
            _backButton.Foreground = Paper;
            Place(bar,new Border {Background=new SolidColorBrush(Color.FromArgb(28,242,239,233)), Width=1, Height=15},76,15);
            Place(bar, Text("设置",12.5,Muted),88,13);
            Place(bar, Text("巡线台",12,Low),296,14);
            _slot = new Grid();
            Grid.SetRow(_slot,1);
            _inside.Children.Add(_slot);
            _insideMessage = Text("",12,Muted);
            _insideMessage.HorizontalAlignment=HorizontalAlignment.Center;
            _insideMessage.TextWrapping=TextWrapping.Wrap;
            _insideMessage.MaxWidth=292;
            Panel.SetZIndex(_insideMessage,1);
            _slot.Children.Add(_insideMessage);
            return _inside;
        }

        private void BackInside()
        {
            CloseInside();
            UpdateUI();
            if (_settingsButton != null && InputManager.Current.MostRecentInputDevice is KeyboardDevice)
                _settingsButton.Focus();
        }

        private void CloseInside()
        {
            ReleaseOwner();
            _showSettings=false;
            if (_inside==null) return;
            _inside.Visibility=Visibility.Collapsed;
            _sheet.Visibility=Visibility.Visible;
        }

        private void ReleaseOwner()
        {
            var child=_owner;
            _owner=null;
            if (child!=null) {
                try { child.StandardInput.Close(); } catch (IOException) { }
                child.Dispose();
            }
#if WARD_WEBVIEW
            if (_browser!=null) {
                var old=_browser;
                _browser=null;
                _slot.Children.Remove(old);
                old.Dispose();
            }
#endif
        }

        private void ShowNativeSettings(string reason)
        {
            ReleaseOwner();
            _insideMessage.Visibility=Visibility.Collapsed;
            _settingsPane.Visibility=Visibility.Visible;
            _setupNotice.Text=reason;
            RebuildSetupPanel();
            TriggerDoctorRefresh();
        }

        private void OpenInside(string section)
        {
            if (_repair!=null || _isPetMode || _showSettings) return;
            _showHistory=_showLooks=false;
            _showSettings=true;
            _sheet.Visibility=Visibility.Collapsed;
            _inside.Background = _isLightTheme ? Dye(0xf2f2ed) : Dye(0x181818);
            _backButton.Foreground = InkBrush();
            _inside.Visibility=Visibility.Visible;
            _settingsPane.Visibility=Visibility.Collapsed;
            _insideMessage.Visibility=Visibility.Visible;
            _insideMessage.Text="正在读取本机状态…";
            if (InputManager.Current.MostRecentInputDevice is KeyboardDevice) _backButton.Focus();
#if WARD_WEBVIEW
            LoadInside(section=="fleet" ? "fleet" : section=="setup" ? "setup" : "overview");
#else
            ShowNativeSettings("此构建未包含 WebView2，当前仅显示本机组件。");
#endif
        }

#if WARD_WEBVIEW
        private async void LoadInside(string section)
        {
            Process child=null;
            try {
                string script=System.IO.Path.Combine(_repoDir,"bin","wnk-ui.py");
                string args=string.Format("-B \"{0}\" --embedded --config \"{1}\"",script,_configPath);
                if (Program.Preview) args+=string.Format(" --state-dir \"{0}\"",
                    System.IO.Path.Combine(System.IO.Path.GetDirectoryName(_configPath),"recovery"));
                var psi=new ProcessStartInfo(_pythonExe,args) {
                    UseShellExecute=false, CreateNoWindow=true, RedirectStandardInput=true, RedirectStandardOutput=true
                };
                child=Process.Start(psi);
                _owner=child;
                child.Exited+=delegate {
                    Dispatcher.BeginInvoke(new Action(delegate {
                        if (_owner==child) ShowNativeSettings("本机面板已断开，请返回后重试。");
                    }));
                };
                child.EnableRaisingEvents=true;
                var read=child.StandardOutput.ReadLineAsync();
                if (await Task.WhenAny(read,Task.Delay(10000))!=read) throw new TimeoutException();
                string line=await read;
                if (child!=_owner) return;
                var match=Regex.Match(line??"", @"\AWNK-EMBED/1 "+child.Id+@" ([1-9][0-9]{0,4})\z");
                if (!match.Success || child.HasExited) throw new InvalidDataException();
                int port=int.Parse(match.Groups[1].Value);
                if (port>65535) throw new InvalidDataException();
                string mode = _isLightTheme ? "light" : "dark";
                string page="http://127.0.0.1:"+port+"/?panel=1&role="+_headerActor+"&mode="+mode+"#"+section;

                // WPF uses a transparent, scaled window: an HWND-backed control
                // would obscure the chrome or be invisible. Keep the profile private.
                string parent=System.IO.Path.GetDirectoryName(_prefsPath);
                if (System.IO.Path.GetPathRoot(_repoDir)!=System.IO.Path.GetPathRoot(parent))
                    parent=new DirectoryInfo(_repoDir).Parent.FullName;
                string folder=System.IO.Path.Combine(parent,"WNK-WebView2");
#if WARD_SMOKE
                // The private fixture uses an owner-only ACL; keep the
                // sandboxed renderer in its own ordinary test directory.
                folder=_repoDir+".webview";
#endif
                Directory.CreateDirectory(folder);
                var environment=CoreWebView2Environment.CreateAsync(null,folder,null);
                if (await Task.WhenAny(environment,Task.Delay(10000))!=environment) throw new TimeoutException();
                var env=await environment;
                if (child!=_owner) return;
                var options=env.CreateCoreWebView2ControllerOptions();
                options.IsInPrivateModeEnabled=true;
                var view=new WebView2CompositionControl {
                    DefaultBackgroundColor=_isLightTheme ? System.Drawing.Color.FromArgb(242,242,237) : System.Drawing.Color.FromArgb(24,24,24)
                };
                _browser=view;
                _slot.Children.Add(view);
                var init=view.EnsureCoreWebView2Async(env,options);
                if (await Task.WhenAny(init,Task.Delay(18000))!=init) throw new TimeoutException();
                await init;
                if (_owner!=child || _browser!=view) return;
                var core=view.CoreWebView2;
                var prefs=core.Settings;
                prefs.AreHostObjectsAllowed=false;
                prefs.IsWebMessageEnabled=false;
                prefs.AreDevToolsEnabled=false;
                prefs.AreDefaultContextMenusEnabled=false;
                prefs.IsStatusBarEnabled=false;
                prefs.IsGeneralAutofillEnabled=false;
                prefs.IsPasswordAutosaveEnabled=false;
                prefs.AreBrowserAcceleratorKeysEnabled=false;
                core.NewWindowRequested+=(s,e)=>e.Handled=true;
                core.DownloadStarting+=(s,e)=>e.Cancel=true;
                core.PermissionRequested+=(s,e)=>e.State=CoreWebView2PermissionState.Deny;
                core.FrameNavigationStarting+=(s,e)=>e.Cancel=true;
                core.NavigationStarting+=(s,e)=>e.Cancel=_owner!=child || e.Uri!=page;
                core.NavigationCompleted+=(s,e)=>{
                    if (_owner!=child) return;
                    if (e.IsSuccess) {
                        _insideMessage.Visibility=Visibility.Collapsed;
                    } else if (e.WebErrorStatus!=CoreWebView2WebErrorStatus.OperationCanceled) {
                        ShowNativeSettings("本机面板暂时无法加载，请返回后重试。");
                    }
                };
                core.ProcessFailed+=delegate {
                    if (_owner==child) ShowNativeSettings("本机面板暂时不可用，请返回后重试。");
                };
                core.Navigate(page);
            }
            catch (Exception error) {
                Debug.WriteLine(error);
                if (_showSettings && _owner==child)
                    ShowNativeSettings("未能载入本机面板，请检查 WebView2 运行时和安装位置。");
            }
        }
#endif
    }
}
