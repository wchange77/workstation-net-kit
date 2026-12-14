// WardWidget.cs — Native Windows system-tray & interactive desktop pet widget
// for workstation-net-kit. Written in C# 5 for built-in .NET Framework 4.x csc.exe (Windows 10/11).
//
// Features & safeguards:
//   1. Strict single-instance lock via named Mutex (never spawns duplicate tray icons/pets).
//   2. Two seamless modes in one window: Interactive Floating Chibi Desktop Pet <-> Compact Status Card.
//   3. Real Windows System Tray NotifyIcon with live colored status icon & context menu.
//   4. Adaptive polling: 30s when visible, 120s when hidden to tray (+ pauses pet animations when hidden),
//      immediate refresh on restore if >10s stale.
//   5. Zero-flash async background probe via `python.exe -B bin/wnk-fleet-probe.py` (no CMD window flash).

using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Effects;
using System.Windows.Media.Animation;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;
using Forms = System.Windows.Forms;
using DrawIcon = System.Drawing.Icon;
using WpfBrush = System.Windows.Media.Brush;
using WpfColor = System.Windows.Media.Color;
using WpfPath = System.Windows.Shapes.Path;
using WpfPoint = System.Windows.Point;
using WpfImage = System.Windows.Controls.Image;
using WpfSize = System.Windows.Size;

namespace WorkstationNetKit
{
    public class HostStatus
    {
        public string Id;
        public string Name;
        public string Platform;
        public bool Reachable;
        public int Urgency { get { return !Reachable || !Ok ? 0 : (Status == "warn" ? 1 : 2); } }
        public bool Ok;
        public string Status;
        public bool Brief;
        public bool Local;
        public string Note;
        public string Access;
        public string Action;
        public string Proof;
        public bool Repairable {
            get {
                return !Ok && Reachable && (Access == "local" || Access == "paired") &&
                    (Action == "start" || Action == "restore") &&
                    Regex.IsMatch(Id ?? "", @"\A[A-Za-z0-9][A-Za-z0-9_.-]{0,62}\z") &&
                    Regex.IsMatch(Proof ?? "", @"\A[0-9a-f]{64}\z");
            }
        }
        public int Port;
        public bool Listening;
        public bool ControllerOk;
        public string PinnedNow;
        public bool PinnedOk;
        public int AliveNodes;
        public bool FailClosedGroups;
        public string RouterKind;
        public string RouterState;
        public string TailscaleSource;
        public bool TailscaleExit;
        public bool RemoteBypassOk;
        public bool Ipv6Off;
        public string LocalState;
        public int ElapsedMs;
        public List<string> Issues;
    }

    public class FleetSnapshot
    {
        public int Total;
        public int OkCount;
        public int Pending;
        public int Offline;
        public int Unconfigured;
        public int Warnings;
        public int Errors;
        public int ElapsedMs;
        public List<HostStatus> Hosts;
    }

    public class DoctorItem
    {
        public string Id;
        public string Component;
        public string Name;
        public bool Installed;
        public bool Ready;
        public string Status;
        public string Detail;
        public bool AutoSupported;
        public string CmdDisplay;
        public string Url;
    }

    public class DoctorSnapshot
    {
        public int Total;
        public int ReadyCount;
        public bool AllReady;
        public List<DoctorItem> Items;
    }

    public partial class WardWindow : Window
    {
        private readonly string _repoDir;
        private readonly string _pythonExe;
        private readonly string _configPath;
        private readonly string _prefsPath;

        private Forms.NotifyIcon _trayIcon;
        private Forms.ToolStripMenuItem _menuMode;
        private Forms.ToolStripMenuItem _menuPin;

        private readonly DispatcherTimer _pollTimer;
        private readonly DispatcherTimer _animTimer;
        private readonly DispatcherTimer _petResetTimer;

        private bool _isPetMode = true;
        private bool _isPinned = true;
        private bool _isLightTheme = false;
        private bool _isWindowVisible = true;
        private bool _openedByHover = false;
        private bool _hoverFromIsland = false;
        private DispatcherTimer _hoverOpenTimer;
        private DispatcherTimer _islandHoverTimer;
        private DispatcherTimer _hoverCloseTimer;
        private bool _isRefreshing = false;
        private int _probeGeneration;
        private bool _isDoctorRefreshing = false;
        private Button _refreshControl;
        private string _installingComp = null;
        private bool _showSettings, _showLooks, _connecting;
        private const double CardWidth = 356, CardHeight = 530;
        private enum RepairPhase { Idle, Checking, Ready, Sent }
        private RepairPhase _repairPhase;
        private Process _repair;
        private string _repairOutcome;
        private HostStatus _target;
        private bool _isPetted = false;
        private bool _isBlinking = false;
        private string _petBubble = null;
        private string _actionNotice = null;
        private bool _actionIsError = false;
        private int _happyIdx = 0;
        private double _animPhase = 0.0;
        private int _blinkTicks = 0;
        private DateTime _lastSuccess = DateTime.MinValue;
        private FleetSnapshot _snapshot = null;
        private DoctorSnapshot _doctor = null;
        private string _lastUpdatedText = "巡检结界中…";

        // Drag-vs-click state so clicking the pet or status pill is never swallowed by DragMove()
        private bool _petMouseDown = false;
        private QuadraticBezierSegment _tailTip;
        private readonly TranslateTransform _float = new TranslateTransform();
        private readonly TranslateTransform _iris = new TranslateTransform();
        private readonly RotateTransform _headTilt = new RotateTransform();
        private WpfPoint _gaze;
        private WpfPoint _petDownPos;

        private readonly string[] _happyLines = new string[]
        {
            "这次检查通过啦，伸个懒腰吧。",
            "岬灯亮着，我在这里陪你。",
            "本机检查和出口实测分开记录哦。",
            "巡线结束，记得让眼睛歇一会儿。"
        };

        private Grid _rootGrid;
        private static readonly string[] Actors = { "深海猫", "侧脸巡线员", "晴空巡线员", "灯塔", "星夜猫" };
        private int _headerActor = 1;
        private readonly BitmapSource[] _poses = new BitmapSource[Actors.Length * 16];
        private readonly WpfImage _portrait = new WpfImage { IsHitTestVisible = false };
        private readonly WpfImage _spark = new WpfImage { Width = 17, Height = 20, IsHitTestVisible = false, Opacity = 0 };
        private Canvas _petCanvas;
        private Border _bubbleBorder;
        private TextBlock _bubbleText;
        private Ellipse _pillDot;
        private Ellipse _pillHalo;
        private TextBlock _pillText;
        private TextBlock _pillChevron;
        private Border _pillVisual;
        private StackPanel _islandBars;
        private StackPanel _islandPaws;
        private Button _islandRefBtn;
        private Canvas _headerMascotCanvas;
        private StackPanel _setupPanel;

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool DestroyIcon(IntPtr hIcon);

