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
    <Border Background='{TemplateBinding Background}' CornerRadius='6'/>
    <ContentPresenter VerticalAlignment='Center' HorizontalAlignment='Center' RecognizesAccessKey='False'/>
    <Border Name='focus' CornerRadius='6' BorderThickness='1.25' IsHitTestVisible='False'/>
  </Grid>
  <ControlTemplate.Triggers>
    <Trigger Property='IsKeyboardFocused' Value='True'>
      <Setter TargetName='focus' Property='BorderBrush' Value='#BFE7DF'/>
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
            Foreground = new SolidColorBrush(Color.FromRgb(182, 179, 174));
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
            PreviewKeyDown += (sender,e) => {
                if (e.Key == Key.Enter || e.Key == Key.Space) { force = light = 1; Animate(); }
            };
            PreviewKeyUp += delegate { Rest(); };
            LostKeyboardFocus += delegate { Rest(); };
            IsEnabledChanged += delegate { Rest(); };
            IsVisibleChanged += delegate { if (!IsVisible) Rest(); };
            Unloaded += delegate { clock.Stop(); };
            SetSurface(2, 0xffffff);
        }

        private static float Unit(double v) { return (float)Math.Max(-1, Math.Min(1,v)); }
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
            if (Math.Abs(goal-a)<.004f) { a = goal; return false; }
            a += (goal-a)*speed;
            return true;
        }

        private void Tick()
        {
            bool more = Step(ref x,aimX,.24f) | Step(ref y,aimY,.24f) | Step(ref z,force,.49f)
                      | Step(ref hover,light,.29f);
            Draw();
            if (!more) clock.Stop();
        }

        private void Draw()
        {
            if (kind < 0) return;
            travel.Y = z*.82;
            if ((kind == 2 || kind == 4) && hover == 0 && z == 0) {
                Background = Brushes.Transparent;
                return;
            }
            int pad = kind == Coast ? 0 : 4;
            int w = ((int)Width+2*pad)*Scale, h = ((int)Height+2*pad)*Scale;
            if (available) {
                try {
                    if (frame == null || frame.PixelWidth != w || frame.PixelHeight != h) {
                        pixels = new byte[w*h*4];
                        frame = new WriteableBitmap(w,h,96,96,PixelFormats.Bgra32,null);
                        material = new ImageBrush(frame) {
                            ViewboxUnits = BrushMappingMode.Absolute,
                            Viewbox = new Rect(pad*Scale,pad*Scale,Width*Scale,Height*Scale),
                            Stretch = Stretch.Fill
                        };
                    }
                    int drawn = kind == Coast ?
                        ward_coast(pixels,pixels.Length,w,h,lights,lights.Length,active,color,x,y,z,1) :
                        ward_surface(pixels,pixels.Length,w,h,Scale,kind,color,x,y,z,1,hover,1);
                    if (drawn == pixels.Length) {
                        frame.WritePixels(new Int32Rect(0,0,w,h),pixels,w*4,0);
                        Background = material;
                        return;
                    }
                }
                catch (DllNotFoundException) { available = false; }
                catch (BadImageFormatException) { available = false; }
                catch (EntryPointNotFoundException) { available = false; }
            }
            var ink = Color.FromRgb((byte)(color>>16),(byte)(color>>8),(byte)color);
            Background = kind == Coast ? Brushes.Transparent : kind == 1 || kind == 3 ? new SolidColorBrush(ink) :
                new SolidColorBrush(Color.FromArgb(30,255,255,255));
        }
    }

    public partial class WardWindow
    {
        private static readonly Brush Paper=Dye(0xf0efeb), Muted=Dye(0xb9bfbb), Low=Dye(0xa2aba6);
        private static readonly Brush Mint=Dye(0x96decc), Amber=Dye(0xffa078), Ink=Dye(0x182821);
        private static readonly uint[] Accent={0x87c8d2,0x9ddacc,0x9ec8ef,0xecd09e,0xcbbee9};
        private static SolidColorBrush Dye(uint n) {
            return new SolidColorBrush(Color.FromRgb((byte)(n>>16),(byte)(n>>8),(byte)n));
        }
        private readonly List<FleetSnapshot> _readings = new List<FleetSnapshot>();
        private string _selected;
        private bool _showHistory;
        private Canvas _sheet, _deviceView, _detail, _trend;
        private StackPanel _hostsPanel, _looks;
        private ScrollViewer _settingsPane, _logPane, _rows;
        private TextBlock _stamp, _headline, _system, _dockNote, _caption, _choice, _setupNotice;
        private TideKey _linkButton, _fixButton, _lookButton, _settingsButton, _addButton, _historyButton;
        private TideKey _confirmButton, _cancelButton, _returnButton, _coast, _avatarKey;
        private FleetSnapshot _drawnReport;
        private Border _panel;

        private static T Place<T>(Canvas parent, T item, double x, double y) where T : UIElement
        {
            Canvas.SetLeft(item,x); Canvas.SetTop(item,y);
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
            return new WpfPath { Data = Geometry.Parse(path), Stroke = color, StrokeThickness = 1.25,
                StrokeStartLineCap = PenLineCap.Round, StrokeEndLineCap = PenLineCap.Round,
                StrokeLineJoin = PenLineJoin.Round, Stretch = Stretch.Uniform, Width = size, Height = size,
                IsHitTestVisible = false };
        }

        private static TideKey IconKey(string title, string path, Action clicked)
        {
            var key = NativeKey(title,28,28,clicked);
            key.ToolTip = title;
            key.Content = Glyph(path,Muted,14);
            key.SetSurface(4,0xffffff);
            return key;
        }

        private static StackPanel Legend(string path,string label,Brush ink,bool bold=false,bool trailing=false)
        {
            var row=new StackPanel { Orientation=Orientation.Horizontal,IsHitTestVisible=false };
            var icon=Glyph(path,ink,12);
            icon.Margin=new Thickness(trailing?8:0,0,trailing?0:6,0);
            if (!trailing) row.Children.Add(icon);
            row.Children.Add(Text(label,12.5,ink,bold));
            if (trailing) row.Children.Add(icon);
            return row;
        }

        private void BuildTide()
        {
            _drawnReport=null;
            _sheet=new Canvas { Width=CardWidth, Height=CardHeight };
            var body=new Grid();
            body.Children.Add(_sheet);
            body.Children.Add(BuildInside());
            _panel=new Border { Width=CardWidth, Height=CardHeight, CornerRadius=new CornerRadius(18),
                Child=body };
            System.Windows.Documents.TextElement.SetFontFamily(body,new FontFamily("Segoe UI, Microsoft YaHei UI"));
            _rootGrid.Children.Add(new Viewbox { Child=_panel, Stretch=Stretch.Uniform });
            var header=Place(_sheet,new Border { Width=CardWidth,Height=55,Cursor=Cursors.SizeAll,
                Background=Brushes.Transparent },0,0);
            header.MouseLeftButtonDown+=OnDragHandleMouseDown;
            _headerMascotCanvas=new Canvas { Width=22, Height=22 };
            _avatarKey=Place(_sheet,new TideKey("更换左上角角色",28,30,ToggleLooks)
                { Content=_headerMascotCanvas },14,14);
            Place(_sheet,Text(Program.Preview?"巡线台 · 试用":"巡线台",14,Paper,true),48,19);
            _lookButton=Place(_sheet,NativeKey("外观",46,30,ToggleLooks),201,14);
            _settingsButton=Place(_sheet,NativeKey("设置",62,30,delegate {OpenInside("overview");}),250,14);
            _settingsButton.Content=Legend("M2,7 H10 M14,7 H22 M2,17 H5 M11,17 H22 M10,7 A2.7,2.7 0 1 0 15.4,7 A2.7,2.7 0 1 0 10,7 M5,17 A2.7,2.7 0 1 0 10.4,17 A2.7,2.7 0 1 0 5,17","设置",Muted);
            Place(_sheet,IconKey("收起为猫猫","M3,12 H19",ToggleMode),316,15);
            _headline=Place(_sheet,Text("",25,Paper,true),19,62);
            _headline.Width=211;
            _stamp=Place(_sheet,Text("",11.5,Muted),19,101);
            _stamp.Width=216;
            _linkButton=Place(_sheet,NativeKey("一键连接",100,33,ConnectNow),238,74);
            RegisterRefreshControl(_linkButton);
            AutomationProperties.SetName(_linkButton,"一键连接");
            _linkButton.ToolTip="连接并检查已登记的设备";
            _coast=Place(_sheet,new TideKey("选择设备",CardWidth,116,PickLight),0,125);
            _deviceView=Place(_sheet,new Canvas { Width=CardWidth,Height=213 },0,243);
            Place(_deviceView,Text("我的设备",13,Paper,true),19,6);
            _historyButton=Place(_deviceView,NativeKey("记录",60,30,delegate {
                _showHistory=true; UpdateUI();
            }),253,0);
            _historyButton.Content=Legend("M3,5 V11 H9 M4,11 A9,9 0 1 1 5,18 M12,7 V13 L16,15","记录",Muted);
            _addButton=Place(_deviceView,IconKey("添加设备或配对","M4,12 H20 M12,4 V20",
                delegate { OpenInside("fleet"); }),316,1);
            _hostsPanel=new StackPanel();
            _rows=Place(_deviceView,new ScrollViewer {Content=_hostsPanel,Width=324,Height=172,
                HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled,
                VerticalScrollBarVisibility=ScrollBarVisibility.Auto},16,36);

            _detail=Place(_sheet,new Canvas { Width=CardWidth,Height=210 },0,243);
            _caption=Place(_detail,Text("",13,Paper,true),19,6);
            _returnButton=Place(_detail,NativeKey("返回",44,28,CloseDrawer),296,0);
            _looks=Place(_detail,new StackPanel { Orientation=Orientation.Horizontal },16,58);
            for (int i=0;i<Actors.Length;i++) {
                int n=i;
                var contents=new StackPanel { IsHitTestVisible=false, HorizontalAlignment=HorizontalAlignment.Center };
                contents.Children.Add(new WpfImage { Source=_poses[n*16+4], Width=42, Height=42 });
                var label=Text(Actors[n],10.5,Muted);
                label.Margin=new Thickness(0,8,0,0);
                contents.Children.Add(label);
                var key=new TideKey(Actors[n],64,88,delegate {
                    _headerActor=n; SavePrefs(); CloseDrawer();
                }) {Content=contents,ToolTip=Actors[n]};
                _looks.Children.Add(key);
            }
            _logPane=Place(_detail,new ScrollViewer {Width=318,Height=160,VerticalScrollBarVisibility=ScrollBarVisibility.Auto},19,37);
            _trend=Place(_detail,new Canvas { Width=107,Height=20 },130,5);
            _choice=Place(_detail,Text("",14,Paper),20,57);
            _choice.TextWrapping=TextWrapping.Wrap;
            _choice.Width=314; _choice.MaxHeight=74;
            _cancelButton=Place(_detail,NativeKey("取消",64,34,delegate {CancelRepair();UpdateUI();}),165,146);
            _confirmButton=Place(_detail,NativeKey("确认修复",101,34,ConfirmRepair),236,146);
            _confirmButton.SetSurface(3,0xffc4a6);
            _confirmButton.Foreground=Ink;
            _confirmButton.FontWeight=FontWeights.SemiBold;

            Place(_sheet,new Border { Height=1,Width=322,Background=Dye(0x333735) },17,458);
            _system=Place(_sheet,Text("",13,Paper,true),19,474); _system.Width=205;
            _dockNote=Place(_sheet,Text("",11.5,Muted),19,497);
            _dockNote.Width=207;
            _fixButton=Place(_sheet,NativeKey("一键修复",104,34,RepairOne),234,477);
            _setupPanel=new StackPanel();
            var setup=new StackPanel();
            _setupNotice=Text("",12,Muted);
            _setupNotice.TextWrapping=TextWrapping.Wrap;
            _setupNotice.Margin=new Thickness(9,10,9,12);
            setup.Children.Add(_setupNotice);
            setup.Children.Add(_setupPanel);
            _settingsPane=new ScrollViewer {Content=setup,Width=323,Visibility=Visibility.Collapsed,
                HorizontalScrollBarVisibility=ScrollBarVisibility.Disabled,VerticalScrollBarVisibility=ScrollBarVisibility.Auto};
            _slot.Children.Add(_settingsPane);
        }

        private void CloseDrawer()
        {
            _showSettings=_showHistory=_showLooks=false;
            _actionNotice=null;
            UpdateUI();
        }

        private void ToggleLooks()
        {
            if (_repair!=null) return;
            _showHistory=_showSettings=false;
            _showLooks=!_showLooks;
            UpdateUI();
        }

        private void ConnectNow()
        {
            if (_repair!=null || _isRefreshing) return;
            _showSettings=_showHistory=_showLooks=false;
            _actionNotice=_repairOutcome=null;
            _connecting=true;
            TriggerRefresh();
        }

        private void RepairOne()
        {
            if (!CanRepair()) return;
            var candidates=_snapshot.Hosts.Where(h => h.Repairable).ToList();
            _showHistory=_showSettings=_showLooks=false;
            _actionNotice=_repairOutcome=null;
            var selected=candidates.Count==1?candidates[0]:candidates.FirstOrDefault(h=>h.Id==_selected);
            if(selected==null) {
                _repairOutcome="请先点选需要修复的设备。";
                UpdateUI();
            } else {
                _selected=selected.Id;
                StartRepair(selected);
            }
        }

        private void RecordReading(FleetSnapshot report)
        {
            if (report.Hosts.Count==0) return;
            var prior=_readings.FirstOrDefault();
            _readings.Insert(0,report);
            if (_readings.Count>18) _readings.RemoveAt(18);
            var fault=report.Hosts.FirstOrDefault(h=>h.Repairable) ?? report.Hosts.FirstOrDefault(h=>!h.Ok);
            var previous=report.Hosts.FirstOrDefault(h=>h.Id==_selected);
            bool newFault=fault!=null && (prior==null || !prior.Hosts.Any(h=>h.Id==fault.Id && !h.Ok));
            if (previous==null || (newFault && previous.Ok))
                _selected=(fault ?? report.Hosts[0]).Id;
        }

        private void SelectDevice(string id)
        {
            if (_repair!=null || _showSettings) return;
            _selected=id;
            _repairOutcome=_actionNotice=null;
            _showHistory=_showLooks=false;
            _drawnReport=null;
            UpdateUI();
        }

        private void PickLight()
        {
            if (_snapshot==null || _snapshot.Hosts.Count==0 || _repair!=null) return;
            int count=_snapshot.Hosts.Count;
            int index=_coast.IsMouseOver ? (int)(Mouse.GetPosition(_coast).X*count/CardWidth) :
                (_snapshot.Hosts.FindIndex(h=>h.Id==_selected)+1)%count;
            if (index<0 || index>=count) return;
            SelectDevice(_snapshot.Hosts[index].Id);
            _rows.ScrollToVerticalOffset(Math.Max(0,index-2)*43);
        }

        private static string Platform(HostStatus host)
        {
            return host.Platform=="darwin" ? "Mac" : host.Platform=="linux" ? "Linux" :
                host.Platform=="win32" || host.Platform=="windows" ? "Windows" : "设备";
        }

        private static byte State(HostStatus h)
        {
            return (byte)(!h.Reachable?4:h.LocalState=="unconfigured"?0:!h.Ok?3:h.Status=="warn"?2:1);
        }

        private static string DeviceIcon(HostStatus host)
        {
            if (host.Platform=="linux") return "M3,3 H21 V10 H3Z M3,14 H21 V21 H3Z M6,6 H8 M6,17 H8";
            if (!host.Local) return "M4,4 H20 V16 H4Z M4,16 L1,20 H23 L20,16";
            return "M2,3 H22 V16 H2Z M12,16 V21 M7,21 H17";
        }

        private void DrawRows(List<HostStatus> entries, HostStatus current)
        {
            _coast.SetCoast(entries.Select(State).ToArray(), entries.IndexOf(current), Accent[_headerActor]);
            if (_drawnReport==_snapshot && _hostsPanel.Children.Count==entries.Count) return;
            _hostsPanel.Children.Clear();
            _drawnReport=_snapshot;
            int width=entries.Count>4?304:324;
            foreach (var host in entries) {
                bool selected=host==current;
                byte value=State(host);
                string state=new[]{"未配置","正常","留意","故障","离线"}[value];
                string access=host.Local?"本机":host.Access=="paired"?"已配对":host.Access=="changed"?"待核对":"只读";
                string delay=!host.Reachable?"—":host.ElapsedMs<1000?host.ElapsedMs+" ms":
                    string.Format("{0:0.##} s",host.ElapsedMs/1000.0);
                Brush signal=value==3?Amber:value==2?Dye(0xe6bc7e):selected&&value==1?Mint:Muted;
                var row=new Canvas { Width=width, Height=41, IsHitTestVisible=false };
                if (selected) Place(row,new Border { Width=width, Height=41, CornerRadius=new CornerRadius(9),
                    Background=new SolidColorBrush(value==3?Color.FromArgb(17,255,157,114):Color.FromArgb(13,177,223,210)) },0,0);
                Place(row,Glyph(DeviceIcon(host),signal,14),10,14);
                var name=Place(row,Text(host.Name,13,Paper,selected),35,11);
                name.MaxWidth=width-199;
                name.Measure(new Size(double.PositiveInfinity,30));
                Place(row,Text(access,10.5,Low),44+name.DesiredSize.Width,13);
                var elapsed=Place(row,Text(delay,11.5,Muted),width-123,12);
                elapsed.Width=62; elapsed.TextAlignment=TextAlignment.Right;
                Place(row,Text(state,12.5,signal,selected),width-38,11);
                var key=new TideKey(host.Name+" · "+access+" · "+state,width,43,delegate { SelectDevice(host.Id); }) {
                    Content=row,ToolTip=host.Name+" · "+Platform(host)+" · "+state+" · "+delay
                };
                _hostsPanel.Children.Add(key);
            }
        }

        private void DrawHistory()
        {
            _trend.Children.Clear();
            var line=new Polyline {Stroke=Low,StrokeThickness=1.1};
            var list=new StackPanel();
            for(int i=0;i<_readings.Count;i++) {
                var sample=_readings[i];
                int n=Math.Max(0,sample.OkCount-sample.Warnings);
                line.Points.Insert(0,new Point(104-i*6,17-13.0*n/Math.Max(1,sample.Total)));
                {
                    var t=Text(string.Format("{0}    {1} / {2} 台通过    ·    {3:0.##} 秒",
                        i==0?"本次检查":"前 "+i+" 次",n,sample.Total,sample.ElapsedMs/1000.0),12,Muted);
                    t.Margin=new Thickness(0,4,0,5);
                    list.Children.Add(t);
                }
            }
            _trend.Children.Add(new Line { X1=1,Y1=17,X2=105,Y2=17,Stroke=Dye(0x77746f),
                StrokeThickness=.7,StrokeDashArray=new DoubleCollection{1,3} });
            _trend.Children.Add(line);
            if(line.Points.Count>0)Place(_trend,new Ellipse{Width=3,Height=3,Fill=Muted},102.5,line.Points.Last().Y-1.5);
            _logPane.Content=list;
        }

        private void UpdateTide()
        {
            if (_panel==null) return;
            if (_showSettings) {
                if (_settingsPane.Visibility==Visibility.Visible) {
                    if (_actionNotice!=null) {
                        _setupNotice.Text=_actionNotice;
                        _setupNotice.Foreground=_actionIsError?Amber:Muted;
                    }
                    RebuildSetupPanel();
                }
                return;
            }
            uint tint=new uint[]{0x273339,0x303230,0x2b323b,0x36312c,0x322e39}[_headerActor];
            _panel.Background=new RadialGradientBrush(Dye(tint).Color,Color.FromRgb(32,34,34)) {
                Center=new Point(.01,0), GradientOrigin=new Point(0,0), RadiusX=.97,RadiusY=.8
            };
            _avatarKey.ToolTip=Actors[_headerActor]+" · 外观";
            var entries=_snapshot==null?new List<HostStatus>():_snapshot.Hosts;
            var active=entries.FirstOrDefault(h=>h.Id==_selected) ?? entries.FirstOrDefault();
            bool complete=_snapshot!=null && _snapshot.Pending==0 && _snapshot.Total>0;
            int passed=complete?Math.Max(0,_snapshot.OkCount-_snapshot.Warnings):0;
            bool alert=complete && passed<_snapshot.Total;
            bool busy=_repair!=null;
            bool waiting=_repairPhase==RepairPhase.Ready;
            bool fix=CanRepair() && entries.Any(h=>h.Repairable);
            _headline.Text=_isRefreshing?(_connecting?"正在连接":"正在检查"):!complete?"检查未完成":
                alert?(_snapshot.Total-passed)+" 台需处理":"全部正常";
            _stamp.Text=complete?_snapshot.Total+" 台设备 · "+_lastSuccess.ToString("HH:mm")+" 更新":
                _snapshot!=null?_snapshot.Hosts.Count+" 台已返回":_isRefreshing?"正在读取本机状态…":"请重新连接";
            _coast.ToolTip=complete?string.Format("{0} / {1} 台检查通过 · 点选设备",passed,_snapshot.Total):_stamp.Text;
            AutomationProperties.SetName(_coast,_coast.ToolTip.ToString());
            _coast.IsEnabled=!busy && entries.Count>0;
            _settingsButton.IsEnabled=_avatarKey.IsEnabled=_lookButton.IsEnabled=_addButton.IsEnabled=!busy;
            _linkButton.IsEnabled=!busy && !_isRefreshing;
            _fixButton.IsEnabled=fix;
            bool lead=_linkButton.IsEnabled && !fix;
            _linkButton.SetSurface(lead?3:2,lead?Accent[_headerActor]:0xffffff);
            _linkButton.Content=Legend("M9,7 H6 A5,5 0 0 0 6,17 H10 M14,7 H18 A5,5 0 0 1 18,17 H14 M8,12 H16",
                _connecting?"连接中":"一键连接",lead?Ink:_linkButton.IsEnabled?Paper:Low,true);
            _fixButton.SetSurface(fix?3:2,fix?0xffc4a6u:0xffffffu);
            _fixButton.Content=Legend("M3,12 H21 M13,4 L21,12 13,20","一键修复",fix?Ink:Low,fix,true);
            _fixButton.ToolTip=fix?"核对故障设备与操作":alert?"只读、离线或需要手动处理的设备不能自动修复":"当前无需修复";
            DrawRows(entries,active);
            _system.Text=active==null?"本机":active.Name+" · "+Platform(active);
            string note=active==null?(_isRefreshing?"正在读取本机状态…":"检查未完成，请重新连接。"):
                !active.Reachable?"未连接，请检查设备状态":
                active.LocalState=="unconfigured"?"请在设置中完成本机配置":
                active.Ok && active.Status!="warn" ? "检查通过，无需修复":
                !string.IsNullOrEmpty(active.Note)?active.Note:"请核对本机状态";
            if (!complete && !_isRefreshing) note=_lastUpdatedText;
            _dockNote.Text=_repairOutcome ?? _actionNotice ?? _petBubble ?? note;
            _dockNote.ToolTip=_dockNote.Text;
            _dockNote.Foreground=active!=null && !active.Ok?Amber:Muted;
            _trend.Visibility=_showHistory?Visibility.Visible:Visibility.Collapsed;
            if (_showHistory) DrawHistory();
            if (_showLooks)
                for (int i=0;i<_looks.Children.Count;i++)
                    ((TideKey)_looks.Children[i]).SetSurface(i==_headerActor?3:2,i==_headerActor?0x343b38u:0xffffffu);
            bool open=_showHistory || _showLooks || busy;
            _deviceView.Visibility=open?Visibility.Collapsed:Visibility.Visible;
            _detail.Visibility=open?Visibility.Visible:Visibility.Collapsed;
            _caption.Text=busy?(waiting?"确认修复":"修复设备"):_showLooks?"外观":"最近检查";
            _returnButton.Visibility=busy?Visibility.Collapsed:Visibility.Visible;
            _looks.Visibility=_showLooks?Visibility.Visible:Visibility.Collapsed;
            _logPane.Visibility=_showHistory?Visibility.Visible:Visibility.Collapsed;
            _confirmButton.Visibility=waiting?Visibility.Visible:Visibility.Collapsed;
            _cancelButton.Visibility=busy && _repairPhase!=RepairPhase.Sent?Visibility.Visible:Visibility.Collapsed;
            _choice.Visibility=busy?Visibility.Visible:Visibility.Collapsed;
            if(busy){
                var description=waiting?(_target.Action=="start"?"启动已停止的代理服务，然后复查。":"恢复上次的网络与浏览器设置，然后复查。"):
                    _repairPhase==RepairPhase.Checking?"正在核对故障…":"正在执行并复查…";
                _choice.Text=_target.Name+" · "+description;
                _dockNote.Text=_choice.Text;
            }
        }
    }
}
