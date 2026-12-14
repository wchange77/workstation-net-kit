using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Shapes;
using System.Windows.Threading;
using WpfPath = System.Windows.Shapes.Path;
using WpfImage = System.Windows.Controls.Image;

namespace WorkstationNetKit
{
    // The shared renderer supplies only the material. Text, keyboard focus,
    // hit testing, selection and the authority to act remain native.
    internal sealed class TideKey : Button
    {
        [DllImport("WardSurface.dll", CallingConvention = CallingConvention.Cdecl, ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.AssemblyDirectory | DllImportSearchPath.System32)]
        private static extern int ward_surface([Out] byte[] pixels, int capacity, int w, int h, float scale,
            int kind, uint color, float x, float y, float press, float reserved, float hover, uint flags);

        [DllImport("WardSurface.dll", CallingConvention = CallingConvention.Cdecl, ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.AssemblyDirectory | DllImportSearchPath.System32)]
        private static extern int ward_coast([Out] byte[] pixels, int capacity, int w, int h, byte[] state,
            int count, int active, uint color, float x, float y, float press, uint flags);

        private const int Coast = 5;
        private int active = -1;
        private byte[] lights;
        private static bool available = File.Exists(System.IO.Path.Combine(
            AppDomain.CurrentDomain.BaseDirectory, "WardSurface.dll"));
        private static readonly ControlTemplate Skin = (ControlTemplate)System.Windows.Markup.XamlReader.Parse(@"
<ControlTemplate xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' TargetType='Button'>
  <Grid Background='Transparent'>
    <Border Background='{TemplateBinding Background}' CornerRadius='14'/>
    <ContentPresenter VerticalAlignment='Center' HorizontalAlignment='Center' RecognizesAccessKey='False'/>
    <Border Name='focus' CornerRadius='14' BorderThickness='1.5' IsHitTestVisible='False'/>
  </Grid>
  <ControlTemplate.Triggers>
    <Trigger Property='IsKeyboardFocused' Value='True'>
      <Setter TargetName='focus' Property='BorderBrush' Value='#417CDD'/>
    </Trigger>
  </ControlTemplate.Triggers>
</ControlTemplate>");

        private readonly DispatcherTimer clock = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(16) };
        private readonly TranslateTransform travel = new TranslateTransform();
        private float x, y, z, hover, aimX, aimY, force, light;
        private int kind = -1;
        private uint color;
        private byte[] pixels;
        private WriteableBitmap frame;
        private ImageBrush material;
        private const int Scale = 2;

        internal TideKey(string title, double width, double height, Action click)
        {
            Template = Skin;
            Width = width; Height = height;
            Foreground = new SolidColorBrush(Color.FromRgb(186, 182, 175));
            FontSize = 12;
            Cursor = Cursors.Hand;
            RenderTransform = travel;
            AutomationProperties.SetName(this, title);
            Click += delegate { if (IsEnabled) click(); };
            clock.Tick += delegate { Tick(); };
            MouseMove += (sender, e) => {
                var point = e.GetPosition(this);
                aimX = Unit(2 * point.X / Width - 1);
                aimY = Unit(2 * point.Y / Height - 1);
                light = 1;
                Animate();
            };
            MouseLeave += delegate { Rest(); };
            LostMouseCapture += delegate { Rest(); };
            PreviewMouseLeftButtonDown += delegate { force = light = 1; Animate(); };
            PreviewMouseLeftButtonUp += delegate { force = 0; Animate(); };
            PreviewKeyDown += (sender, e) => {
                if (e.Key == Key.Enter || e.Key == Key.Space) { force = light = 1; Animate(); }
            };
            PreviewKeyUp += delegate { Rest(); };
            LostKeyboardFocus += delegate { Rest(); };
            IsEnabledChanged += delegate { Rest(); };
            IsVisibleChanged += delegate { if (!IsVisible) Rest(); };
            Unloaded += delegate { clock.Stop(); };
            SetSurface(2, 0xf2efe9);
        }

        private static float Unit(double v) { return (float)Math.Max(-1, Math.Min(1, v)); }
        private void Rest() { aimX = aimY = force = light = 0; Animate(); }

        internal void SetSurface(int style, uint tint)
        {
            if (kind == style && tint == color) return;
            kind = style;
            color = tint;
            Animate();
        }

        internal void SetCoast(byte[] state, int focus, uint tint)
        {
            if (lights != null && lights.SequenceEqual(state) && focus == active && tint == color) return;
            lights = state;
            active = focus;
            color = tint;
            kind = Coast;
            Animate();
        }

        private void Animate()
        {
            if (!IsVisible || !SystemParameters.ClientAreaAnimation || !available) {
                clock.Stop();
                x = y = z = 0;
                hover = light;
                Draw();
            } else if (!clock.IsEnabled) {
                clock.Start();
                Tick();
            }
        }

        private static bool Step(ref float a, float goal, float speed)
        {
            if (Math.Abs(goal - a) < .004f) { a = goal; return false; }
            a += (goal - a) * speed;
            return true;
        }

        private void Tick()
        {
            bool more = Step(ref x, aimX, .24f) | Step(ref y, aimY, .24f) | Step(ref z, force, .49f)
                      | Step(ref hover, light, .29f);
            Draw();
            if (!more) clock.Stop();
        }