        public WardWindow(string repoDir, string pythonExe, string configPath, string prefsPath)
        {
            _repoDir = repoDir;
            _pythonExe = pythonExe;
            _configPath = configPath;
            _prefsPath = prefsPath;

            if (Program.Preview) { _isPetMode = false; _isPinned = false; }
            LoadPrefs();

            Title = Program.Preview ? "巡线台 · 独立试用" : "巡线台 · workstation-net-kit";
            WindowStyle = WindowStyle.None;
            AllowsTransparency = true;
            Background = System.Windows.Media.Brushes.Transparent;
            ShowInTaskbar = Program.Preview; // make the separate trial easy to find
            Topmost = _isPinned;
            ResizeMode = ResizeMode.NoResize;
            SizeToContent = SizeToContent.Manual;

            // A fixed local template keeps system button themes from washing out text.
            Resources.Add(typeof(Button), System.Windows.Markup.XamlReader.Parse(@"
<Style xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' TargetType='Button'>
  <Setter Property='Template'>
    <Setter.Value>
      <ControlTemplate TargetType='Button'>
        <Grid>
          <Border Background='{TemplateBinding Background}' CornerRadius='8'
                  BorderBrush='{TemplateBinding BorderBrush}' BorderThickness='{TemplateBinding BorderThickness}'
                  Padding='{TemplateBinding Padding}'>
            <ContentPresenter HorizontalAlignment='Center' VerticalAlignment='Center'/>
          </Border>
          <Border Name='feedback' CornerRadius='8' IsHitTestVisible='False' BorderThickness='2'/>
        </Grid>
        <ControlTemplate.Triggers>
          <Trigger Property='IsMouseOver' Value='True'>
            <Setter TargetName='feedback' Property='Background' Value='#1AFFFFFF'/>
          </Trigger>
          <Trigger Property='IsKeyboardFocused' Value='True'>
            <Setter TargetName='feedback' Property='BorderBrush' Value='#ACF6EA'/>
          </Trigger>
          <Trigger Property='IsPressed' Value='True'>
            <Setter TargetName='feedback' Property='Background' Value='#30000000'/>
          </Trigger>
          <Trigger Property='IsEnabled' Value='False'>
            <Setter Property='Opacity' Value='.65'/>
          </Trigger>
        </ControlTemplate.Triggers>
      </ControlTemplate>
    </Setter.Value>
  </Setter>
</Style>"));
            _rootGrid = new Grid();
            Content = _rootGrid;
            LoadPoses();

            BuildTrayIcon();
            BuildContent();
            ApplyModeLayout(true);

            _pollTimer = new DispatcherTimer();
            _pollTimer.Tick += delegate { TriggerRefresh(); };

            _animTimer = new DispatcherTimer();
            _animTimer.Interval = TimeSpan.FromMilliseconds(90);
            _animTimer.Tick += OnAnimTick;
            _animTimer.IsEnabled = SystemParameters.ClientAreaAnimation;
            SystemParameters.StaticPropertyChanged += OnMotionSetting;
            MouseMove += delegate(object sender, MouseEventArgs e)
            {
                if (!_animTimer.IsEnabled) return;
                Canvas pet = _isPetMode ? _petCanvas : _headerMascotCanvas;
                SetGaze(e.GetPosition(pet), pet.Width);
            };
            MouseLeave += delegate {
                _gaze = new WpfPoint();
                if (_openedByHover && _repair == null && !_showSettings && !_showLooks && _hoverCloseTimer != null) {
                    _hoverCloseTimer.Stop();
                    _hoverCloseTimer.Start();
                }
            };
            MouseEnter += delegate {
                if (_hoverCloseTimer != null) _hoverCloseTimer.Stop();
            };

            _petResetTimer = new DispatcherTimer();
            _petResetTimer.Interval = TimeSpan.FromSeconds(3.2);
            _petResetTimer.Tick += delegate
            {
                _petResetTimer.Stop();
                _isPetted = false;
                _petBubble = null;
                UpdateUI();
            };

            Closing += delegate
            {
                CancelRepair();
                CloseInside();
                _pollTimer.Stop();
                _animTimer.Stop();
                SystemParameters.StaticPropertyChanged -= OnMotionSetting;
                _petResetTimer.Stop();
                if (_trayIcon != null)
                {
                    _trayIcon.Visible = false;
                    _trayIcon.Dispose();
                }
            };

            ReschedulePoll();
            TriggerRefresh();
            TriggerDoctorRefresh();
        }

        private void OnDragHandleMouseDown(object sender, MouseButtonEventArgs e)
        {
            if (e.LeftButton == MouseButtonState.Pressed)
            {
                e.Handled = true;
                try { DragMove(); } catch { }
            }
        }

        private bool PastDragThreshold(WpfPoint cur)
        {
            return Math.Abs(cur.X - _petDownPos.X) >= SystemParameters.MinimumHorizontalDragDistance ||
                   Math.Abs(cur.Y - _petDownPos.Y) >= SystemParameters.MinimumVerticalDragDistance;
        }

        private void AttachPetDragOrClick(Canvas canvas)
        {
            canvas.Focusable = true;
            AutomationProperties.SetName(canvas, _isPetMode ? "打开巡线台，空格和猫打招呼" : "和巡线员打招呼，按回车或空格");
            canvas.KeyDown += delegate(object s, KeyEventArgs e)
            {
                if (e.Key != Key.Enter && e.Key != Key.Space) return;
                e.Handled = true;
                if (!e.IsRepeat) { if (e.Key == Key.Enter) OpenCat(); else PetMascot(); }
            };
            canvas.MouseLeftButtonDown += delegate(object s, MouseButtonEventArgs e)
            {
                _petDownPos = e.GetPosition(this);
                _petMouseDown = canvas.CaptureMouse();
                e.Handled = true;
            };
            canvas.LostMouseCapture += delegate { _petMouseDown = false; };
            canvas.MouseMove += delegate(object s, MouseEventArgs e)
            {
                if (!canvas.IsMouseCaptured || !_petMouseDown || !PastDragThreshold(e.GetPosition(this))) return;
                canvas.ReleaseMouseCapture();
                if (e.LeftButton != MouseButtonState.Pressed) return;
                try { DragMove(); } catch (InvalidOperationException) { }
            };
            canvas.MouseLeftButtonUp += delegate(object s, MouseButtonEventArgs e)
            {
                bool tap = _petMouseDown && canvas.IsMouseCaptured && !PastDragThreshold(e.GetPosition(this));
                canvas.ReleaseMouseCapture();
                e.Handled = true;
                if (tap) OpenCat();
            };
        }

        private void LoadPrefs()
        {
            try
            {
                if (File.Exists(_prefsPath))
                {
                    JavaScriptSerializer ser = new JavaScriptSerializer();
                    Dictionary<string, object> obj = ser.Deserialize<Dictionary<string, object>>(File.ReadAllText(_prefsPath, Encoding.UTF8));
                    if (obj != null)
                    {
                        if (obj.ContainsKey("pet_mode") && obj["pet_mode"] is bool) _isPetMode = (bool)obj["pet_mode"];
                        if (obj.ContainsKey("pinned") && obj["pinned"] is bool) _isPinned = (bool)obj["pinned"];
                        if (obj.ContainsKey("light_theme") && obj["light_theme"] is bool) _isLightTheme = (bool)obj["light_theme"];
                        if (obj.ContainsKey("header_actor") && obj["header_actor"] is int)
                        {
                            int saved = (int)obj["header_actor"];
                            if (saved >= 0 && saved < Actors.Length) _headerActor = saved;
                        }
                    }
                }
            }
            catch { }
        }

        private void SavePrefs()
        {
            try
            {
                string dir = System.IO.Path.GetDirectoryName(_prefsPath);
                if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                JavaScriptSerializer ser = new JavaScriptSerializer();
                Dictionary<string, object> obj = File.Exists(_prefsPath)
                    ? ser.Deserialize<Dictionary<string, object>>(File.ReadAllText(_prefsPath, Encoding.UTF8))
                    : new Dictionary<string, object>();
                if (obj == null) return;
                obj["pet_mode"] = _isPetMode;
                obj["pinned"] = _isPinned;
                obj["light_theme"] = _isLightTheme;
                obj["header_actor"] = _headerActor;
                string pending = _prefsPath + "." + Guid.NewGuid().ToString("N") + ".tmp";
                File.WriteAllText(pending, ser.Serialize(obj), new UTF8Encoding(false));
                if (File.Exists(_prefsPath)) File.Replace(pending, _prefsPath, null);
                else File.Move(pending, _prefsPath);
            }
            catch { }
        }

        private string CurrentMood()
        {
            if (_snapshot == null) return _isRefreshing ? "loading" : "warn";
            if (_snapshot.Errors > 0 && _snapshot.Errors == _snapshot.Offline + _snapshot.Unconfigured) return "warn";
            if (_snapshot.Pending > 0 && _snapshot.Errors == 0) return _isRefreshing ? "loading" : "warn";
            if (_snapshot.Errors > 0 || _snapshot.OkCount < _snapshot.Total) return "alert";
            if (_snapshot.Warnings > 0) return "warn";
            return "happy";
        }

        private WpfColor MoodWpfColor(string mood)
        {
            if (mood == "happy") return WpfColor.FromRgb(42, 174, 91);   // Cindy #2AAE5B
            if (mood == "warn") return WpfColor.FromRgb(234, 107, 23);   // Cindy #EA6B17
            if (mood == "alert") return WpfColor.FromRgb(217, 31, 55);   // Cindy #D91F37
            return WpfColor.FromRgb(65, 124, 221);                       // Cindy #417CDD
        }

        private System.Drawing.Color MoodDrawColor(string mood)
        {
            if (mood == "happy") return System.Drawing.Color.FromArgb(255, 42, 174, 91);
            if (mood == "warn") return System.Drawing.Color.FromArgb(255, 234, 107, 23);
            if (mood == "alert") return System.Drawing.Color.FromArgb(255, 217, 31, 55);
            return System.Drawing.Color.FromArgb(255, 65, 124, 221);
        }

        private DrawIcon BuildStatusIcon(string mood)
        {
            using (Bitmap bmp = new Bitmap(32, 32))
            using (Graphics g = Graphics.FromImage(bmp))
            {
                g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
                g.Clear(System.Drawing.Color.Transparent);
                // Cindy geometric matte-charcoal ward emblem with live status dot
                using (SolidBrush bg = new SolidBrush(System.Drawing.Color.FromArgb(255, 35, 34, 32)))
                    g.FillEllipse(bg, 2, 2, 27, 27);
                using (System.Drawing.Pen ring = new System.Drawing.Pen(System.Drawing.Color.FromArgb(215, 242, 239, 233), 1.8f))
                    g.DrawEllipse(ring, 3, 3, 25, 25);
                using (SolidBrush star = new SolidBrush(System.Drawing.Color.FromArgb(255, 242, 239, 233)))
                {
                    g.FillPolygon(star, new System.Drawing.PointF[] {
                        new System.Drawing.PointF(15.5f, 7.5f), new System.Drawing.PointF(17.8f, 13.2f),
                        new System.Drawing.PointF(23.5f, 15.5f), new System.Drawing.PointF(17.8f, 17.8f),
                        new System.Drawing.PointF(15.5f, 23.5f), new System.Drawing.PointF(13.2f, 17.8f),
                        new System.Drawing.PointF(7.5f, 15.5f), new System.Drawing.PointF(13.2f, 13.2f)
                    });
                }
                using (SolidBrush dot = new SolidBrush(MoodDrawColor(mood)))
                    g.FillEllipse(dot, 20, 2, 10, 10);
                IntPtr hIcon = bmp.GetHicon();
                try
                {
                    return (DrawIcon)DrawIcon.FromHandle(hIcon).Clone();
                }
                finally
                {
                    DestroyIcon(hIcon);
                }
            }
        }

        private void BuildTrayIcon()
        {
            _hoverOpenTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(220) };
            _hoverOpenTimer.Tick += delegate
            {
                _hoverOpenTimer.Stop();
                if (_trayIcon == null || !_trayIcon.Visible || _isWindowVisible) return;
                _openedByHover = true;
                _hoverFromIsland = false;
                if (_isPetMode) { _isPetMode = false; BuildContent(); }
                ApplyModeLayout(true);
                Show();
                _isWindowVisible = true;
                UpdateUI();
                _animTimer.IsEnabled = SystemParameters.ClientAreaAnimation;
                ReschedulePoll();
            };
            _islandHoverTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(160) };
            _islandHoverTimer.Tick += delegate
            {
                _islandHoverTimer.Stop();
                if (_trayIcon == null || !_trayIcon.Visible) return;
                if (_isPetMode && _isWindowVisible && IsMouseOver && Mouse.LeftButton != MouseButtonState.Pressed)
                {
                    _openedByHover = true;
                    _hoverFromIsland = true;
                    _isPetMode = false;
                    BuildContent();
                    ApplyModeLayout(false);
                    if ((DateTime.Now - _lastSuccess).TotalSeconds > 10) TriggerRefresh();
                }
            };
            _hoverCloseTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(360) };
            _hoverCloseTimer.Tick += delegate
            {
                _hoverCloseTimer.Stop();
                if (_openedByHover && !IsMouseOver && _repair == null && !_showSettings && !_showLooks && !_showHistory)
                {
                    if (_hoverFromIsland)
                    {
                        _openedByHover = false;
                        _hoverFromIsland = false;
                        _isPetMode = true;
                        BuildContent();
                        ApplyModeLayout(false);
                    }
                    else
                    {
                        HideToTray();
                    }
                }
            };
            MouseEnter += delegate
            {
                if (_hoverCloseTimer != null) _hoverCloseTimer.Stop();
                if (_trayIcon != null && _trayIcon.Visible && _isPetMode && _islandHoverTimer != null)
                {
                    _islandHoverTimer.Stop();
                    _islandHoverTimer.Start();
                }
            };
            MouseLeave += delegate
            {
                if (_islandHoverTimer != null) _islandHoverTimer.Stop();
                if (_openedByHover && _hoverCloseTimer != null)
                {
                    _hoverCloseTimer.Stop();
                    _hoverCloseTimer.Start();
                }
            };

            _trayIcon = new Forms.NotifyIcon();
            _trayIcon.Icon = BuildStatusIcon("loading");
            _trayIcon.Text = "workstation-net-kit · 巡检中";
            _trayIcon.Visible = true;
            _trayIcon.MouseMove += delegate
            {
                if (_trayIcon != null && _trayIcon.Visible && !_isWindowVisible && !_hoverOpenTimer.IsEnabled)
                    Dispatcher.BeginInvoke(new Action(delegate { if (!_isWindowVisible) _hoverOpenTimer.Start(); }));
            };
            _trayIcon.MouseClick += delegate(object s, Forms.MouseEventArgs e)
            {
                if (e.Button == Forms.MouseButtons.Left)
                {
                    Dispatcher.BeginInvoke(new Action(delegate {
                        _hoverOpenTimer.Stop();
                        _hoverCloseTimer.Stop();
                        if (_openedByHover && _isWindowVisible) { _openedByHover = false; Activate(); }
                        else { _openedByHover = false; ToggleVisible(); }
                    }));
                }
            };

            Forms.ContextMenuStrip menu = new Forms.ContextMenuStrip();
            _menuMode = new Forms.ToolStripMenuItem("切换 萌宠 / 状态卡片");
            _menuMode.Click += delegate { Dispatcher.BeginInvoke(new Action(ToggleMode)); };
            menu.Items.Add(_menuMode);

            Forms.ToolStripMenuItem itemTheme = new Forms.ToolStripMenuItem("切换 暖纸 / 暖炭 主题");
            itemTheme.Click += delegate { Dispatcher.BeginInvoke(new Action(ToggleTheme)); };
            menu.Items.Add(itemTheme);

            Forms.ToolStripMenuItem itemRefresh = new Forms.ToolStripMenuItem("立即刷新状态");
            itemRefresh.Click += delegate { Dispatcher.BeginInvoke(new Action(delegate { TriggerRefresh(); TriggerDoctorRefresh(); })); };
            menu.Items.Add(itemRefresh);

            Forms.ToolStripMenuItem itemSetup = new Forms.ToolStripMenuItem("环境与一键安装");
            itemSetup.Click += delegate
            {
                Dispatcher.BeginInvoke(new Action(delegate
                {
                    if (_repair != null) return;
                    if (_isPetMode) ToggleMode();
                    if (!_isWindowVisible || Visibility != Visibility.Visible) ToggleVisible();
                    OpenInside("setup");
                }));
            };
            menu.Items.Add(itemSetup);

            _menuPin = new Forms.ToolStripMenuItem("窗口置顶");
            _menuPin.Checked = _isPinned;
            _menuPin.Click += delegate { Dispatcher.BeginInvoke(new Action(TogglePin)); };
            menu.Items.Add(_menuPin);

            Forms.ToolStripMenuItem itemHide = new Forms.ToolStripMenuItem("显示 / 收起到托盘");
            itemHide.Click += delegate { Dispatcher.BeginInvoke(new Action(ToggleVisible)); };
            menu.Items.Add(itemHide);

            menu.Items.Add(new Forms.ToolStripSeparator());

            Forms.ToolStripMenuItem itemQuit = new Forms.ToolStripMenuItem(Program.Preview ? "退出独立试用" : "退出 WardWidget");
            itemQuit.Click += delegate { Dispatcher.BeginInvoke(new Action(Close)); };
            menu.Items.Add(itemQuit);

            _trayIcon.ContextMenuStrip = menu;
        }

        private void BuildContent()
        {
            _rootGrid.Children.Clear();
            if (_isPetMode)
            {
                // Cindy Dynamic Island (264 x 106) with petite mascot perched on top-right shoulder + resting paws
                Canvas islandRoot = new Canvas { Width = 264, Height = 106, Background = System.Windows.Media.Brushes.Transparent };

                // Layer 1 (Back): Corner-perched mini mascot peeking over top-right shoulder
                _petCanvas = new Canvas();
                _petCanvas.Width = 50;
                _petCanvas.Height = 50;
                _petCanvas.Background = System.Windows.Media.Brushes.Transparent;
                _petCanvas.Cursor = Cursors.Hand;
                _petCanvas.ToolTip = "悬停展开灵动岛 · 点击固定巡线台 · 拖动移动";
                AttachPetDragOrClick(_petCanvas);
                Canvas.SetLeft(_petCanvas, 194);
                Canvas.SetTop(_petCanvas, 0);
                islandRoot.Children.Add(_petCanvas);

                // Layer 2 (Middle): Sleek 236x42 Cindy Dynamic Island Capsule
                _pillVisual = new Border();
                _pillVisual.Width = 236;
                _pillVisual.Height = 42;
                _pillVisual.CornerRadius = new CornerRadius(21);
                _pillVisual.BorderThickness = new Thickness(0.9);
                _pillVisual.Cursor = Cursors.Hand;
                _pillVisual.Effect = new System.Windows.Media.Effects.DropShadowEffect {
                    Color = Colors.Black, BlurRadius = 14, ShadowDepth = 4, Direction = 270, Opacity = 0.34
                };

                Grid pillGrid = new Grid();
                // Soft diffused contact shadow cast by perched mascot on top-right rim
                Ellipse rimShadow = new Ellipse {
                    Width = 32, Height = 5, IsHitTestVisible = false,
                    Fill = new SolidColorBrush(WpfColor.FromArgb(46, 0, 0, 0)),
                    HorizontalAlignment = HorizontalAlignment.Right,
                    VerticalAlignment = VerticalAlignment.Top,
                    Margin = new Thickness(0, 1, 16, 0)
                };
                pillGrid.Children.Add(rimShadow);

                DockPanel pillRow = new DockPanel { Margin = new Thickness(12, 0, 10, 0), VerticalAlignment = VerticalAlignment.Center };

                // Right cluster: chevron + refresh micro-button + micro fleet bars + divider
                StackPanel rightCluster = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                DockPanel.SetDock(rightCluster, Dock.Right);

                Border div = new Border { Width = 1, Height = 14, Margin = new Thickness(6, 0, 7, 0), Background = new SolidColorBrush(WpfColor.FromArgb(38, 242, 239, 233)) };
                rightCluster.Children.Add(div);

                _islandBars = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                rightCluster.Children.Add(_islandBars);

                _islandRefBtn = MakeSmallRoundBtn("↻", "立即刷新");
                _islandRefBtn.Width = 22;
                _islandRefBtn.Height = 22;
                _islandRefBtn.FontSize = 11.5;
                _islandRefBtn.Margin = new Thickness(5, 0, 2, 0);
                _islandRefBtn.BorderThickness = new Thickness(0);
                _islandRefBtn.Background = System.Windows.Media.Brushes.Transparent;
                RegisterRefreshControl(_islandRefBtn);
                _islandRefBtn.Click += delegate { TriggerRefresh(); TriggerDoctorRefresh(); };
                rightCluster.Children.Add(_islandRefBtn);

                _pillChevron = new TextBlock {
                    Text = "▾", FontSize = 11.5, FontWeight = FontWeights.Bold,
                    VerticalAlignment = VerticalAlignment.Center, Margin = new Thickness(2, 0, 1, 0),
                    IsHitTestVisible = false
                };
                rightCluster.Children.Add(_pillChevron);
                pillRow.Children.Add(rightCluster);

                // Left clickable status trigger (pins open when clicked)
                Button pillBtn = ResponsiveButton();
                pillBtn.Background = System.Windows.Media.Brushes.Transparent;
                pillBtn.BorderThickness = new Thickness(0);
                pillBtn.Padding = new Thickness(0);
                pillBtn.Cursor = Cursors.Hand;
                pillBtn.HorizontalContentAlignment = HorizontalAlignment.Left;
                pillBtn.ToolTip = "鼠标放上展开，点击固定巡线台";
                AutomationProperties.SetName(pillBtn, "打开巡线台，连接设备或修复");
                pillBtn.Click += delegate {
                    _openedByHover = false;
                    _hoverFromIsland = false;
                    ToggleMode();
                };

                StackPanel leftCluster = new StackPanel { Orientation = Orientation.Horizontal, VerticalAlignment = VerticalAlignment.Center };
                Grid orbBox = new Grid { Width = 15, Height = 15, Margin = new Thickness(0, 0, 7, 0), VerticalAlignment = VerticalAlignment.Center };
                _pillHalo = new Ellipse { Width = 15, Height = 15, Opacity = 0.25 };
                _pillDot = new Ellipse { Width = 7.5, Height = 7.5 };
                orbBox.Children.Add(_pillHalo);
                orbBox.Children.Add(_pillDot);
                leftCluster.Children.Add(orbBox);

                _pillText = new TextBlock {
                    FontSize = 12, FontWeight = FontWeights.Medium,
                    TextTrimming = TextTrimming.CharacterEllipsis, MaxWidth = 104,
                    VerticalAlignment = VerticalAlignment.Center,
                    FontFamily = new System.Windows.Media.FontFamily("Segoe UI Variable, Segoe UI, Microsoft YaHei UI")
                };
                leftCluster.Children.Add(_pillText);
                pillBtn.Content = leftCluster;
                pillRow.Children.Add(pillBtn);

                pillGrid.Children.Add(pillRow);
                _pillVisual.Child = pillGrid;
                Canvas.SetLeft(_pillVisual, 14);
                Canvas.SetTop(_pillVisual, 36);
                islandRoot.Children.Add(_pillVisual);

                // Layer 3 (Front): Tiny resting paws gripping the top-right rim (shown for cat looks)
                _islandPaws = new StackPanel { Orientation = Orientation.Horizontal, IsHitTestVisible = false };
                WpfColor pawFur = WpfColor.FromRgb(247, 244, 236);
                WpfColor pawInk = WpfColor.FromArgb(185, 38, 34, 28);
                for (int i = 0; i < 2; i++) {
                    Border paw = new Border {
                        Width = 9.5, Height = 5.5, CornerRadius = new CornerRadius(3),
                        Background = new SolidColorBrush(pawFur),
                        BorderBrush = new SolidColorBrush(pawInk),
                        BorderThickness = new Thickness(0.75),
                        Margin = new Thickness(i == 0 ? 0 : 10, 0, 0, 0)
                    };
                    _islandPaws.Children.Add(paw);
                }
                Canvas.SetLeft(_islandPaws, 205);
                Canvas.SetTop(_islandPaws, 34);
                islandRoot.Children.Add(_islandPaws);

                // Layer 4 (Below Island): Optional gentle speech toast when petted
                _bubbleBorder = new Border {
                    CornerRadius = new CornerRadius(12), Padding = new Thickness(10, 4, 10, 4),
                    BorderThickness = new Thickness(0.75), Visibility = Visibility.Hidden, MaxWidth = 232
                };
                _bubbleText = new TextBlock {
                    FontSize = 10.5, FontWeight = FontWeights.Medium, TextAlignment = TextAlignment.Center,
                    TextTrimming = TextTrimming.CharacterEllipsis
                };
                _bubbleBorder.Child = _bubbleText;
                Canvas.SetLeft(_bubbleBorder, 16);
                Canvas.SetTop(_bubbleBorder, 80);
                islandRoot.Children.Add(_bubbleBorder);

                _rootGrid.Children.Add(islandRoot);
            }
            else
            {
                BuildTide();
            }
            if (_spark.Source != null)
            {
                var layer = new Canvas { IsHitTestVisible = false, ClipToBounds = true };
                var old = _spark.Parent as Canvas;
                if (old != null) old.Children.Remove(_spark);
                layer.Children.Add(_spark);
                _rootGrid.Children.Add(layer);
            }
            UpdateUI();
        }

        private BitmapSource LoadArt(string file, int width, int height)
        {
            try
            {
                string path = System.IO.Path.Combine(_repoDir, "widgets", file);
                if (!File.Exists(path) || new FileInfo(path).Length > 4000000) return null;
                var image = new BitmapImage();
                using (var stream = File.OpenRead(path))
                {
                    image.BeginInit();
                    image.CacheOption = BitmapCacheOption.OnLoad;
                    image.StreamSource = stream;
                    image.EndInit();
                }
                image.Freeze();
                return image.PixelWidth == width && image.PixelHeight == height ? image : null;
            }
            catch (Exception) { return null; } // keep the original vector renderer
        }

        private void LoadPoses()
        {
            _spark.Source = LoadArt("ward-pin.png", 132, 160);
            var atlas = LoadArt("ward-poses.png", 512, 512 * Actors.Length);
            if (atlas == null) return;
            for (int i = 0; i < _poses.Length; i++)
            {
                _poses[i] = new CroppedBitmap(atlas, new Int32Rect(i%4*128, i/4*128, 128, 128));
                _poses[i].Freeze();
            }
            RenderOptions.SetBitmapScalingMode(_portrait, BitmapScalingMode.HighQuality);
            _portrait.RenderTransform = _headTilt;
            _portrait.RenderTransformOrigin = new WpfPoint(.5, .5);
        }

        private void Pose()
        {
            int x = Math.Sign(Math.Round(_gaze.X)) + 1;
            int y = Math.Sign(Math.Round(_gaze.Y)) + 1;
            int frame = !SystemParameters.ClientAreaAnimation ? 15 :
                _isPetted ? 12+x : _isBlinking ? 9+x : y*3+x;
            _portrait.Source = _poses[(_isPetMode ? 0 : _headerActor*16)+frame];
        }

        private void Spark(Button button)
        {
            if (_spark.Source == null || !button.IsVisible) return;
            var corner = button.TranslatePoint(new WpfPoint(button.ActualWidth,0), _rootGrid);
            Canvas.SetLeft(_spark, Math.Max(0, Math.Min(_rootGrid.ActualWidth-18,corner.X-10)));
            Canvas.SetTop(_spark, Math.Max(0,corner.Y-9));
            _spark.BeginAnimation(OpacityProperty, new DoubleAnimation(1, 0, TimeSpan.FromMilliseconds(360)));
        }