        private void Draw()
        {
            if (kind < 0) return;
            travel.Y = z * .75;
            if ((kind == 2 || kind == 4) && hover == 0 && z == 0) {
                Background = Brushes.Transparent;
                return;
            }
            int pad = kind == Coast ? 0 : 4;
            int w = ((int)Width + 2 * pad) * Scale, h = ((int)Height + 2 * pad) * Scale;
            if (available) {
                try {
                    if (frame == null || frame.PixelWidth != w || frame.PixelHeight != h) {
                        pixels = new byte[w * h * 4];
                        frame = new WriteableBitmap(w, h, 96, 96, PixelFormats.Bgra32, null);
                        material = new ImageBrush(frame) {
                            ViewboxUnits = BrushMappingMode.Absolute,
                            Viewbox = new Rect(pad * Scale, pad * Scale, Width * Scale, Height * Scale),
                            Stretch = Stretch.Fill
                        };
                    }
                    int drawn = kind == Coast ?
                        ward_coast(pixels, pixels.Length, w, h, lights, lights.Length, active, color, x, y, z, 1) :
                        ward_surface(pixels, pixels.Length, w, h, Scale, kind, color, x, y, z, 1, hover, 1);
                    if (drawn == pixels.Length) {
                        frame.WritePixels(new Int32Rect(0, 0, w, h), pixels, w * 4, 0);
                        Background = material;
                        return;
                    }
                }
                catch (DllNotFoundException) { available = false; }
                catch (BadImageFormatException) { available = false; }
                catch (EntryPointNotFoundException) { available = false; }
            }
            var ink = Color.FromRgb((byte)(color >> 16), (byte)(color >> 8), (byte)color);
            Background = kind == Coast ? Brushes.Transparent : kind == 1 || kind == 3 ? new SolidColorBrush(ink) :
                new SolidColorBrush(Color.FromArgb(24, ink.R, ink.G, ink.B));
        }
    }

    public partial class WardWindow
    {
        // Cindy Quota-Tray Exact Dual-Theme Palette
        private static readonly Brush Paper = Dye(0xf2efe9), Muted = Dye(0xb5b0a8), Low = Dye(0x8a857e);
        private static readonly Brush LightInk = Dye(0x26221c), LightMuted = Dye(0x6b665e), LightLow = Dye(0x8d887f);
        private static readonly Brush Mint = Dye(0x2aae5b), LightMint = Dye(0x177c3c);
        private static readonly Brush Amber = Dye(0xf87171), LightAlert = Dye(0xd91f37);
        private static readonly Brush WarnCol = Dye(0xf3a115), LightWarn = Dye(0xc4510e);
        private static readonly Brush Crimson = Dye(0xf70121), BrandBlue = Dye(0x417cdd);
        private static readonly Brush Ink = Dye(0x151515), PureWhite = Dye(0xffffff);
        private static readonly uint[] Accent = { 0x417cdd, 0xf2efe9, 0x2aae5b, 0xea6b17, 0x7a9dff };
        private static SolidColorBrush Dye(uint n)
        {
            return new SolidColorBrush(Color.FromRgb((byte)(n >> 16), (byte)(n >> 8), (byte)n));
        }
        private Brush InkBrush() { return _isLightTheme ? LightInk : Paper; }
        private Brush MutedBrush() { return _isLightTheme ? LightMuted : Muted; }
        private Brush LowBrush() { return _isLightTheme ? LightLow : Low; }
        private Brush PassBrush() { return _isLightTheme ? LightMint : Mint; }
        private Brush AlertBrush() { return _isLightTheme ? LightAlert : Amber; }
        private Brush WarnBrush() { return _isLightTheme ? LightWarn : WarnCol; }

        private readonly List<FleetSnapshot> _readings = new List<FleetSnapshot>();
        private string _selected;
        private bool _showHistory;
        private Canvas _sheet, _deviceView, _detail, _trend;
        private StackPanel _hostsPanel, _looks;
        private ScrollViewer _settingsPane, _logPane, _rows;
        private TextBlock _stamp, _headline, _system, _dockNote, _caption, _choice, _setupNotice, _brandText, _devicesTitle;
        private TideKey _linkButton, _fixButton, _lookButton, _settingsButton, _addButton, _historyButton, _minButton;
        private TideKey _confirmButton, _cancelButton, _returnButton, _coast, _avatarKey, _themeToggleButton, _headerThemeBtn;
        private Border _footerRule, _coastCard, _islandCrown, _fixBackdrop;
        private Ellipse _brandDot;
        private Canvas _tubesOverlay;
        private TextBlock _heroRatio;
        private FleetSnapshot _drawnReport;
        private bool _drawnLight;
        private Border _panel;

        private static T Place<T>(Canvas parent, T item, double x, double y) where T : UIElement
        {
            Canvas.SetLeft(item, x); Canvas.SetTop(item, y);
            parent.Children.Add(item);
            return item;
        }

        private static TextBlock Text(string value, double size, Brush color, bool strong = false)
        {
            return new TextBlock {
                Text = value, FontSize = size, Foreground = color, FontWeight = strong ? FontWeights.SemiBold : FontWeights.Normal,
                TextTrimming = TextTrimming.CharacterEllipsis, VerticalAlignment = VerticalAlignment.Center,
                IsHitTestVisible = false
            };
        }

        private static TideKey NativeKey(string caption, double w, double h, Action action)
        {
            return new TideKey(caption, w, h, action) { Content = caption };
        }

        private static WpfPath Glyph(string path, Brush color, double size)
        {
            return new WpfPath { Data = Geometry.Parse(path), Stroke = color, StrokeThickness = 1.35,
                StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round, Stretch = Stretch.Uniform, Width = size, Height = size,
                IsHitTestVisible = false };
        }

        private static TideKey IconKey(string title, string path, Action clicked)
        {
            var key = NativeKey(title, 28, 28, clicked);
            key.ToolTip = title;
            key.Content = Glyph(path, Muted, 13);
            key.SetSurface(4, 0xf2efe9);
            return key;
        }

        private static StackPanel Legend(string path, string label, Brush ink, bool bold = false, bool trailing = false, Brush iconBrush = null)
        {
            var row = new StackPanel { Orientation = Orientation.Horizontal, IsHitTestVisible = false };
            var icon = Glyph(path, iconBrush ?? ink, 11.5);
            icon.Margin = new Thickness(trailing ? 7 : 0, 0, trailing ? 0 : 6, 0);
            if (!trailing) row.Children.Add(icon);
            row.Children.Add(Text(label, 12.5, ink, bold));
            if (trailing) row.Children.Add(icon);
            return row;
        }