        private static Button ResponsiveButton()
        {
            var scale = new ScaleTransform();
            var button = new Button { RenderTransform = scale, RenderTransformOrigin = new WpfPoint(.5, .5) };
            Action<bool> pulse = pressed => {
                bool enabled = button.IsEnabled && SystemParameters.ClientAreaAnimation;
                if (enabled && pressed)
                {
                    var window = Window.GetWindow(button) as WardWindow;
                    if (window != null) window.Spark(button);
                }
                double target = !enabled ? 1 : pressed ? .945 : button.IsMouseOver ? 1.025 : 1;
                var duration = TimeSpan.FromMilliseconds(!enabled ? 0 : pressed ? 85 : 190);
                var motion = new DoubleAnimation(target, duration);
                if (!pressed) motion.EasingFunction = new BackEase { EasingMode = EasingMode.EaseOut, Amplitude = .42 };
                scale.BeginAnimation(ScaleTransform.ScaleXProperty, motion);
                scale.BeginAnimation(ScaleTransform.ScaleYProperty, motion);
            };
            button.MouseEnter += delegate { pulse(button.IsPressed); };
            button.MouseLeave += delegate { pulse(false); };
            button.PreviewMouseLeftButtonDown += delegate { pulse(true); };
            button.LostMouseCapture += delegate { pulse(false); };
            button.PreviewKeyDown += delegate(object sender, KeyEventArgs e)
            {
                if (!e.IsRepeat && (e.Key == Key.Space || e.Key == Key.Enter)) pulse(true);
            };
            button.PreviewKeyUp += delegate { pulse(false); };
            button.LostKeyboardFocus += delegate { pulse(false); };
            button.IsEnabledChanged += delegate { pulse(false); };
            return button;
        }

        private bool CanRepair()
        {
            return !Program.Preview && _repair == null && !_isRefreshing && _snapshot != null &&
                _snapshot.Pending == 0 && _installingComp == null;
        }

        private void StartRepair(HostStatus host)
        {
            if (!CanRepair() || !host.Repairable || !_snapshot.Hosts.Contains(host)) return;
            string helper = System.IO.Path.Combine(_repoDir, "bin", "wnk-dock.py");
            _repairOutcome = null;
            _showHistory = _showSettings = _showLooks = false;
            var options = new ProcessStartInfo(_pythonExe, string.Format(
                "-B \"{0}\" --config \"{1}\" --repair {2} {3}", helper, _configPath, host.Id, host.Proof)) {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true,
                RedirectStandardOutput = true, StandardOutputEncoding = Encoding.ASCII
            };
            Process proc;
            try { proc = Process.Start(options); }
            catch (Exception) { _repairOutcome = "暂时无法检查，请重新连接"; UpdateUI(); return; }
            _repair = proc;
            _target = host;
            _repairPhase = RepairPhase.Checking;
            SetRefreshControlsEnabled(false);
            UpdateUI();
            ThreadPool.QueueUserWorkItem(delegate {
                string result = null;
                try
                {
                    result = proc.StandardOutput.ReadLine();
                    if (result == "ready")
                    {
                        Dispatcher.BeginInvoke(new Action(delegate {
                            if (_repair != proc || _repairPhase != RepairPhase.Checking) return;
                            if (!_isWindowVisible || _isPetMode) { CancelRepair(); return; }
                            _repairPhase = RepairPhase.Ready;
                            UpdateUI();
                        }));
                        result = proc.StandardOutput.ReadLine();
                    }
                    if (!proc.WaitForExit(2500) || proc.ExitCode != 0) result = null;
                }
                catch (IOException) { result = null; }
                finally {
                    Dispatcher.BeginInvoke(new Action(delegate {
                        proc.Dispose();
                        if (_repair != proc) return;
                        bool sent = _repairPhase == RepairPhase.Sent;
                        _repair = null;
                        _repairPhase = RepairPhase.Idle;
                        string text;
                        switch (result)
                        {
                            case "verified": text = sent ? "修复完成，复查通过" : "未提交修复"; break;
                            case "stale": text = "状态已变，请重新检查"; break;
                            case "expired": text = "确认已过期，未执行"; break;
                            case "cancelled": text = "已取消"; break;
                            case "failed": text = "未能修复，请在设备上检查"; break;
                            case "incomplete": text = "复查仍有问题，请在设备上检查"; break;
                            default: text = sent ? "结果未确认，请先复查，不要重复提交" : "预检未完成，未执行"; break;
                        }
                        _repairOutcome = host.Name + "  ·  " + text;
                        TriggerRefresh();
                    }));
                }
            });
        }

        private void ConfirmRepair()
        {
            if (_repair == null || _repairPhase != RepairPhase.Ready || !_isWindowVisible || _isPetMode) return;
            _repairPhase = RepairPhase.Sent;
            UpdateUI();
            try {
                _repair.StandardInput.WriteLine("confirm");
                _repair.StandardInput.Close();
            }
            catch (IOException) { } // The reader reports loss of the receipt; never retry a write.
        }

        private void CancelRepair()
        {
            if (_repair == null || _repairPhase == RepairPhase.Sent) return;
            var proc = _repair;
            _repair = null;
            _repairPhase = RepairPhase.Idle;
            try { proc.StandardInput.Close(); } catch (IOException) { }
            _repairOutcome = _target.Name + "  ·  已取消，未作更改";
            SetRefreshControlsEnabled(true);
        }

        private Button MakeSmallRoundBtn(string text, string tip)
        {
            Button b = ResponsiveButton();
            b.Content = text;
            b.ToolTip = tip;
            AutomationProperties.SetName(b, tip);
            b.Width = 26;
            b.Height = 26;
            b.FontSize = 11;
            b.Foreground = new SolidColorBrush(WpfColor.FromRgb(242, 239, 233));
            b.Background = new SolidColorBrush(WpfColor.FromArgb(242, 35, 34, 32));
            b.BorderBrush = new SolidColorBrush(WpfColor.FromArgb(38, 242, 239, 233));
            b.BorderThickness = new Thickness(1);
            b.Cursor = Cursors.Hand;
            return b;
        }

        private double PanelHeight()
        {
            return Math.Min(CardHeight, SystemParameters.WorkArea.Height - 14);
        }

        private void ApplyModeLayout(bool initial)
        {
            Rect wa = SystemParameters.WorkArea;
            double newW = _isPetMode ? 264 : CardWidth;
            double newH = _isPetMode ? 106 : PanelHeight();
            if (!initial)
            {
                // Anchor symmetrically to top-center so Dynamic Island unfolds straight down and folds back cleanly.
                double midX = Left + Width / 2.0;
                double topEdge = Top;
                Width = newW;
                Height = newH;
                Left = Math.Max(wa.Left + 8, Math.Min(wa.Right - newW - 8, Math.Round(midX - newW / 2.0)));
                Top = Math.Max(wa.Top + 4, Math.Min(wa.Bottom - newH - 8, topEdge));
            }
            else
            {
                Width = newW;
                Height = newH;
                if (_isPetMode)
                {
                    Left = Program.Preview ? wa.Left + 18 : Math.Round(wa.Left + (wa.Width - newW) / 2.0);
                    Top = wa.Top + 6;
                }
                else
                {
                    Left = Program.Preview ? wa.Left + 18 : wa.Right - newW - 14;
                    Top = wa.Bottom - newH - 12;
                }
            }
        }

        private void OpenCat()
        {
            _openedByHover = false;
            _hoverFromIsland = false;
            if (_isPetMode) ToggleMode();
            else PetMascot();
        }

        private void ToggleMode()
        {
            CancelRepair();
            CloseInside();
            _showLooks = _showHistory = false;
            _isPetMode = !_isPetMode;
            SavePrefs();
            BuildContent();
            ApplyModeLayout(false);
            if (!_isPetMode && (DateTime.Now - _lastSuccess).TotalSeconds > 10) TriggerRefresh();
        }

        private void TogglePin()
        {
            _isPinned = !_isPinned;
            Topmost = _isPinned;
            if (_menuPin != null) _menuPin.Checked = _isPinned;
            SavePrefs();
        }

        private void HideToTray()
        {
            _openedByHover = false;
            _hoverFromIsland = false;
            if (_hoverOpenTimer != null) _hoverOpenTimer.Stop();
            if (_islandHoverTimer != null) _islandHoverTimer.Stop();
            if (_hoverCloseTimer != null) _hoverCloseTimer.Stop();
            CancelRepair();
            CloseInside();
            Hide();
            _isWindowVisible = false;
            _animTimer.Stop();
            ReschedulePoll();
        }

        private void ToggleVisible()
        {
            if (_isWindowVisible && Visibility == Visibility.Visible)
            {
                HideToTray();
            }
            else
            {
                Show();
                Activate();
                _isWindowVisible = true;
                UpdateUI();
                _animTimer.IsEnabled = SystemParameters.ClientAreaAnimation;
                ReschedulePoll();
                if ((DateTime.Now - _lastSuccess).TotalSeconds > 10.0)
                {
                    TriggerRefresh();
                }
            }
        }

        private void PetMascot()
        {
            _petResetTimer.Stop();
            _isPetted = true;
            string mood = CurrentMood();
            if (_snapshot == null && !_isRefreshing)
                _petBubble = "没有收到检查结果，点刷新再试一次。";
            else if (_snapshot != null && _snapshot.Unconfigured == _snapshot.Total)
                _petBubble = "打开「设置」，完成本机配置。";
            else if (_snapshot != null && _snapshot.Offline > 0 && mood != "alert")
                _petBubble = "有设备没有回应，稍后可以再刷新。";
            else if (mood == "happy")
            {
                if (_doctor != null && !_doctor.AllReady)
                {
                    _petBubble = string.Format("还有 {0} 项待配置，点「设置」查看。", _doctor.Total - _doctor.ReadyCount);
                }
                else
                {
                    _petBubble = _happyLines[_happyIdx % _happyLines.Length];
                    _happyIdx++;
                }
            }
            else if (mood == "warn")
            {
                _petBubble = "有一处需要留意。点开看检查依据。";
            }
            else if (mood == "alert")
            {
                _petBubble = "发现阻断。先处理原因，再验证出口。";
            }
            else
            {
                _petBubble = "正在读取工作站状态…";
            }
            _petResetTimer.Start();
            UpdateUI();
        }

        private void SetGaze(WpfPoint point, double size)
        {
            _gaze = new WpfPoint(Math.Min(1, Math.Max(-1, 2 * point.X / size - 1)),
                                 Math.Min(1, Math.Max(-1, 2 * point.Y / size - 1)));
        }

        private void OnMotionSetting(object sender, System.ComponentModel.PropertyChangedEventArgs e)
        {
            if (e.PropertyName != "ClientAreaAnimation") return;
            _animTimer.IsEnabled = _isWindowVisible && SystemParameters.ClientAreaAnimation;
            if (!_animTimer.IsEnabled)
            {
                _float.Y = _iris.X = _iris.Y = _headTilt.Angle = 0;
                _gaze = new WpfPoint();
                _isBlinking = false;
                DrawCurrentMascot();
            }
        }

        private void OnAnimTick(object sender, EventArgs e)
        {
            // Crops are frozen once. Keep the vector renderer as an offline fallback.
            _animPhase += 0.18;
            _blinkTicks = (_blinkTicks + 1) % 46;
            bool blink = _blinkTicks >= 44;
            if (blink != _isBlinking)
            {
                _isBlinking = blink;
                if (_poses[0] == null) DrawCurrentMascot();
            }
            double s = _isPetMode ? 1.16 : 0.48;
            _float.Y = Math.Sin(_animPhase) * 2.8 * s;
            _iris.X += (_gaze.X * 1.7 * s - _iris.X) * .55;
            _iris.Y += (_gaze.Y * 1.3 * s - _iris.Y) * .55;
            _headTilt.Angle += (_gaze.X * 5 - _headTilt.Angle) * .38;
            if (_poses[0] != null) { Pose(); return; }
            double swing = Math.Sin(_animPhase * 1.15) * 4.5;
            _tailTip.Point2 = new WpfPoint((84 + swing) * s, (57 - swing * 0.4) * s);
        }