        private void BuildTide()
        {
            _drawnReport = null;
            _sheet = new Canvas { Width = CardWidth, Height = CardHeight };
            var body = new Grid();
            body.Children.Add(_sheet);
            body.Children.Add(BuildInside());
            _panel = new Border {
                Width = CardWidth, Height = CardHeight, CornerRadius = new CornerRadius(20),
                BorderThickness = new Thickness(1),
                Child = body
            };
            System.Windows.Documents.TextElement.SetFontFamily(body, new FontFamily("Segoe UI Variable, Segoe UI, Microsoft YaHei UI"));
            _rootGrid.Children.Add(new Viewbox { Child = _panel, Stretch = Stretch.Uniform });

            var header = Place(_sheet, new Border { Width = CardWidth, Height = 55, Cursor = Cursors.SizeAll,
                Background = Brushes.Transparent }, 0, 0);
            header.MouseLeftButtonDown += OnDragHandleMouseDown;
            // Subtle Dynamic Island crown grab-bar connecting collapsed island & expanded sheet
            _islandCrown = Place(_sheet, new Border {
                Width = 34, Height = 3.5, CornerRadius = new CornerRadius(2),
                IsHitTestVisible = false
            }, 161, 5);
            _headerMascotCanvas = new Canvas { Width = 22, Height = 22 };
            _avatarKey = Place(_sheet, new TideKey("更换左上角角色", 28, 30, ToggleLooks)
                { Content = _headerMascotCanvas }, 14, 15);
            _brandText = Place(_sheet, Text(Program.Preview ? "巡线台 · 试用" : "巡线台", 14, InkBrush(), true), 48, 20);
            _brandDot = Place(_sheet, new Ellipse { Width = 4.5, Height = 4.5, IsHitTestVisible = false }, Program.Preview ? 132 : 93, 29);
            _headerThemeBtn = Place(_sheet, IconKey("切换暖纸 / 暖炭", "M12,3 A9,9 0 1 0 21,12 A7,7 0 1 1 12,3", ToggleTheme), 174, 16);
            _lookButton = Place(_sheet, NativeKey("外观", 42, 28, ToggleLooks), 205, 16);
            _settingsButton = Place(_sheet, NativeKey("设置", 60, 28, delegate { OpenInside("overview"); }), 251, 16);
            _settingsButton.Content = Legend("M2,7 H10 M14,7 H22 M2,17 H5 M11,17 H22 M10,7 A2.7,2.7 0 1 0 15.4,7 A2.7,2.7 0 1 0 10,7 M5,17 A2.7,2.7 0 1 0 10.4,17 A2.7,2.7 0 1 0 5,17", "设置", MutedBrush());
            _minButton = Place(_sheet, IconKey("收起为灵动岛", "M6,15 L12,9 L18,15", ToggleMode), 316, 16);

            _heroRatio = Place(_sheet, Text("", 25, InkBrush(), true), 18, 60);
            _headline = Place(_sheet, Text("", 13.5, InkBrush(), true), 68, 70);
            _headline.Width = 162;
            _stamp = Place(_sheet, Text("", 11, MutedBrush()), 18, 98);
            _stamp.Width = 216;
            _linkButton = Place(_sheet, NativeKey("一键连接", 100, 32, ConnectNow), 238, 74);
            RegisterRefreshControl(_linkButton);
            AutomationProperties.SetName(_linkButton, "一键连接");
            _linkButton.ToolTip = "连接并检查已登记的设备";

            _coastCard = Place(_sheet, new Border {
                Width = 324, Height = 108, CornerRadius = new CornerRadius(14),
                BorderThickness = new Thickness(0.75), IsHitTestVisible = false
            }, 16, 129);
            _coast = Place(_sheet, new TideKey("选择设备", CardWidth, 116, PickLight), 0, 125);
            _coast.Opacity = 0.28;
            _tubesOverlay = Place(_sheet, new Canvas { Width = CardWidth, Height = 116, IsHitTestVisible = false }, 0, 125);

            _deviceView = Place(_sheet, new Canvas { Width = CardWidth, Height = 213 }, 0, 243);
            _devicesTitle = Place(_deviceView, Text("我的设备", 12.5, MutedBrush(), true), 18, 7);
            _historyButton = Place(_deviceView, NativeKey("记录", 60, 28, delegate {
                _showHistory = true; UpdateUI();
            }), 253, 1);
            _historyButton.Content = Legend("M3,5 V11 H9 M4,11 A9,9 0 1 1 5,18 M12,7 V13 L16,15", "记录", MutedBrush());
            _addButton = Place(_deviceView, IconKey("添加设备或配对", "M4,12 H20 M12,4 V20",
                delegate { OpenInside("fleet"); }), 316, 1);
            _hostsPanel = new StackPanel();
            _rows = Place(_deviceView, new ScrollViewer {
                Content = _hostsPanel, Width = 324, Height = 172,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled,
                VerticalScrollBarVisibility = ScrollBarVisibility.Auto
            }, 16, 36);

            _detail = Place(_sheet, new Canvas { Width = CardWidth, Height = 210 }, 0, 243);
            _caption = Place(_detail, Text("", 13, InkBrush(), true), 18, 6);
            _themeToggleButton = Place(_detail, NativeKey("切换主题", 76, 26, ToggleTheme), 210, 1);
            _returnButton = Place(_detail, NativeKey("返回", 44, 26, CloseDrawer), 296, 1);
            _looks = Place(_detail, new StackPanel { Orientation = Orientation.Horizontal }, 16, 56);
            for (int i = 0; i < Actors.Length; i++) {
                int n = i;
                var contents = new StackPanel { IsHitTestVisible = false, HorizontalAlignment = HorizontalAlignment.Center };
                contents.Children.Add(new WpfImage { Source = _poses[n * 16 + 4], Width = 42, Height = 42 });
                var label = Text(Actors[n], 10.5, Muted);
                label.Margin = new Thickness(0, 8, 0, 0);
                contents.Children.Add(label);
                var key = new TideKey(Actors[n], 64, 88, delegate {
                    _headerActor = n; SavePrefs(); CloseDrawer();
                }) { Content = contents, ToolTip = Actors[n] };
                _looks.Children.Add(key);
            }
            _logPane = Place(_detail, new ScrollViewer { Width = 318, Height = 160, VerticalScrollBarVisibility = ScrollBarVisibility.Auto }, 19, 37);
            _trend = Place(_detail, new Canvas { Width = 107, Height = 20 }, 130, 5);
            _choice = Place(_detail, Text("", 13.5, InkBrush()), 20, 54);
            _choice.TextWrapping = TextWrapping.Wrap;
            _choice.Width = 314; _choice.MaxHeight = 76;
            _cancelButton = Place(_detail, NativeKey("取消", 64, 32, delegate { CancelRepair(); UpdateUI(); }), 165, 148);
            _confirmButton = Place(_detail, NativeKey("确认修复", 101, 32, ConfirmRepair), 236, 148);
            _confirmButton.SetSurface(3, 0xd91f37);
            _confirmButton.Foreground = PureWhite;
            _confirmButton.FontWeight = FontWeights.SemiBold;

            _footerRule = Place(_sheet, new Border { Height = 1, Width = 324, Background = new SolidColorBrush(Color.FromArgb(24, 242, 239, 233)) }, 16, 458);
            _system = Place(_sheet, Text("", 12.5, InkBrush(), true), 18, 474); _system.Width = 206;
            _dockNote = Place(_sheet, Text("", 11, MutedBrush()), 18, 496);
            _dockNote.Width = 208;
            _fixBackdrop = Place(_sheet, new Border {
                Width = 104, Height = 32, CornerRadius = new CornerRadius(16),
                BorderThickness = new Thickness(0.6), IsHitTestVisible = false
            }, 234, 478);
            _fixButton = Place(_sheet, NativeKey("一键修复", 104, 32, RepairOne), 234, 478);

            _setupPanel = new StackPanel();
            var setup = new StackPanel();
            _setupNotice = Text("", 12, MutedBrush());
            _setupNotice.TextWrapping = TextWrapping.Wrap;
            _setupNotice.Margin = new Thickness(9, 10, 9, 12);
            setup.Children.Add(_setupNotice);
            setup.Children.Add(_setupPanel);
            _settingsPane = new ScrollViewer {
                Content = setup, Width = 323, Visibility = Visibility.Collapsed,
                HorizontalScrollBarVisibility = ScrollBarVisibility.Disabled, VerticalScrollBarVisibility = ScrollBarVisibility.Auto
            };
            _slot.Children.Add(_settingsPane);
        }