        private void DrawCurrentMascot()
        {
            if (_isPetMode && _petCanvas != null)
            {
                if (_poses[0] != null)
                {
                    _petCanvas.Children.Clear();
                    _petCanvas.RenderTransform = _float;
                    var old = _portrait.Parent as Canvas;
                    if (old != null) old.Children.Remove(_portrait);
                    Pose();
                    _portrait.Width = _portrait.Height = 48;
                    _portrait.Clip = new EllipseGeometry(new WpfPoint(24, 24), 22, 22);
                    Canvas.SetLeft(_portrait, 1);
                    Canvas.SetTop(_portrait, 1);
                    _petCanvas.Children.Add(_portrait);
                    DrawBadge(_petCanvas, CurrentMood(), 0.50, WpfColor.FromRgb(255, 138, 112));
                }
                else
                {
                    DrawMascot(_petCanvas, 50);
                }
            }
            else if (!_isPetMode && _headerMascotCanvas != null)
            {
                if (_poses[0] == null) DrawMascot(_headerMascotCanvas, 22);
                else {
                    if (_portrait.Parent != _headerMascotCanvas) {
                        var old = _portrait.Parent as Canvas;
                        if (old != null) old.Children.Remove(_portrait);
                        _portrait.Width = _portrait.Height = 22;
                        _portrait.Clip = new EllipseGeometry(new WpfPoint(11, 11), 11, 11);
                        Canvas.SetLeft(_portrait,0);
                        Canvas.SetTop(_portrait,0);
                        _headerMascotCanvas.Children.Add(_portrait);
                    }
                    Pose();
                }
            }
        }

        private void DrawMascot(Canvas c, double sz)
        {
            c.Children.Clear();
            string mood = CurrentMood();
            WpfColor halo = MoodWpfColor(mood);
            WpfColor sakura = WpfColor.FromRgb(255, 138, 112);
            WpfColor cyan = WpfColor.FromRgb(125, 225, 211);
            WpfColor fur = WpfColor.FromRgb(247, 245, 236);
            WpfColor ink = WpfColor.FromRgb(13, 31, 43);

            double s = sz / 100.0;
            c.RenderTransform = _float;
            const double bobY = 0;
            double tailSwing = Math.Sin(_animPhase * 1.15) * 4.5;

            // Soft guardian aura
            Ellipse aura = new Ellipse();
            aura.Width = 92 * s;
            aura.Height = 92 * s;
            aura.Fill = new SolidColorBrush(WpfColor.FromArgb(mood == "alert" ? (byte)64 : (byte)40, halo.R, halo.G, halo.B));
            Canvas.SetLeft(aura, 4 * s);
            Canvas.SetTop(aura, 4 * s);
            c.Children.Add(aura);

            // Dashed halo ring
            Ellipse ring = new Ellipse();
            ring.Width = 86 * s;
            ring.Height = 86 * s;
            ring.Stroke = new SolidColorBrush(WpfColor.FromArgb(190, halo.R, halo.G, halo.B));
            ring.StrokeThickness = Math.Max(1.2, 2.0 * s);
            ring.StrokeDashArray = new DoubleCollection(new double[] { 4, 3 });
            Canvas.SetLeft(ring, 7 * s);
            Canvas.SetTop(ring, 7 * s);
            c.Children.Add(ring);
            if (_poses[0] != null)
            {
                var old = _portrait.Parent as Canvas;
                if (old != null) old.Children.Remove(_portrait);
                Pose();
                _portrait.Width = _portrait.Height = 80*s;
                Canvas.SetLeft(_portrait, 10*s);
                Canvas.SetTop(_portrait, 10*s);
                c.Children.Add(_portrait);
                DrawBadge(c, mood, s, sakura);
                return;
            }

            // Tail
            WpfPath tail = new WpfPath();
            PathGeometry tg = new PathGeometry();
            PathFigure tf = new PathFigure();
            tf.StartPoint = new WpfPoint(66 * s, 77 * s + bobY);
            _tailTip = new QuadraticBezierSegment(
                new WpfPoint(85 * s, 76 * s + bobY),
                new WpfPoint((84 + tailSwing) * s, (57 - tailSwing * 0.4) * s + bobY),
                true
            );
            tf.Segments.Add(_tailTip);
            tg.Figures.Add(tf);
            tail.Data = tg;
            tail.Stroke = new SolidColorBrush(fur);
            tail.StrokeThickness = 6.5 * s;
            tail.StrokeStartLineCap = PenLineCap.Round;
            tail.StrokeEndLineCap = PenLineCap.Round;
            c.Children.Add(tail);

            // Body
            System.Windows.Shapes.Rectangle body = new System.Windows.Shapes.Rectangle();
            body.Width = 38 * s;
            body.Height = 28 * s;
            body.RadiusX = 13 * s;
            body.RadiusY = 13 * s;
            body.Fill = new SolidColorBrush(fur);
            body.Stroke = new SolidColorBrush(ink);
            body.StrokeThickness = Math.Max(1.0, 1.8 * s);
            Canvas.SetLeft(body, 31 * s);
            Canvas.SetTop(body, 61 * s + bobY);
            c.Children.Add(body);

            var bodyLayer = c;
            c = new Canvas { Width = sz, Height = sz, RenderTransform = _headTilt,
                             RenderTransformOrigin = new WpfPoint(.5,.64), IsHitTestVisible = false };
            bodyLayer.Children.Add(c);

            // Left & Right Cat Ears
            AddPoly(c, new double[,] { { 26, 40 }, { 22, 16 }, { 43, 27 } }, s, bobY, fur, ink, 1.8);
            AddPoly(c, new double[,] { { 27.5, 36 }, { 25.5, 22 }, { 38, 29 } }, s, bobY, WpfColor.FromArgb(165, sakura.R, sakura.G, sakura.B), Colors.Transparent, 0);
            AddPoly(c, new double[,] { { 74, 40 }, { 78, 16 }, { 57, 27 } }, s, bobY, fur, ink, 1.8);
            AddPoly(c, new double[,] { { 72.5, 36 }, { 74.5, 22 }, { 62, 29 } }, s, bobY, WpfColor.FromArgb(165, sakura.R, sakura.G, sakura.B), Colors.Transparent, 0);

            // Head
            Ellipse head = new Ellipse();
            head.Width = 58 * s;
            head.Height = 46 * s;
            head.Fill = new SolidColorBrush(fur);
            head.Stroke = new SolidColorBrush(ink);
            head.StrokeThickness = Math.Max(1.0, 1.9 * s);
            Canvas.SetLeft(head, 21 * s);
            Canvas.SetTop(head, 24 * s + bobY);
            c.Children.Add(head);

            // Cyber hairpin
            AddPoly(c, new double[,] { { 63, 28 }, { 72, 26 }, { 68, 33 } }, s, bobY, cyan, Colors.Transparent, 0);

            // Cyan ribbon & sakura bell
            System.Windows.Shapes.Rectangle scarf = new System.Windows.Shapes.Rectangle();
            scarf.Width = 32 * s;
            scarf.Height = 7 * s;
            scarf.RadiusX = 3.5 * s;
            scarf.RadiusY = 3.5 * s;
            scarf.Fill = new SolidColorBrush(cyan);
            Canvas.SetLeft(scarf, 34 * s);
            Canvas.SetTop(scarf, 64 * s + bobY);
            c.Children.Add(scarf);

            Ellipse bell = new Ellipse();
            bell.Width = 8 * s;
            bell.Height = 8 * s;
            bell.Fill = new SolidColorBrush(sakura);
            bell.Stroke = System.Windows.Media.Brushes.White;
            bell.StrokeThickness = Math.Max(0.8, 1.0 * s);
            Canvas.SetLeft(bell, 46 * s);
            Canvas.SetTop(bell, 67 * s + bobY);
            c.Children.Add(bell);

            // Blush
            byte blushA = _isPetted ? (byte)170 : (byte)95;
            AddEllipse(c, 27, 51, 9, 4.8, s, bobY, WpfColor.FromArgb(blushA, sakura.R, sakura.G, sakura.B));
            AddEllipse(c, 64, 51, 9, 4.8, s, bobY, WpfColor.FromArgb(blushA, sakura.R, sakura.G, sakura.B));

            // Eyes
            var faceLayer = c;
            c = new Canvas { RenderTransform = _iris };
            faceLayer.Children.Add(c);
            if (_isPetted || _isBlinking)
            {
                AddArc(c, 33, 47, 38, 40.5, 43, 47, s, bobY, ink, 2.3);
                AddArc(c, 57, 47, 62, 40.5, 67, 47, s, bobY, ink, 2.3);
            }
            else if (mood == "alert")
            {
                AddPolyline(c, new double[,] { { 33, 42 }, { 42, 46 }, { 33, 50 } }, s, bobY, ink, 2.3);
                AddPolyline(c, new double[,] { { 67, 42 }, { 58, 46 }, { 67, 50 } }, s, bobY, ink, 2.3);
            }
            else
            {
                double[] eyeXs = new double[] { 38.0, 62.0 };
                for (int i = 0; i < eyeXs.Length; i++)
                {
                    double cx = eyeXs[i];
                    AddEllipse(c, cx - 4.4, 41.2, 8.8, 10.2, s, bobY, ink);
                    AddEllipse(c, cx - 2.9, 46.2, 5.8, 4.2, s, bobY, halo);
                    AddEllipse(c, cx - 2.3, 42.3, 2.8, 2.8, s, bobY, Colors.White);
                    AddEllipse(c, cx + 0.9, 47.2, 1.5, 1.5, s, bobY, Colors.White);
                }
            }

            c = faceLayer;
            // Cat mouth
            AddArc(c, 44.5, 54.5, 47.2, 58.2, 50, 54.5, s, bobY, ink, 1.7);
            AddArc(c, 50, 54.5, 52.8, 58.2, 55.5, 54.5, s, bobY, ink, 1.7);

            c = bodyLayer;
            // Paws
            AddStrokedEllipse(c, 36, 78, 9, 6.5, s, bobY, fur, ink, 1.4);
            AddStrokedEllipse(c, 55, 78, 9, 6.5, s, bobY, fur, ink, 1.4);

            // Pet heart & alert badge
            DrawBadge(c, mood, s, sakura);
        }

        private void DrawBadge(Canvas c, string mood, double s, WpfColor sakura)
        {
            const double bobY = 0;
            if (_isPetted)
            {
                TextBlock heart = new TextBlock();
                heart.Text = "♡";
                heart.FontSize = Math.Max(11, 18 * s);
                heart.FontWeight = FontWeights.Bold;
                heart.Foreground = new SolidColorBrush(sakura);
                Canvas.SetLeft(heart, 74 * s);
                Canvas.SetTop(heart, 6 * s + bobY);
                c.Children.Add(heart);
            }
            if (mood == "alert")
            {
                AddStrokedEllipse(c, 74, 4, 21, 21, s, 0, WpfColor.FromRgb(225, 29, 72), Colors.White, 1.5);
                TextBlock bang = new TextBlock();
                bang.Text = "!";
                bang.FontSize = Math.Max(10, 15 * s);
                bang.FontWeight = FontWeights.ExtraBold;
                bang.Foreground = System.Windows.Media.Brushes.White;
                Canvas.SetLeft(bang, 81.5 * s);
                Canvas.SetTop(bang, 5.5 * s);
                c.Children.Add(bang);
            }
        }