        private void ToggleTheme()
        {
            _isLightTheme = !_isLightTheme;
            SavePrefs();
            _drawnReport = null;
            UpdateUI();
        }

        private void CloseDrawer()
        {
            _showSettings = _showHistory = _showLooks = false;
            _actionNotice = null;
            UpdateUI();
        }

        private void ToggleLooks()
        {
            if (_repair != null) return;
            _showHistory = _showSettings = false;
            _showLooks = !_showLooks;
            UpdateUI();
        }

        private void ConnectNow()
        {
            if (_repair != null || _isRefreshing) return;
            _showSettings = _showHistory = _showLooks = false;
            _actionNotice = _repairOutcome = null;
            _connecting = true;
            TriggerRefresh();
        }

        private void RepairOne()
        {
            if (!CanRepair()) return;
            var candidates = _snapshot.Hosts.Where(h => h.Repairable).ToList();
            _showHistory = _showSettings = _showLooks = false;
            _actionNotice = _repairOutcome = null;
            var selected = candidates.Count == 1 ? candidates[0] : candidates.FirstOrDefault(h => h.Id == _selected);
            if (selected == null) {
                _repairOutcome = "请先点选需要修复的设备。";
                UpdateUI();
            } else {
                _selected = selected.Id;
                StartRepair(selected);
            }
        }

        private void RecordReading(FleetSnapshot report)
        {
            if (report.Hosts.Count == 0) return;
            var prior = _readings.FirstOrDefault();
            _readings.Insert(0, report);
            if (_readings.Count > 18) _readings.RemoveAt(18);
            var fault = report.Hosts.FirstOrDefault(h => h.Repairable) ?? report.Hosts.FirstOrDefault(h => !h.Ok);
            var previous = report.Hosts.FirstOrDefault(h => h.Id == _selected);
            bool newFault = fault != null && (prior == null || !prior.Hosts.Any(h => h.Id == fault.Id && !h.Ok));
            if (previous == null || (newFault && previous.Ok))
                _selected = (fault ?? report.Hosts[0]).Id;
        }

        private void SelectDevice(string id)
        {
            if (_repair != null || _showSettings) return;
            _selected = id;
            _repairOutcome = _actionNotice = null;
            _showHistory = _showLooks = false;
            _drawnReport = null;
            UpdateUI();
        }

        private void PickLight()
        {
            if (_snapshot == null || _snapshot.Hosts.Count == 0 || _repair != null) return;
            int count = _snapshot.Hosts.Count;
            int index = _coast.IsMouseOver ? (int)(Mouse.GetPosition(_coast).X * count / CardWidth) :
                (_snapshot.Hosts.FindIndex(h => h.Id == _selected) + 1) % count;
            if (index < 0 || index >= count) return;
            SelectDevice(_snapshot.Hosts[index].Id);
            _rows.ScrollToVerticalOffset(Math.Max(0, index - 2) * 43);
        }

        private static string Platform(HostStatus host)
        {
            return host.Platform == "darwin" ? "Mac" : host.Platform == "linux" ? "Linux" :
                host.Platform == "win32" || host.Platform == "windows" ? "Windows" : "设备";
        }

        private static byte State(HostStatus h)
        {
            return (byte)(!h.Reachable ? 4 : h.LocalState == "unconfigured" ? 0 : !h.Ok ? 3 : h.Status == "warn" ? 2 : 1);
        }