        private static void AddPoly(Canvas c, double[,] pts, double s, double dy, WpfColor fill, WpfColor stroke, double sw)
        {
            Polygon p = new Polygon();
            PointCollection pc = new PointCollection();
            for (int i = 0; i < pts.GetLength(0); i++)
            {
                pc.Add(new WpfPoint(pts[i, 0] * s, pts[i, 1] * s + dy));
            }
            p.Points = pc;
            p.Fill = new SolidColorBrush(fill);
            if (sw > 0)
            {
                p.Stroke = new SolidColorBrush(stroke);
                p.StrokeThickness = Math.Max(0.9, sw * s);
                p.StrokeLineJoin = PenLineJoin.Round;
            }
            c.Children.Add(p);
        }

        private static void AddEllipse(Canvas c, double x, double y, double w, double h, double s, double dy, WpfColor fill)
        {
            Ellipse el = new Ellipse();
            el.Width = w * s;
            el.Height = h * s;
            el.Fill = new SolidColorBrush(fill);
            Canvas.SetLeft(el, x * s);
            Canvas.SetTop(el, y * s + dy);
            c.Children.Add(el);
        }

        private static void AddStrokedEllipse(Canvas c, double x, double y, double w, double h, double s, double dy, WpfColor fill, WpfColor stroke, double sw)
        {
            Ellipse el = new Ellipse();
            el.Width = w * s;
            el.Height = h * s;
            el.Fill = new SolidColorBrush(fill);
            el.Stroke = new SolidColorBrush(stroke);
            el.StrokeThickness = Math.Max(0.9, sw * s);
            Canvas.SetLeft(el, x * s);
            Canvas.SetTop(el, y * s + dy);
            c.Children.Add(el);
        }

        private static void AddArc(Canvas c, double x1, double y1, double cx, double cy, double x2, double y2, double s, double dy, WpfColor stroke, double sw)
        {
            WpfPath p = new WpfPath();
            PathGeometry g = new PathGeometry();
            PathFigure f = new PathFigure();
            f.StartPoint = new WpfPoint(x1 * s, y1 * s + dy);
            f.Segments.Add(new QuadraticBezierSegment(new WpfPoint(cx * s, cy * s + dy), new WpfPoint(x2 * s, y2 * s + dy), true));
            g.Figures.Add(f);
            p.Data = g;
            p.Stroke = new SolidColorBrush(stroke);
            p.StrokeThickness = Math.Max(1.0, sw * s);
            p.StrokeStartLineCap = PenLineCap.Round;
            p.StrokeEndLineCap = PenLineCap.Round;
            c.Children.Add(p);
        }

        private static void AddPolyline(Canvas c, double[,] pts, double s, double dy, WpfColor stroke, double sw)
        {
            Polyline pl = new Polyline();
            PointCollection pc = new PointCollection();
            for (int i = 0; i < pts.GetLength(0); i++)
            {
                pc.Add(new WpfPoint(pts[i, 0] * s, pts[i, 1] * s + dy));
            }
            pl.Points = pc;
            pl.Stroke = new SolidColorBrush(stroke);
            pl.StrokeThickness = Math.Max(1.0, sw * s);
            pl.StrokeStartLineCap = PenLineCap.Round;
            pl.StrokeEndLineCap = PenLineCap.Round;
            pl.StrokeLineJoin = PenLineJoin.Round;
            c.Children.Add(pl);
        }

        private void ReschedulePoll()
        {
            _pollTimer.Stop();
            _pollTimer.Interval = TimeSpan.FromSeconds(_isWindowVisible ? 30 : 120);
            _pollTimer.Start();
        }

        private void RegisterRefreshControl(Button button)
        {
            _refreshControl = button;
            button.IsEnabled = !_isRefreshing && _repair == null;
            AutomationProperties.SetName(button, "刷新本机状态");
        }

        private void SetRefreshControlsEnabled(bool enabled)
        {
            if (_refreshControl != null) _refreshControl.IsEnabled = enabled;
        }

        private void TriggerRefresh()
        {
            if (_isRefreshing || _repair != null) return;
            _isRefreshing = true;
            SetRefreshControlsEnabled(false);
            UpdateUI();

            int generation = ++_probeGeneration;
            ThreadPool.QueueUserWorkItem(delegate
            {
                FleetSnapshot partial = null, final = null;
                bool invalid = false;
                try
                {
                    var script = System.IO.Path.Combine(_repoDir, "bin", "wnk-fleet-probe.py");
                    var psi = new ProcessStartInfo(_pythonExe,
                        string.Format("-B \"{0}\" --config \"{1}\" --progress{2}", script, _configPath, Program.Preview ? "" : " --dock"));
                    psi.UseShellExecute = false;
                    psi.CreateNoWindow = true;
                    psi.RedirectStandardOutput = psi.RedirectStandardError = true;
                    psi.StandardOutputEncoding = psi.StandardErrorEncoding = Encoding.UTF8;
                    using (Process proc = Process.Start(psi))
                    {
                        proc.OutputDataReceived += delegate(object sender, DataReceivedEventArgs ev)
                        {
                            if (ev.Data == null || invalid) return;
                            try
                            {
                                var frame = ParseFleetJson(ev.Data);
                                if (frame == null || final != null) { invalid = true; return; }
                                if (frame.Pending == 0) { final = frame; return; }
                                partial = frame;
                                Dispatcher.BeginInvoke(new Action(delegate
                                {
                                    if (!_isRefreshing || generation != _probeGeneration) return;
                                    if (_snapshot == null || _snapshot.Pending > 0) _snapshot = frame;
                                    UpdateUI();
                                }));
                            }
                            catch (Exception) { invalid = true; }
                        };
                        proc.BeginOutputReadLine();
                        proc.BeginErrorReadLine();
                        if (proc.WaitForExit(22000))
                        {
                            proc.WaitForExit(); // drain queued lines before evaluating the final frame
                            if (proc.ExitCode != 0) invalid = true;
                        }
                        else
                        {
                            invalid = true;
                            try { proc.Kill(); } catch (InvalidOperationException) { }
                        }
                    }
                }
                catch (Exception) { invalid = true; }

                Dispatcher.BeginInvoke(new Action(delegate
                {
                    if (generation != _probeGeneration) return;
                    _isRefreshing = _connecting = false;
                    SetRefreshControlsEnabled(true);
                    if (!invalid && final != null)
                    {
                        _snapshot = final;
                        _lastSuccess = DateTime.Now;
                        RecordReading(final);
                        _lastUpdatedText = string.Format("{0:HH:mm:ss} 更新  ·  {1:0.##} 秒", _lastSuccess, final.ElapsedMs/1000.0);
                    }
                    else
                    {
                        _snapshot = partial;
                        _lastUpdatedText = partial == null ? "未收到有效报告，请刷新" : "部分设备未返回，保留本机结果";
                    }
                    UpdateUI();
                }));
            });
        }

        private static string GetStr(Dictionary<string, object> d, string k, string defVal)
        {
            object v;
            return (d != null && d.TryGetValue(k, out v) && v != null) ? Convert.ToString(v) : defVal;
        }

        private static bool GetBool(Dictionary<string, object> d, string k)
        {
            object v;
            return d != null && d.TryGetValue(k, out v) && v is bool && (bool)v;
        }

        private static int GetInt(Dictionary<string, object> d, string k, int defVal)
        {
            object v;
            if (d != null && d.TryGetValue(k, out v) && v != null)
            {
                try { return Convert.ToInt32(v); } catch { }
            }
            return defVal;
        }

        private static FleetSnapshot ParseFleetJson(string raw)
        {
            int idx = raw.IndexOf('{');
            int end = raw.LastIndexOf('}');
            if (idx < 0 || end <= idx) return null;
            JavaScriptSerializer ser = new JavaScriptSerializer();
            Dictionary<string, object> root = ser.Deserialize<Dictionary<string, object>>(raw.Substring(idx, end - idx + 1));
            if (root == null) return null;

            Dictionary<string, object> sum = root.ContainsKey("summary") ? root["summary"] as Dictionary<string, object> : null;
            FleetSnapshot snap = new FleetSnapshot();
            snap.Total = GetInt(sum, "total", 0);
            snap.OkCount = GetInt(sum, "ok", 0);
            snap.Pending = GetInt(sum, "pending", 0);
            snap.Offline = GetInt(sum, "offline", 0);
            snap.Warnings = GetInt(sum, "warnings", 0);
            snap.Errors = GetInt(sum, "errors", 0);
            snap.ElapsedMs = GetInt(root, "elapsed_ms", 0);
            snap.Hosts = new List<HostStatus>();

            ArrayList list = root.ContainsKey("hosts") ? root["hosts"] as ArrayList : null;
            if (list != null)
            {
                foreach (object item in list)
                {
                    Dictionary<string, object> h = item as Dictionary<string, object>;
                    if (h == null) continue;
                    HostStatus hs = new HostStatus();
                    hs.Id = GetStr(h, "id", "host");
                    hs.Name = GetStr(h, "name", hs.Id);
                    hs.Platform = GetStr(h, "platform", "windows");
                    hs.Reachable = GetBool(h, "reachable");
                    hs.Ok = GetBool(h, "ok");
                    hs.Status = GetStr(h, "status", "error");
                    hs.Brief = GetBool(h, "brief");
                    hs.Local = GetBool(h, "local");
                    hs.Note = GetStr(h, "note", "");
                    hs.Access = GetStr(h, "access", "");
                    hs.Action = GetStr(h, "action", "");
                    hs.Proof = GetStr(h, "proof", "");
                    hs.Port = GetInt(h, "port", 7897);
                    hs.Listening = GetBool(h, "listening");
                    hs.ControllerOk = GetBool(h, "controller_ok");
                    hs.PinnedNow = GetStr(h, "pinned_now", "?");
                    hs.PinnedOk = GetBool(h, "pinned_ok");
                    hs.AliveNodes = GetInt(h, "alive_nodes", 0);
                    hs.FailClosedGroups = GetBool(h, "fail_closed_groups");
                    hs.RouterKind = GetStr(h, "router_kind", "none");
                    hs.RouterState = GetStr(h, "router_state", "unchecked");
                    hs.TailscaleSource = GetStr(h, "tailscale_source", "cli");
                    hs.TailscaleExit = GetBool(h, "tailscale_exit");
                    hs.RemoteBypassOk = GetBool(h, "remote_bypass_ok");
                    hs.Ipv6Off = GetBool(h, "ipv6_off");
                    object facts;
                    if (h.TryGetValue("presentation", out facts))
                        hs.LocalState = GetStr(facts as Dictionary<string, object>, "local", "unknown");
                    if (hs.LocalState == "unconfigured") snap.Unconfigured++;
                    hs.ElapsedMs = GetInt(h, "elapsed_ms", 0);
                    hs.Issues = new List<string>();
                    ArrayList iss = h.ContainsKey("issues") ? h["issues"] as ArrayList : null;
                    if (iss != null)
                    {
                        foreach (object o in iss) hs.Issues.Add(Convert.ToString(o));
                    }
                    snap.Hosts.Add(hs);
                }
            }
            if (snap.Hosts.Count == 0 || snap.Pending < 0 ||
                GetBool(root, "partial") != (snap.Pending > 0) ||
                snap.Total != snap.Hosts.Count + snap.Pending ||
                snap.OkCount + snap.Errors != snap.Hosts.Count) return null;
            return snap;
        }