        private static string DeviceIcon(HostStatus host)
        {
            if (host.Platform == "linux") return "M3,3 H21 V10 H3Z M3,14 H21 V21 H3Z M6,6 H8 M6,17 H8";
            if (!host.Local) return "M4,4 H20 V16 H4Z M4,16 L1,20 H23 L20,16";
            return "M2,3 H22 V16 H2Z M12,16 V21 M7,21 H17";
        }

        private void DrawTubes(List<HostStatus> entries, HostStatus current)
        {
            if (_tubesOverlay == null) return;
            _tubesOverlay.Children.Clear();
            if (entries == null || entries.Count == 0) return;
            int n = entries.Count;
            double innerLeft = 24, innerW = 308;
            double colW = innerW / n;
            double tubeW = Math.Min(40, Math.Max(26, colW - 14));
            double tubeH = 60;
            for (int i = 0; i < n; i++) {
                var host = entries[i];
                bool active = host == current;
                byte st = State(host);
                Color barCol = st == 3 ? Color.FromRgb(217, 31, 55) :
                    st == 2 ? Color.FromRgb(234, 107, 23) :
                    st == 1 ? Color.FromRgb(42, 174, 91) : Color.FromRgb(138, 133, 126);
                double fillRatio = st == 1 ? 0.86 : st == 2 ? 0.60 : st == 3 ? 0.34 : 0.18;
                double cx = innerLeft + colW * (i + 0.5);
                double tx = Math.Round(cx - tubeW / 2.0);
                double ty = active ? 25 : 27;

                string metric = !host.Reachable ? "离线" : st == 3 ? "异常" :
                    host.ElapsedMs < 1000 ? host.ElapsedMs + " ms" : string.Format("{0:0.#} s", host.ElapsedMs / 1000.0);
                var mLbl = Text(metric, 9.5, active ? InkBrush() : MutedBrush(), active);
                mLbl.Width = colW; mLbl.TextAlignment = TextAlignment.Center;
                Place(_tubesOverlay, mLbl, innerLeft + colW * i, 9);

                // Fill-only translucent ghost card depth behind selected tube
                if (active) {
                    Place(_tubesOverlay, new Border {
                        Width = tubeW, Height = tubeH - 4, CornerRadius = new CornerRadius(10),
                        Background = new SolidColorBrush(Color.FromArgb(_isLightTheme ? (byte)42 : (byte)52, barCol.R, barCol.G, barCol.B))
                    }, tx + 4.5, ty + 2);
                }

                // Glass tube vessel
                var vessel = new Border {
                    Width = tubeW, Height = tubeH, CornerRadius = new CornerRadius(10),
                    Background = _isLightTheme ? new SolidColorBrush(Color.FromArgb(195, 255, 255, 255)) : new SolidColorBrush(Color.FromArgb(85, 0, 0, 0)),
                    BorderBrush = active ? BrandBlue : (_isLightTheme ? new SolidColorBrush(Color.FromArgb(26, 38, 34, 28)) : new SolidColorBrush(Color.FromArgb(28, 242, 239, 233))),
                    BorderThickness = new Thickness(active ? 1.25 : 0.65),
                    ClipToBounds = true
                };
                var inner = new Canvas { Width = tubeW - 2, Height = tubeH - 2 };
                // Subtle diagonal glass hatch
                byte hatchA = _isLightTheme ? (byte)13 : (byte)16;
                var hatchCol = _isLightTheme ? Color.FromArgb(hatchA, 38, 34, 28) : Color.FromArgb(hatchA, 255, 255, 255);
                for (double hx = -tubeH; hx < tubeW + tubeH; hx += 7) {
                    inner.Children.Add(new Line { X1 = hx, Y1 = tubeH, X2 = hx + tubeH, Y2 = 0, Stroke = new SolidColorBrush(hatchCol), StrokeThickness = 0.7 });
                }
                // Liquid fill with smooth Cindy sine-wave meniscus crest (1:1 parity with macOS & Linux)
                double fillH = Math.Max(9, (tubeH - 6) * fillRatio);
                double topY = (tubeH - 3) - fillH;
                double leftX = 2.0, rightX = tubeW - 4.0, spanW = rightX - leftX;
                double amp = active ? 2.1 : 1.3;
                var waveGeo = new StreamGeometry();
                var crestPts = new PointCollection();
                using (var gc = waveGeo.Open()) {
                    gc.BeginFigure(new Point(leftX, tubeH - 2), true, true);
                    int segs = 14;
                    for (int s = 0; s <= segs; s++) {
                        double u = (double)s / segs;
                        double wx = leftX + u * spanW;
                        double wy = topY + amp * Math.Sin(u * Math.PI * 2.0 + i * 1.15);
                        var wp = new Point(wx, wy);
                        gc.LineTo(wp, true, false);
                        crestPts.Add(wp);
                    }
                    gc.LineTo(new Point(rightX, tubeH - 2), true, false);
                }
                waveGeo.Freeze();
                inner.Children.Add(new WpfPath {
                    Data = waveGeo,
                    Fill = new LinearGradientBrush(
                        Color.FromArgb(active ? (byte)238 : (byte)195, barCol.R, barCol.G, barCol.B),
                        Color.FromArgb(active ? (byte)178 : (byte)122, barCol.R, barCol.G, barCol.B), 90)
                });
                inner.Children.Add(new Polyline {
                    Points = crestPts,
                    Stroke = new SolidColorBrush(Color.FromArgb(_isLightTheme ? (byte)175 : (byte)118, 255, 255, 255)),
                    StrokeThickness = 1.05
                });
                vessel.Child = inner;
                Place(_tubesOverlay, vessel, tx, ty);

                var nameLbl = Text(host.Name, 10, active ? InkBrush() : MutedBrush(), active);
                nameLbl.Width = colW; nameLbl.TextAlignment = TextAlignment.Center;
                Place(_tubesOverlay, nameLbl, innerLeft + colW * i, 92);
            }
        }