        private void TriggerDoctorRefresh()
        {
            if (_isDoctorRefreshing) return;
            _isDoctorRefreshing = true;
            if (!_isPetMode && _showSettings) UpdateUI();

            ThreadPool.QueueUserWorkItem(delegate
            {
                DoctorSnapshot parsed = null;
                try
                {
                    string script = System.IO.Path.Combine(_repoDir, "bin", "wnk-env.py");
                    if (File.Exists(script))
                    {
                        ProcessStartInfo psi = new ProcessStartInfo();
                        psi.FileName = _pythonExe;
                        psi.Arguments = string.Format("-B \"{0}\" doctor --config \"{1}\"", script, _configPath);
                        psi.UseShellExecute = false;
                        psi.CreateNoWindow = true;
                        psi.RedirectStandardOutput = true;
                        psi.RedirectStandardError = true;
                        psi.StandardOutputEncoding = Encoding.UTF8;
                        psi.StandardErrorEncoding = Encoding.UTF8;

                        using (Process proc = Process.Start(psi))
                        {
                            var output = proc.StandardOutput.ReadToEndAsync();
                            proc.BeginErrorReadLine();
                            if (!proc.WaitForExit(15000)) proc.Kill();
                            else if (proc.ExitCode == 0 && output.Wait(1000))
                                parsed = ParseDoctorJson(output.Result.Trim());
                        }
                    }
                }
                catch { }

                Dispatcher.BeginInvoke(new Action(delegate
                {
                    _isDoctorRefreshing = false;
                    _doctor = parsed;
                    UpdateUI();
                }));
            });
        }

        private static DoctorSnapshot ParseDoctorJson(string raw)
        {
            int idx = raw.IndexOf('{');
            int end = raw.LastIndexOf('}');
            if (idx < 0 || end <= idx) return null;
            JavaScriptSerializer ser = new JavaScriptSerializer();
            Dictionary<string, object> root = ser.Deserialize<Dictionary<string, object>>(raw.Substring(idx, end - idx + 1));
            if (root == null) return null;

            Dictionary<string, object> sum = root.ContainsKey("summary") ? root["summary"] as Dictionary<string, object> : null;
            DoctorSnapshot doc = new DoctorSnapshot();
            doc.Total = GetInt(sum, "total", 0);
            doc.ReadyCount = GetInt(sum, "ready", 0);
            doc.AllReady = GetBool(sum, "all_ready");
            doc.Items = new List<DoctorItem>();

            ArrayList list = root.ContainsKey("items") ? root["items"] as ArrayList : null;
            if (list != null)
            {
                foreach (object item in list)
                {
                    Dictionary<string, object> d = item as Dictionary<string, object>;
                    if (d == null) continue;
                    DoctorItem di = new DoctorItem();
                    di.Id = GetStr(d, "id", "");
                    di.Component = GetStr(d, "component", "");
                    di.Name = GetStr(d, "name", di.Id);
                    di.Installed = GetBool(d, "installed");
                    di.Ready = GetBool(d, "ready");
                    di.Status = GetStr(d, "status", "missing");
                    di.Detail = GetStr(d, "detail", "");
                    Dictionary<string, object> plan = d.ContainsKey("install_plan") ? d["install_plan"] as Dictionary<string, object> : null;
                    if (plan != null)
                    {
                        di.AutoSupported = GetBool(plan, "auto_supported");
                        di.CmdDisplay = GetStr(plan, "cmd_display", "");
                        di.Url = GetStr(plan, "url", "");
                    }
                    doc.Items.Add(di);
                }
            }
            return doc.Total > 0 && doc.Total == doc.Items.Count ? doc : null;
        }

        private void InstallComponent(DoctorItem item)
        {
            if (_installingComp != null || item == null) return;
            if (!item.AutoSupported)
            {
                try
                {
                    if (!string.IsNullOrEmpty(item.CmdDisplay)) Clipboard.SetText(item.CmdDisplay);
                }
                catch { }
                if (!string.IsNullOrEmpty(item.Url))
                {
                    try { Process.Start(new ProcessStartInfo(item.Url) { UseShellExecute = true }); } catch { }
                    _actionIsError = false;
                    _actionNotice = "已打开 " + item.Name + " 官方下载页，并复制命令到剪贴板";
                }
                else
                {
                    _actionIsError = false;
                    _actionNotice = "已复制安装命令：" + item.CmdDisplay;
                }
                UpdateUI();
                return;
            }

            _installingComp = item.Component;
            _actionIsError = false;
            _actionNotice = "正在通过官方源安装 " + item.Name + "，请稍候…";
            UpdateUI();

            ThreadPool.QueueUserWorkItem(delegate
            {
                bool ok = false;
                string msg = "";
                try
                {
                    string script = System.IO.Path.Combine(_repoDir, "bin", "wnk-env.py");
                    ProcessStartInfo psi = new ProcessStartInfo();
                    psi.FileName = _pythonExe;
                    psi.Arguments = string.Format("-B \"{0}\" install {1} --config \"{2}\"", script, item.Component, _configPath);
                    psi.UseShellExecute = false;
                    psi.CreateNoWindow = true;
                    psi.RedirectStandardOutput = true;
                    psi.RedirectStandardError = true;
                    psi.StandardOutputEncoding = Encoding.UTF8;
                    psi.StandardErrorEncoding = Encoding.UTF8;

                    using (Process proc = Process.Start(psi))
                    {
                        string raw = proc.StandardOutput.ReadToEnd();
                        string err = proc.StandardError.ReadToEnd();
                        proc.WaitForExit(300000);
                        int idx = raw.IndexOf('{');
                        int end = raw.LastIndexOf('}');
                        if (idx >= 0 && end > idx)
                        {
                            JavaScriptSerializer ser = new JavaScriptSerializer();
                            Dictionary<string, object> res = ser.Deserialize<Dictionary<string, object>>(raw.Substring(idx, end - idx + 1));
                            ok = GetBool(res, "ok");
                            msg = GetStr(res, "message", ok ? "安装完成" : "安装未完成");
                        }
                        else
                        {
                            ok = proc.ExitCode == 0;
                            msg = string.IsNullOrEmpty(err) ? (ok ? "安装完成" : "安装失败") : err.Trim();
                        }
                    }
                }
                catch (Exception ex)
                {
                    ok = false;
                    msg = ex.Message;
                }

                Dispatcher.BeginInvoke(new Action(delegate
                {
                    _installingComp = null;
                    _actionIsError = !ok;
                    _actionNotice = msg;
                    UpdateUI();
                    TriggerDoctorRefresh();
                    TriggerRefresh();
                }));
            });
        }

        private string CompactStatusText()
        {
            if (_snapshot == null) return _isRefreshing ? "巡检中…" : "检查未完成";
            int healthy = Math.Max(0, _snapshot.OkCount - _snapshot.Warnings);
            if (_snapshot.Pending > 0) return string.Format("{0}/{1} · {2} {3}", healthy, _snapshot.Total,
                _snapshot.Pending, _isRefreshing ? "待返回" : "未完成");
            if (_snapshot.Unconfigured == _snapshot.Total) return "未配置";
            if (_snapshot.Errors > _snapshot.Offline + _snapshot.Unconfigured) return string.Format("{0}/{1} · 待处理", healthy, _snapshot.Total);
            if (_snapshot.Offline > 0) return string.Format("{0}/{1} · {2} 离线", healthy, _snapshot.Total, _snapshot.Offline);
            if (_snapshot.Unconfigured > 0) return string.Format("{0}/{1} · {2} 未配置", healthy, _snapshot.Total, _snapshot.Unconfigured);
            if (_snapshot.Warnings > 0) return string.Format("{0}/{1} 提醒", healthy, _snapshot.Total);
            return string.Format("{0}/{1} 检查通过", healthy, _snapshot.Total);
        }

        private void UpdateUI()
        {
            string mood = CurrentMood();
            string badge = CompactStatusText();

            if (_trayIcon != null)
            {
                DrawIcon old = _trayIcon.Icon;
                _trayIcon.Icon = BuildStatusIcon(mood);
                if (old != null) old.Dispose();
                string tip = (Program.Preview ? "WNK 独立试用 · " : "workstation-net-kit · ") + badge;
                _trayIcon.Text = tip.Length > 63 ? tip.Substring(0, 63) : tip;
            }

            DrawCurrentMascot();

            if (_isPetMode)
            {
                WpfColor mc = MoodWpfColor(mood);
                if (_pillDot != null) _pillDot.Fill = new SolidColorBrush(mc);
                if (_pillHalo != null) _pillHalo.Fill = new SolidColorBrush(mc);
                if (_pillText != null)
                {
                    _pillText.Text = (Program.Preview ? "试用 · " : "") + badge;
                    _pillText.Foreground = InkBrush();
                }
                if (_pillChevron != null)
                {
                    _pillChevron.Foreground = mood == "alert" ? Crimson : MutedBrush();
                }
                if (_islandRefBtn != null)
                {
                    _islandRefBtn.Foreground = MutedBrush();
                }
                if (_islandPaws != null)
                {
                    _islandPaws.Visibility = Visibility.Visible;
                }
                if (_pillVisual != null)
                {
                    if (_isLightTheme)
                    {
                        _pillVisual.Background = new LinearGradientBrush(
                            WpfColor.FromRgb(250, 248, 243), WpfColor.FromRgb(236, 233, 226), 90);
                        _pillVisual.BorderBrush = mood == "alert"
                            ? new SolidColorBrush(WpfColor.FromArgb(180, mc.R, mc.G, mc.B))
                            : new SolidColorBrush(WpfColor.FromArgb(32, 38, 34, 28));
                    }
                    else
                    {
                        _pillVisual.Background = new LinearGradientBrush(
                            WpfColor.FromRgb(38, 36, 34), WpfColor.FromRgb(25, 24, 23), 90);
                        _pillVisual.BorderBrush = mood == "alert"
                            ? new SolidColorBrush(WpfColor.FromArgb(185, mc.R, mc.G, mc.B))
                            : new SolidColorBrush(WpfColor.FromArgb(42, 242, 239, 233));
                    }
                }
                if (_islandBars != null)
                {
                    _islandBars.Children.Clear();
                    var trackBrush = _isLightTheme ? new SolidColorBrush(WpfColor.FromArgb(24, 38, 34, 28)) : new SolidColorBrush(WpfColor.FromArgb(30, 242, 239, 233));
                    var list = _snapshot != null ? _snapshot.Hosts : null;
                    int count = list != null && list.Count > 0 ? Math.Min(5, list.Count) : 3;
                    for (int i = 0; i < count; i++)
                    {
                        double ratio = 0.25;
                        System.Windows.Media.Brush fill = LowBrush();
                        if (list != null && i < list.Count)
                        {
                            byte st = State(list[i]);
                            ratio = st == 1 ? 0.90 : st == 2 ? 0.65 : st == 3 ? 0.40 : 0.24;
                            fill = st == 1 ? PassBrush() : st == 2 ? WarnBrush() : st == 3 ? AlertBrush() : LowBrush();
                        }
                        Grid tube = new Grid { Width = 4.5, Height = 15, Margin = new Thickness(i == 0 ? 0 : 2.5, 0, 0, 0) };
                        tube.Children.Add(new Border { CornerRadius = new CornerRadius(2), Background = trackBrush });
                        tube.Children.Add(new Border {
                            CornerRadius = new CornerRadius(1.5), Background = fill,
                            Height = Math.Max(3.5, 14.0 * ratio), VerticalAlignment = VerticalAlignment.Bottom,
                            Margin = new Thickness(0.5)
                        });
                        _islandBars.Children.Add(tube);
                    }
                }
                if (_bubbleBorder != null && _bubbleText != null)
                {
                    _bubbleBorder.Background = _isLightTheme
                        ? new SolidColorBrush(WpfColor.FromArgb(245, 249, 247, 242))
                        : new SolidColorBrush(WpfColor.FromArgb(245, 34, 33, 31));
                    _bubbleBorder.BorderBrush = _isLightTheme
                        ? new SolidColorBrush(WpfColor.FromArgb(30, 38, 34, 28))
                        : new SolidColorBrush(WpfColor.FromArgb(36, 242, 239, 233));
                    _bubbleText.Foreground = InkBrush();
                    if (!string.IsNullOrEmpty(_petBubble))
                    {
                        _bubbleText.Text = _petBubble;
                        _bubbleBorder.Visibility = Visibility.Visible;
                    }
                    else
                    {
                        _bubbleBorder.Visibility = Visibility.Hidden;
                    }
                }
            }
            else
            {
                UpdateTide();
            }
        }