        private void DrawRows(List<HostStatus> entries, HostStatus current)
        {
            _coast.SetCoast(entries.Select(State).ToArray(), entries.IndexOf(current), Accent[_headerActor]);
            DrawTubes(entries, current);
            if (_drawnReport == _snapshot && _drawnLight == _isLightTheme && _hostsPanel.Children.Count == entries.Count) return;
            _hostsPanel.Children.Clear();
            _drawnReport = _snapshot;
            _drawnLight = _isLightTheme;
            int width = entries.Count > 4 ? 304 : 324;
            var tileBg = _isLightTheme ? new SolidColorBrush(Color.FromArgb(158, 255, 255, 255)) : new SolidColorBrush(Color.FromArgb(15, 242, 239, 233));
            var tileSel = _isLightTheme ? new SolidColorBrush(Color.FromArgb(236, 255, 255, 255)) : new SolidColorBrush(Color.FromArgb(28, 242, 239, 233));
            var tileBorder = _isLightTheme ? new SolidColorBrush(Color.FromArgb(24, 38, 34, 28)) : new SolidColorBrush(Color.FromArgb(24, 242, 239, 233));
            var selBorder = new SolidColorBrush(Color.FromArgb(155, 65, 124, 221));
            var faultBorder = new SolidColorBrush(Color.FromArgb(165, 217, 31, 55));
            var chipBg = _isLightTheme ? new SolidColorBrush(Color.FromArgb(16, 38, 34, 28)) : new SolidColorBrush(Color.FromArgb(22, 242, 239, 233));

            foreach (var host in entries) {
                bool selected = host == current;
                byte value = State(host);
                string state = new[] { "未配置", "正常", "留意", "故障", "离线" }[value];
                string access = host.Local ? "本机" : host.Access == "paired" ? "已配对" : host.Access == "changed" ? "待核对" : "只读";
                string delay = !host.Reachable ? "—" : host.ElapsedMs < 1000 ? host.ElapsedMs + " ms" :
                    string.Format("{0:0.##} s", host.ElapsedMs / 1000.0);
                Brush signal = value == 3 ? AlertBrush() : value == 2 ? WarnBrush() : value == 1 ? PassBrush() : MutedBrush();
                Color sigCol = ((SolidColorBrush)signal).Color;
                var row = new Canvas { Width = width, Height = 40, IsHitTestVisible = false };
                Place(row, new Border {
                    Width = width, Height = 38, CornerRadius = new CornerRadius(12),
                    Background = selected ? tileSel : tileBg,
                    BorderBrush = selected ? (value == 3 ? faultBorder : selBorder) : tileBorder,
                    BorderThickness = new Thickness(selected ? 1.0 : 0.6)
                }, 0, 1);
                var well = new Border {
                    Width = 25, Height = 25, CornerRadius = new CornerRadius(8),
                    Background = tileBg, BorderBrush = tileBorder, BorderThickness = new Thickness(0.6),
                    Child = Glyph(DeviceIcon(host), signal, 12)
                };
                Place(row, well, 8, 7.5);
                Place(row, new Ellipse { Width = 6, Height = 6, Fill = signal, Stroke = _isLightTheme ? PureWhite : Dye(0x232220), StrokeThickness = 1 }, 28, 27);
                var name = Place(row, Text(host.Name, 12.5, InkBrush(), selected), 40, 10);
                name.MaxWidth = width - 208;
                name.Measure(new Size(double.PositiveInfinity, 30));
                var rolePill = new Border {
                    CornerRadius = new CornerRadius(7), Background = chipBg, Padding = new Thickness(5, 1, 5, 1),
                    Child = Text(access, 9.5, MutedBrush())
                };
                Place(row, rolePill, 46 + name.DesiredSize.Width, 11.5);
                var elapsed = Place(row, Text(delay, 10.5, MutedBrush()), width - 122, 11.5);
                elapsed.Width = 58; elapsed.TextAlignment = TextAlignment.Right;
                var statePill = new Border {
                    CornerRadius = new CornerRadius(8),
                    Background = new SolidColorBrush(Color.FromArgb(_isLightTheme ? (byte)28 : (byte)42, sigCol.R, sigCol.G, sigCol.B)),
                    Padding = new Thickness(6, 1.5, 6, 1.5),
                    Child = Text(state, 10.5, signal, true)
                };
                Place(row, statePill, width - 48, 9.5);
                var key = new TideKey(host.Name + " · " + access + " · " + state, width, 43, delegate { SelectDevice(host.Id); }) {
                    Content = row, ToolTip = host.Name + " · " + Platform(host) + " · " + state + " · " + delay
                };
                _hostsPanel.Children.Add(key);
            }
        }

        private void DrawHistory()
        {
            _trend.Children.Clear();
            var line = new Polyline { Stroke = BrandBlue, StrokeThickness = 1.35 };
            var area = new Polygon();
            var list = new StackPanel();
            int totalPts = _readings.Count;
            double denom = Math.Max(1, totalPts - 1);
            for (int i = 0; i < totalPts; i++) {
                var sample = _readings[i];
                int n = Math.Max(0, sample.OkCount - sample.Warnings);
                double py = 17 - 13.0 * n / Math.Max(1, sample.Total);
                if (totalPts == 1) {
                    line.Points.Add(new Point(4.0, py));
                    line.Points.Add(new Point(104.0, py));
                } else {
                    double px = 104.0 - i * 100.0 / denom;
                    line.Points.Insert(0, new Point(px, py));
                }
                var t = Text(string.Format("{0}    {1} / {2} 台通过    ·    {3:0.##} 秒",
                    i == 0 ? "本次检查" : "前 " + i + " 次", n, sample.Total, sample.ElapsedMs / 1000.0), 11.5, MutedBrush());
                t.Margin = new Thickness(0, 4, 0, 5);
                list.Children.Add(t);
            }
            if (line.Points.Count > 1) {
                area.Points.Add(new Point(line.Points.First().X, 17));
                foreach (var p in line.Points) area.Points.Add(p);
                area.Points.Add(new Point(line.Points.Last().X, 17));
                area.Fill = new LinearGradientBrush(Color.FromArgb(68, 65, 124, 221), Color.FromArgb(6, 65, 124, 221), 90);
                _trend.Children.Add(area);
            }
            _trend.Children.Add(new Line {
                X1 = 1, Y1 = 17, X2 = 105, Y2 = 17, Stroke = LowBrush(),
                StrokeThickness = .7, StrokeDashArray = new DoubleCollection { 1, 3 }
            });
            _trend.Children.Add(line);
            if (line.Points.Count > 0) Place(_trend, new Ellipse { Width = 4.2, Height = 4.2, Fill = BrandBlue }, 101.9, line.Points.Last().Y - 2.1);
            _logPane.Content = list;
        }

        private void UpdateTide()
        {
            if (_panel == null) return;
            if (_showSettings) {
                if (_settingsPane.Visibility == Visibility.Visible) {
                    if (_actionNotice != null) {
                        _setupNotice.Text = _actionNotice;
                        _setupNotice.Foreground = _actionIsError ? AlertBrush() : MutedBrush();
                    }
                    RebuildSetupPanel();
                }
                return;
            }
            // Cindy 4-layer warm frosted backdrop (Dark #232220 / Light #F2F2ED + #EA6B17 warm top-left glow)
            if (_isLightTheme) {
                _panel.Background = new RadialGradientBrush(Color.FromRgb(245, 238, 229), Color.FromRgb(236, 234, 228)) {
                    Center = new Point(.04, .02), GradientOrigin = new Point(0, 0), RadiusX = .95, RadiusY = .78
                };
                _panel.BorderBrush = new SolidColorBrush(Color.FromArgb(220, 255, 255, 255));
                _coastCard.Background = new SolidColorBrush(Color.FromArgb(145, 255, 255, 255));
                _coastCard.BorderBrush = new SolidColorBrush(Color.FromArgb(24, 38, 34, 28));
                _footerRule.Background = new SolidColorBrush(Color.FromArgb(24, 38, 34, 28));
            } else {
                _panel.Background = new RadialGradientBrush(Color.FromRgb(49, 41, 36), Color.FromRgb(35, 34, 32)) {
                    Center = new Point(.04, .02), GradientOrigin = new Point(0, 0), RadiusX = .95, RadiusY = .78
                };
                _panel.BorderBrush = new SolidColorBrush(Color.FromArgb(30, 242, 239, 233));
                _coastCard.Background = new SolidColorBrush(Color.FromArgb(14, 242, 239, 233));
                _coastCard.BorderBrush = new SolidColorBrush(Color.FromArgb(24, 242, 239, 233));
                _footerRule.Background = new SolidColorBrush(Color.FromArgb(24, 242, 239, 233));
            }
            _brandText.Foreground = InkBrush();
            _islandCrown.Background = _isLightTheme ? new SolidColorBrush(Color.FromArgb(36, 38, 34, 28)) : new SolidColorBrush(Color.FromArgb(46, 242, 239, 233));
            _brandDot.Fill = CurrentMood() == "alert" ? AlertBrush() : CurrentMood() == "warn" ? WarnBrush() : PassBrush();
            _heroRatio.Foreground = InkBrush();
            _stamp.Foreground = MutedBrush();
            _devicesTitle.Foreground = MutedBrush();
            _caption.Foreground = InkBrush();
            _choice.Foreground = InkBrush();
            _system.Foreground = InkBrush();
            _lookButton.Foreground = MutedBrush();
            _returnButton.Foreground = MutedBrush();
            _cancelButton.Foreground = MutedBrush();
            _themeToggleButton.Foreground = MutedBrush();
            _themeToggleButton.Content = _isLightTheme ? "切暖炭" : "切暖纸";
            _headerThemeBtn.Content = Glyph(_isLightTheme ? "M12,3 A9,9 0 1 0 21,12 A7,7 0 1 1 12,3" : "M12,7 A5,5 0 1 0 12,17 A5,5 0 1 0 12,7 M12,2 V4 M12,20 V22 M4.9,4.9 L6.3,6.3 M17.7,17.7 L19.1,19.1 M2,12 H4 M20,12 H22 M4.9,19.1 L6.3,17.7 M17.7,6.3 L19.1,4.9", MutedBrush(), 12.5);
            _settingsButton.Content = Legend("M2,7 H10 M14,7 H22 M2,17 H5 M11,17 H22 M10,7 A2.7,2.7 0 1 0 15.4,7 A2.7,2.7 0 1 0 10,7 M5,17 A2.7,2.7 0 1 0 10.4,17 A2.7,2.7 0 1 0 5,17", "设置", MutedBrush());
            _historyButton.Content = Legend("M3,5 V11 H9 M4,11 A9,9 0 1 1 5,18 M12,7 V13 L16,15", "记录", MutedBrush());
            _minButton.Content = Glyph("M6,15 L12,9 L18,15", MutedBrush(), 12);
            _addButton.Content = Glyph("M4,12 H20 M12,4 V20", MutedBrush(), 13);

            _avatarKey.ToolTip = Actors[_headerActor] + " · 外观";
            var entries = _snapshot == null ? new List<HostStatus>() : _snapshot.Hosts;
            var active = entries.FirstOrDefault(h => h.Id == _selected) ?? entries.FirstOrDefault();
            bool complete = _snapshot != null && _snapshot.Pending == 0 && _snapshot.Total > 0;
            int passed = complete ? Math.Max(0, _snapshot.OkCount - _snapshot.Warnings) : 0;
            bool alert = complete && passed < _snapshot.Total;
            bool busy = _repair != null;
            bool waiting = _repairPhase == RepairPhase.Ready;
            bool fix = CanRepair() && entries.Any(h => h.Repairable);
            if (complete) {
                _heroRatio.Text = passed + "/" + _snapshot.Total;
                _heroRatio.Visibility = Visibility.Visible;
                Canvas.SetLeft(_headline, _snapshot.Total >= 10 ? 82 : 68);
                _headline.FontSize = 13.5;
                _headline.Foreground = alert ? AlertBrush() : PassBrush();
                _headline.Text = alert ? (_snapshot.Total - passed) + " 台需处理" : "全部正常";
            } else {
                _heroRatio.Text = "";
                _heroRatio.Visibility = Visibility.Collapsed;
                Canvas.SetLeft(_headline, 18);
                _headline.FontSize = 21;
                _headline.Foreground = InkBrush();
                _headline.Text = _isRefreshing ? (_connecting ? "正在连接" : "正在检查") : "检查未完成";
            }
            _stamp.Text = complete ? _snapshot.Total + " 台已登记 · " + _lastSuccess.ToString("HH:mm") + " 更新" :
                _snapshot != null ? _snapshot.Hosts.Count + " 台已返回" : _isRefreshing ? "正在读取本机状态…" : "请重新连接";
            _coast.ToolTip = complete ? string.Format("{0} / {1} 台检查通过 · 点选设备", passed, _snapshot.Total) : _stamp.Text;
            AutomationProperties.SetName(_coast, _coast.ToolTip.ToString());
            _coast.IsEnabled = !busy && entries.Count > 0;
            _settingsButton.IsEnabled = _avatarKey.IsEnabled = _lookButton.IsEnabled = _addButton.IsEnabled = _headerThemeBtn.IsEnabled = !busy;
            _linkButton.IsEnabled = !busy && !_isRefreshing;
            _fixButton.IsEnabled = fix;

            bool lead = _linkButton.IsEnabled && !fix;
            uint ctaBg = _isLightTheme ? 0x1f1e1cu : 0xf2efe9u;
            Brush ctaFg = _isLightTheme ? PureWhite : Ink;
            _linkButton.SetSurface(lead ? 1 : 2, lead ? ctaBg : (_isLightTheme ? 0x26221cu : 0xf2efe9u));
            _linkButton.Content = Legend("M9,7 H6 A5,5 0 0 0 6,17 H10 M14,7 H18 A5,5 0 0 1 18,17 H14 M8,12 H16",
                _connecting ? "连接中" : "一键连接", lead ? ctaFg : _linkButton.IsEnabled ? InkBrush() : MutedBrush(), true);

            _fixBackdrop.Visibility = fix ? Visibility.Collapsed : Visibility.Visible;
            _fixBackdrop.Background = _isLightTheme ? new SolidColorBrush(Color.FromArgb(16, 38, 34, 28)) : new SolidColorBrush(Color.FromArgb(20, 242, 239, 233));
            _fixBackdrop.BorderBrush = _isLightTheme ? new SolidColorBrush(Color.FromArgb(24, 38, 34, 28)) : new SolidColorBrush(Color.FromArgb(26, 242, 239, 233));
            _fixButton.SetSurface(fix ? 1 : 2, fix ? ctaBg : (_isLightTheme ? 0x26221cu : 0xf2efe9u));
            _fixButton.Content = Legend("M9,6 L15,12 9,18", "一键修复", fix ? ctaFg : MutedBrush(), fix, true, fix ? Crimson : MutedBrush());
            _fixButton.ToolTip = fix ? "核对故障设备与操作" : alert ? "只读、离线或需要手动处理的设备不能自动修复" : "当前无需修复";

            DrawRows(entries, active);
            _system.Text = active == null ? "本机" : active.Name + " · " + Platform(active);
            string note = active == null ? (_isRefreshing ? "正在读取本机状态…" : "检查未完成，请重新连接。") :
                !active.Reachable ? "未连接，请检查设备状态" :
                active.LocalState == "unconfigured" ? "请在设置中完成本机配置" :
                active.Ok && active.Status != "warn" ? "检查通过，无需修复" :
                !string.IsNullOrEmpty(active.Note) ? active.Note : "请核对本机状态";
            if (!complete && !_isRefreshing) note = _lastUpdatedText;
            _dockNote.Text = _repairOutcome ?? _actionNotice ?? _petBubble ?? note;
            _dockNote.ToolTip = _dockNote.Text;
            _dockNote.Foreground = active != null && !active.Ok ? AlertBrush() : MutedBrush();
            _trend.Visibility = _showHistory ? Visibility.Visible : Visibility.Collapsed;
            if (_showHistory) DrawHistory();
            if (_showLooks) {
                uint pickSel = _isLightTheme ? 0xdedbd4u : 0x353432u;
                for (int i = 0; i < _looks.Children.Count; i++)
                    ((TideKey)_looks.Children[i]).SetSurface(i == _headerActor ? 3 : 2, i == _headerActor ? pickSel : (_isLightTheme ? 0x26221cu : 0xf2efe9u));
            }
            bool open = _showHistory || _showLooks || busy;
            _deviceView.Visibility = open ? Visibility.Collapsed : Visibility.Visible;
            _detail.Visibility = open ? Visibility.Visible : Visibility.Collapsed;
            _caption.Text = busy ? (waiting ? "确认修复" : "修复设备") : _showLooks ? "外观" : "最近检查";
            _themeToggleButton.Visibility = _showLooks ? Visibility.Visible : Visibility.Collapsed;
            _returnButton.Visibility = busy ? Visibility.Collapsed : Visibility.Visible;
            _looks.Visibility = _showLooks ? Visibility.Visible : Visibility.Collapsed;
            _logPane.Visibility = _showHistory ? Visibility.Visible : Visibility.Collapsed;
            _confirmButton.Visibility = waiting ? Visibility.Visible : Visibility.Collapsed;
            _cancelButton.Visibility = busy && _repairPhase != RepairPhase.Sent ? Visibility.Visible : Visibility.Collapsed;
            _choice.Visibility = busy ? Visibility.Visible : Visibility.Collapsed;
            if (busy) {
                var description = waiting ? (_target.Action == "start" ? "启动已停止的代理服务，然后复查。" : "恢复上次的网络与浏览器设置，然后复查。") :
                    _repairPhase == RepairPhase.Checking ? "正在核对故障…" : "正在执行并复查…";
                _choice.Text = _target.Name + " · " + description;
                _dockNote.Text = _choice.Text;
            }
        }
    }
}