        private void RebuildSetupPanel()
        {
            _setupPanel.Children.Clear();

            Border topCard = new Border();
            topCard.CornerRadius = new CornerRadius(10);
            topCard.Padding = new Thickness(10, 8, 10, 8);
            topCard.Margin = new Thickness(0, 0, 0, 8);
            topCard.Background = Dye(0x33312f);
            topCard.BorderBrush = Dye(0x423f3b);
            topCard.BorderThickness = new Thickness(1);

            DockPanel topRow = new DockPanel();
            StackPanel topTxt = new StackPanel();
            TextBlock t1 = new TextBlock();
            t1.FontSize = 12;
            t1.FontWeight = FontWeights.SemiBold;
            t1.Foreground = System.Windows.Media.Brushes.White;
            t1.Text = (_doctor == null)
                ? (_isDoctorRefreshing ? "正在检查本机组件…" : "环境检查未完成")
                : (_doctor.AllReady
                    ? string.Format("本机环境已全部就绪 ({0}/{1})", _doctor.ReadyCount, _doctor.Total)
                    : string.Format("本机环境就绪 {0}/{1}", _doctor.ReadyCount, _doctor.Total));
            TextBlock t2 = new TextBlock();
            t2.FontSize = 10;
            t2.Foreground = Muted;
            t2.Text = "可在本页检查组件，完整设置需要内嵌面板。";
            t2.TextWrapping = TextWrapping.Wrap;
            topTxt.Children.Add(t1);
            topTxt.Children.Add(t2);
            topRow.Children.Add(topTxt);
            topCard.Child = topRow;
            _setupPanel.Children.Add(topCard);

            if (_doctor == null || _doctor.Items == null)
            {
                TextBlock wait = new TextBlock();
                wait.Text = _isDoctorRefreshing ? "正在读取组件状态…" : "未收到环境报告，点右上方刷新重试。";
                wait.Foreground = new SolidColorBrush(WpfColor.FromRgb(148, 163, 184));
                wait.FontSize = 11.5;
                wait.Margin = new Thickness(4, 16, 4, 16);
                wait.HorizontalAlignment = HorizontalAlignment.Center;
                _setupPanel.Children.Add(wait);
                return;
            }

            foreach (DoctorItem item in _doctor.Items)
            {
                _setupPanel.Children.Add(BuildDoctorCard(item));
            }
        }

        private Border BuildDoctorCard(DoctorItem item)
        {
            WpfColor dotCol = (item.Status == "ready")
                ? WpfColor.FromRgb(52, 211, 153)
                : ((item.Status == "warn") ? WpfColor.FromRgb(245, 158, 11)
                    : ((item.Status == "optional") ? WpfColor.FromRgb(148, 163, 184) : WpfColor.FromRgb(244, 63, 94)));

            Border card = new Border();
            card.CornerRadius = new CornerRadius(10);
            card.Padding = new Thickness(10, 7, 10, 7);
            card.Margin = new Thickness(0, 0, 0, 6);
            card.Background = System.Windows.Media.Brushes.Transparent;
            card.BorderBrush = Dye(0x413e3b);
            card.BorderThickness = new Thickness(0,0,0,1);

            DockPanel row = new DockPanel();

            // Right action button or ready chip
            FrameworkElement rightCtrl;
            DoctorItem captured = item;
            if (item.Id == "vps_nodes") {
                rightCtrl = MakeChip(item.Ready ? "已就绪" : "待配置", dotCol);
            }
            else if (item.Id == "verify_gate")
            {
                Button b = MakeActionBtn("重新检测", false);
                b.Click += delegate { TriggerRefresh(); TriggerDoctorRefresh(); };
                rightCtrl = b;
            }
            else if (item.Ready)
            {
                rightCtrl = MakeChip("已就绪", WpfColor.FromRgb(52, 211, 153));
            }
            else if (!string.IsNullOrEmpty(item.CmdDisplay) || !string.IsNullOrEmpty(item.Url) || item.AutoSupported)
            {
                bool busy = (_installingComp == item.Component);
                string lbl = busy ? "安装中…" : (item.AutoSupported ? "一键安装" : (string.IsNullOrEmpty(item.Url) ? "复制命令" : "官方下载"));
                Button b = MakeActionBtn(lbl, true);
                b.IsEnabled = (_installingComp == null);
                b.Click += delegate { InstallComponent(captured); };
                rightCtrl = b;
            }
            else
            {
                rightCtrl = MakeChip(item.Status == "optional" ? "可选" : "待配置", dotCol);
            }
            rightCtrl.VerticalAlignment = VerticalAlignment.Center;
            DockPanel.SetDock(rightCtrl, Dock.Right);
            row.Children.Add(rightCtrl);

            StackPanel left = new StackPanel();
            left.Orientation = Orientation.Horizontal;
            Ellipse dot = new Ellipse();
            dot.Width = 7.5;
            dot.Height = 7.5;
            dot.Fill = new SolidColorBrush(dotCol);
            dot.Margin = new Thickness(0, 0, 7, 0);
            dot.VerticalAlignment = VerticalAlignment.Center;
            left.Children.Add(dot);

            StackPanel info = new StackPanel();
            info.Margin = new Thickness(0, 0, 8, 0);
            info.MaxWidth = 166;
            TextBlock nm = new TextBlock();
            nm.Text = item.Name;
            nm.TextWrapping = TextWrapping.Wrap;
            nm.FontSize = 11.5;
            nm.FontWeight = FontWeights.SemiBold;
            nm.Foreground = System.Windows.Media.Brushes.White;
            TextBlock det = new TextBlock();
            det.Text = item.Detail;
            det.FontSize = 10;
            det.Foreground = Muted;
            det.TextWrapping = TextWrapping.Wrap;
            info.Children.Add(nm);
            info.Children.Add(det);
            left.Children.Add(info);
            row.Children.Add(left);

            card.Child = row;
            return card;
        }

        private static Button MakeActionBtn(string label, bool primary)
        {
            var key = NativeKey(label,74,28,delegate { });
            key.FontSize=11;
            if(primary) { key.SetSurface(1,0xece9e2); key.Foreground=Ink; }
            return key;
        }

        private static Border MakeChip(string text, WpfColor col)
        {
            Border b = new Border();
            b.CornerRadius = new CornerRadius(8);
            b.Padding = new Thickness(6, 2, 6, 2);
            b.Margin = new Thickness(0, 0, 5, 3);
            TextBlock tb = new TextBlock();
            tb.Text = text;
            tb.FontSize = 10;
            tb.FontWeight = FontWeights.SemiBold;
            tb.Foreground = new SolidColorBrush(col);
            b.Child = tb;
            return b;
        }
    }

    public static class Program
    {
#if WARD_PREVIEW
        internal static readonly bool Preview = true;
#else
        internal static readonly bool Preview = false;
#endif
        private static string FindPython(string configured)
        {
            if (!string.IsNullOrEmpty(configured) && File.Exists(configured) && configured.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) < 0)
            {
                return configured;
            }
            string pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
            string[] dirs = pathEnv.Split(';');
            string[] names = new string[] { "python.exe", "python3.exe" };
            for (int n = 0; n < names.Length; n++)
            {
                for (int i = 0; i < dirs.Length; i++)
                {
                    string d = dirs[i].Trim();
                    if (string.IsNullOrEmpty(d) || d.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                    string cand = System.IO.Path.Combine(d, names[n]);
                    if (File.Exists(cand)) return cand;
                }
            }
            return "python.exe";
        }

        private static string ResolveRepoDir(string configured)
        {
            string envRepo = Environment.GetEnvironmentVariable("WNK_REPO_DIR");
            string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
            string[] cands = new string[]
            {
                envRepo,
                configured,
                AppDomain.CurrentDomain.BaseDirectory, // unpacked release, no machine-specific launcher file
                System.IO.Path.Combine(home, "workstation-net-kit"),
                System.IO.Path.Combine(home, "projects", "workstation-net-kit")
            };
            for (int i = 0; i < cands.Length; i++)
            {
                string c = cands[i];
                if (!string.IsNullOrEmpty(c) && File.Exists(System.IO.Path.Combine(c, "bin", "wnk-fleet-probe.py")))
                {
                    return c;
                }
            }
            return System.IO.Path.Combine(home, "workstation-net-kit");
        }

        [STAThread]
        public static void Main(string[] args)
        {
            bool createdNew;
            string name = Preview ? "Local\\WorkstationNetKit_WardPreview" : "Local\\WorkstationNetKit_WardWidget_SingleInstance";
            using (Mutex mutex = new Mutex(true, name, out createdNew))
            {
                if (!createdNew)
                {
                    // Strict single-instance guard: never spawn duplicate tray icons or desktop pets.
                    return;
                }

                string exeDir = AppDomain.CurrentDomain.BaseDirectory;
                string cfgRepo = null;
                string cfgPy = null;
                try
                {
                    string cfgFile = System.IO.Path.Combine(exeDir, "ward-widget.config.json");
                    if (File.Exists(cfgFile))
                    {
                        JavaScriptSerializer ser = new JavaScriptSerializer();
                        Dictionary<string, object> obj = ser.Deserialize<Dictionary<string, object>>(File.ReadAllText(cfgFile, Encoding.UTF8));
                        if (obj != null)
                        {
                            if (obj.ContainsKey("repo_dir") && obj["repo_dir"] != null) cfgRepo = Convert.ToString(obj["repo_dir"]);
                            if (obj.ContainsKey("python_exe") && obj["python_exe"] != null) cfgPy = Convert.ToString(obj["python_exe"]);
                        }
                    }
                }
                catch { }

                string home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
                string repoDir = ResolveRepoDir(cfgRepo);
                string pythonExe = FindPython(cfgPy);
                string machineCfg = Environment.GetEnvironmentVariable("WNK_CONFIG");
                if (string.IsNullOrEmpty(machineCfg))
                {
                    machineCfg = System.IO.Path.Combine(home, ".config", "workstation-net-kit", "machine.json");
                }
                string prefsPath = System.IO.Path.Combine(
                    Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "workstation-net-kit",
                    "ward-widget-prefs.json"
                );
                if (Preview)
                {
                    if (string.IsNullOrEmpty(cfgRepo) ||
                        !File.Exists(System.IO.Path.Combine(cfgRepo, "bin", "wnk-fleet-probe.py"))) return;
                    repoDir = cfgRepo;
                    string folder = System.IO.Path.Combine(exeDir, "Profile");
                    Directory.CreateDirectory(folder);
                    machineCfg = System.IO.Path.Combine(folder, "machine.json");
                    prefsPath = System.IO.Path.Combine(folder, "preferences.json");
                    // Per-process only. Do not inherit the daily installation's device roster.
                    Environment.SetEnvironmentVariable("WNK_CONFIG", machineCfg);
                    Environment.SetEnvironmentVariable("WNK_FLEET", System.IO.Path.Combine(folder, "fleet.json"));
                    Environment.SetEnvironmentVariable("WNK_REPO_DIR", repoDir);
                }

                Application app = new Application();
                app.ShutdownMode = ShutdownMode.OnMainWindowClose;
                WardWindow win = new WardWindow(repoDir, pythonExe, machineCfg, prefsPath);
                app.Run(win);
            }
        }
    }
}
