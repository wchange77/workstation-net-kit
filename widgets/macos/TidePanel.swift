import AppKit
import SwiftUI

// Geometry is shared with the other desktops. The image carries no labels
// or commands: the original SwiftUI Button owns focus and activation.
struct TideMaterial: View, Animatable {
    var kind: Int32
    var size: CGSize
    var tint: UInt32
    var point: CGPoint
    var press: CGFloat
    var hover: CGFloat
    var stations: [UInt8]? = nil
    var selected: Int = -1

    typealias Pair = AnimatablePair<CGFloat, CGFloat>
    var animatableData: AnimatablePair<Pair, Pair> {
        get { .init(.init(point.x, point.y), .init(press, hover)) }
        set {
            point = CGPoint(x: newValue.first.first, y: newValue.first.second)
            press = newValue.second.first
            hover = newValue.second.second
        }
    }

    static func image(kind: Int32, size: CGSize, tint: UInt32, point: CGPoint,
                      press: CGFloat, hover: CGFloat, stations: [UInt8]? = nil,
                      selected: Int = -1) -> CGImage? {
        let pad = stations == nil ? 8 : 0
        let w = (Int(size.width)+pad)*2, h = (Int(size.height)+pad)*2
        guard w > 16, h > 16, w <= 1024, h <= 768 else { return nil }
        let n = w*h*4
        var bytes = [UInt8](repeating: 0, count: n)
        func limit(_ a: CGFloat) -> Float { Float(min(1, max(0, a))) }
        let x = Float(min(1, max(-1, point.x))), y = Float(min(1, max(-1, point.y)))
        let result: Int32
        if let stations {
            result = ward_coast(&bytes, Int32(n), Int32(w), Int32(h), stations, Int32(stations.count),
                                Int32(selected), tint, x, y, limit(press), 2)
        } else {
            result = ward_surface(&bytes, Int32(n), Int32(w), Int32(h), 2, kind, tint, x, y,
                                  limit(press), 1, limit(hover), 2)
        }
        guard result == n, let provider = CGDataProvider(data: Data(bytes) as CFData) else { return nil }
        return CGImage(width: w, height: h, bitsPerComponent: 8, bitsPerPixel: 32,
                       bytesPerRow: w*4, space: CGColorSpaceCreateDeviceRGB(),
                       bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.premultipliedLast.rawValue),
                       provider: provider, decode: nil, shouldInterpolate: true, intent: .defaultIntent)
    }

    @ViewBuilder var body: some View {
        if (kind == 2 || kind == 4) && hover < 0.001 && press < 0.001 {
            Color.clear
        } else if let pixel = Self.image(kind: kind, size: size, tint: tint, point: point,
                                         press: press, hover: hover, stations: stations, selected: selected) {
            Image(decorative: pixel, scale: 2).interpolation(.high)
                .frame(width: size.width, height: size.height).clipped()
        } else {
            RoundedRectangle(cornerRadius: 8).fill(kind == 1 ? Color.white : Color.white.opacity(0.1))
        }
    }
}

struct TidePress: ButtonStyle {
    enum Finish: Int32 { case porcelain = 1, bare, record, icon }
    @Environment(\.accessibilityReduceMotion) private var still
    @Environment(\.isEnabled) private var enabled
    @State private var aim = CGPoint.zero
    @State private var over = false
    let size: CGSize
    let finish: Finish
    let color: UInt32?

    init(_ w: CGFloat, _ h: CGFloat, _ finish: Finish = .bare, color: UInt32? = nil) {
        self.size = CGSize(width:w, height:h)
        self.finish = finish
        self.color = color
    }
    private var tint: UInt32 {
        switch finish {
        case .porcelain: return 0xf2f0eb
        case .record: return color ?? 0x343b38
        default: return 0xffffff
        }
    }
    func makeBody(configuration: Configuration) -> some View {
        let solid = finish == .porcelain || (finish == .record && tint >= 0x800000)
        let down = configuration.isPressed && enabled
        let target = !enabled || still ? CGPoint.zero : aim
        let optical = TideMaterial(kind: finish.rawValue, size: size, tint: tint, point: target,
                                   press: down ? 1 : 0, hover: enabled && over ? 1 : 0)
        return configuration.label
            .font(.system(size: 12.5, weight: solid ? .semibold : .regular))
            .foregroundStyle(solid ? Color(white:0.14) : Color(white: enabled ? 0.76 : 0.59))
            .offset(y: down && !still ? 0.8 : 0)
            .frame(width:size.width, height:size.height)
            .background(optical.animation(still ? nil : .easeOut(duration:0.13), value: optical.animatableData))
            .contentShape(Rectangle())
            .onContinuousHover { phase in
                switch phase {
                case .active(let p):
                    over = true
                    if !still { aim = CGPoint(x:p.x*2/size.width-1, y:p.y*2/size.height-1) }
                case .ended:
                    over = false
                    aim = .zero
                }
            }
    }
}

private extension Color {
    static let tideLow = Color(red:0.66, green:0.70, blue:0.68)
    static let tideLight = Color(red:0.94, green:0.93, blue:0.92)
    static let tideMint = Color(red:0.59, green:0.87, blue:0.80)
    static let tideAmber = Color(red:1.0, green:0.60, blue:0.48)
}

private struct TidePortrait: View {
    let actor: Int
    let width: CGFloat
    let running: Bool
    @Environment(\.accessibilityReduceMotion) var still
    @State private var gaze = 0
    var body: some View {
        let moving = running && !still
        TimelineView(.animation(minimumInterval: 0.11, paused: !moving)) { tick in
            let t = tick.date.timeIntervalSinceReferenceDate
            let blink = moving && t.truncatingRemainder(dividingBy: 4.1) > 3.92
            let frame = 16*actor + (blink ? 10+gaze : moving ? 4+gaze : 15)
            Canvas { ctx, _ in
                if let sheet = WardStore.poses {
                    ctx.draw(Image(nsImage:sheet),
                             in:CGRect(x:-CGFloat(frame%4)*width, y:-CGFloat(frame/4)*width,
                                       width:4*width,height:20*width))
                }
            }
        }
        .frame(width:width,height:width).clipShape(Circle())
        .onContinuousHover { phase in
            if case .active(let p) = phase { gaze = min(1,max(-1,Int((2*p.x/width-1).rounded()))) }
            else { gaze = 0 }
        }
    }
}

private extension FleetHost {
    var signal: UInt8 { !reachable ? 4 : needsSetup ? 0 : !ok ? 3 : status == "warn" ? 2 : 1 }
    var caption: String { ["未配置", "正常", "留意", "故障", "离线"][Int(signal)] }
    var duration: String {
        if !reachable { return "—" }
        return elapsed_ms < 1000 ? "\(elapsed_ms) ms" : String(format: "%.2f s", Double(elapsed_ms) / 1000)
    }
    var role: String { local == true ? "本机" : access == "paired" ? "已配对" : access == "changed" ? "待核对" : "只读" }
    var symbol: String { platform == "linux" ? "server.rack" : local == true ? "desktopcomputer" : "laptopcomputer" }
}

private struct ShoreLights: View {
    @ObservedObject var store: WardStore
    let tint: UInt32
    @State private var aim = CGPoint.zero
    @GestureState private var down = false
    @Environment(\.accessibilityReduceMotion) var still

    var body: some View {
        let devices = store.report?.hosts ?? []
        let chosen = devices.firstIndex { $0.id == store.active?.id } ?? -1
        let coast = TideMaterial(kind: 5, size: CGSize(width: 356, height: 116), tint: tint,
                                 point: still ? .zero : aim, press: down && !still ? 1 : 0,
                                 hover: 0, stations: devices.map(\.signal), selected: chosen)
        HStack(spacing: 0) {
            ForEach(devices) { host in
                Button { store.choose(host.id) } label: {
                    Color.clear.frame(maxWidth: .infinity, maxHeight: .infinity).contentShape(Rectangle())
                }.buttonStyle(.plain)
                    .accessibilityLabel(host.name + " · " + host.caption)
                    .accessibilityAddTraits(host.id == store.active?.id ? .isSelected : [])
                    .help(host.name + " · " + host.caption)
            }
        }.frame(width: 356, height: 116)
            .background(coast.animation(still ? nil : .easeOut(duration: 0.13), value: coast.animatableData))
            .contentShape(Rectangle())
            .simultaneousGesture(DragGesture(minimumDistance: 0).updating($down) { _, hold, _ in hold = true })
            .onContinuousHover { phase in
                if case .active(let p) = phase { aim = CGPoint(x: p.x/178 - 1, y: p.y/58 - 1) }
                else { aim = .zero }
            }
    }
}

extension WardRootView {
    private var busy: Bool { store.phase != .idle }
    private var alert: Bool { (store.ratio ?? 1) < 1 }
    private var hasRepair: Bool { !store.candidates.isEmpty }
    private var accent: UInt32 { [0x87c8d2, 0x9ddacc, 0x9ec8ef, 0xecd09e, 0xcbbee9][store.headerActor] }

    private var headline: String {
        if store.isRefreshing { return "正在连接" }
        guard let report = store.report, report.partial != true else { return "检查未完成" }
        return alert ? "\(report.summary.total-report.summary.healthy) 台需处理" : "全部正常"
    }
    private var identity: String {
        guard let host = store.active else { return "本机" }
        let os = ["windows":"Windows","win32":"Windows","linux":"Linux","darwin":"Mac"][host.platform] ?? "设备"
        return host.name + " · " + os
    }
    private var ambient: Color {
        switch store.headerActor {
        case 0: return Color(red:0.13,green:0.18,blue:0.2)
        case 2: return Color(red:0.17,green:0.20,blue:0.25)
        case 3: return Color(red:0.25,green:0.20,blue:0.16)
        case 4: return Color(red:0.19,green:0.16,blue:0.22)
        default: return Color(red:0.19,green:0.20,blue:0.19)
        }
    }
    var tidePanel: some View {
        VStack(spacing: 0) {
            if store.selectedTab == 1 {
                tideSettings
            } else {
                tideHeader.frame(height: 58)
                summary.frame(height: 67)
                ShoreLights(store: store, tint: accent).disabled(busy)
                lowerSection.frame(height: 217)
                Rectangle().fill(Color.white.opacity(0.08)).frame(width: 322, height: 1)
                tideFooter.frame(height: 71)
            }
        }.frame(width: 356, height: 530)
            .background(RadialGradient(colors: [ambient, Color(red:0.125,green:0.133,blue:0.133)],
                                       center: .topLeading, startRadius: 1, endRadius: 365))
            .foregroundStyle(Color.tideLight)
            .environment(\.colorScheme, .dark)
            .clipShape(RoundedRectangle(cornerRadius: 18, style: .continuous))
    }

    @ViewBuilder private var windowOptions: some View {
        Button(store.isPinned ? "取消置顶" : "窗口置顶") { store.isPinned.toggle() }
        if let label = store.guardedAppLabel, !store.guardedAppCmd.isEmpty {
            Button(label, action: store.launchGuardedApp)
        }
        if store.antifyInstalled && !sideBySide { Button("Antify", action: store.openAntify) }
        Button("隐藏", action: onHide)
        Button("退出") { NSApp.terminate(nil) }
    }

    private var tideHeader: some View {
        HStack(spacing: 4) {
            Button(action: store.toggleLooks) {
                if WardStore.poses != nil {
                    TidePortrait(actor: store.headerActor, width: 23, running: store.isWindowVisible)
                } else { Image(systemName: "pawprint") }
            }.buttonStyle(TidePress(28,30,.icon)).disabled(busy)
                .accessibilityLabel("切换左上角角色").help(actorLabels[store.headerActor])
            Text(sideBySide ? "巡线台 · 试用" : "巡线台").font(.system(size: 14, weight: .semibold))
            Spacer(minLength: 0)
            Button("外观", action: store.toggleLooks).buttonStyle(TidePress(46,30)).disabled(busy)
            Button { store.openInside() } label: {
                HStack(spacing: 6) { Image(systemName: "slider.horizontal.3"); Text("设置") }
            }.buttonStyle(TidePress(62,30)).disabled(busy)
            Button { store.isPetMode = true } label: { Image(systemName: "minus") }
                .buttonStyle(TidePress(28,28,.icon)).accessibilityLabel("收起为猫猫")
        }.padding(.horizontal, 13)
            .contextMenu {
                Button("配置向导") { store.openInside(.setup) }.disabled(busy)
                windowOptions
            }
    }

    private var summary: some View {
        let lead = !hasRepair && !busy && !store.isRefreshing
        return HStack {
            VStack(alignment: .leading, spacing: 5) {
                Text(headline).font(.system(size: 25, weight: .bold))
                Group {
                    if let report = store.report, report.partial != true {
                        Text("\(report.summary.total) 台设备 · \(String(store.lastUpdatedText.prefix(5))) 更新")
                    } else {
                        Text(store.isRefreshing ? "正在读取本机状态…" : "请重新连接")
                    }
                }.font(.system(size: 11.5)).foregroundStyle(Color.tideLow).lineLimit(1).help(store.updateCaption)
            }
            Spacer()
            Button(action: store.connectDevices) {
                HStack(spacing: 6) { Image(systemName: "link"); Text("一键连接") }
            }.buttonStyle(TidePress(100,33,lead ? .record : .bare,color:accent))
                .disabled(busy || store.isRefreshing).help("连接并复查已登记设备")
        }.padding(.horizontal, 18)
    }

    private func hostRow(_ host: FleetHost) -> some View {
        let selected = host.id == store.active?.id
        let tint: Color = host.signal == 3 ? .tideAmber : host.signal == 2 ? .orange :
                          host.signal == 1 && selected ? .tideMint : .tideLow
        return Button {
            store.choose(host.id)
        } label: {
            HStack(spacing: 9) {
                Image(systemName: host.symbol).frame(width: 15).foregroundStyle(tint)
                Text(host.name).lineLimit(1).font(.system(size: 13, weight: selected ? .semibold : .regular))
                    .foregroundStyle(Color.tideLight)
                Text(host.role).fixedSize().font(.system(size: 10.5)).foregroundStyle(Color.tideLow)
                Spacer(minLength: 3)
                Text(host.duration).fixedSize().font(.system(size: 11.5)).monospacedDigit()
                Text(host.caption).frame(width: 33, alignment: .trailing).foregroundStyle(tint)
            }.padding(.horizontal, 10)
                .frame(width: 324, height: 41)
                .background(RoundedRectangle(cornerRadius: 9).fill(tint.opacity(selected ? 0.065 : 0)))
        }.buttonStyle(TidePress(324,43)).help(host.name + " · " + host.caption)
            .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private var deviceView: some View {
        VStack(spacing: 0) {
            HStack(spacing: 4) {
                Text("我的设备").font(.system(size: 13, weight: .semibold)).padding(.leading, 3)
                Spacer()
                Button { store.historyOpen = true } label: {
                    HStack(spacing: 6) { Image(systemName: "clock.arrow.circlepath"); Text("记录") }
                }.buttonStyle(TidePress(60,30)).accessibilityLabel("最近检查记录")
                Button { store.openInside(.fleet) } label: { Image(systemName: "plus") }
                    .buttonStyle(TidePress(28,28,.icon)).help("添加设备或配对").accessibilityLabel("添加设备或配对")
            }.frame(height: 36)
            ScrollViewReader { proxy in
                ScrollView(.vertical, showsIndicators: (store.report?.hosts.count ?? 0) > 4) {
                    VStack(spacing: 0) {
                        ForEach(store.report?.hosts ?? []) { host in hostRow(host).id(host.id) }
                    }
                }.onReceive(store.$activeID) { id in
                    if let id { proxy.scrollTo(id, anchor: .center) }
                }
            }.frame(height: 172)
        }.frame(width: 324)
    }

    private var trace: some View {
        Canvas { ctx, size in
            var axis = Path()
            axis.move(to:CGPoint(x:0,y:17))
            axis.addLine(to:CGPoint(x:size.width,y:17))
            ctx.stroke(axis,with:.color(Color.tideLow.opacity(0.6)),style:StrokeStyle(lineWidth:0.6,dash:[1,2]))
            var trace = Path()
            for (i, sample) in store.samples.reversed().enumerated() {
                let ratio = CGFloat(sample.summary.healthy)/CGFloat(max(1,sample.summary.total))
                let p = CGPoint(x:size.width-2-CGFloat(i)*size.width/18,y:17-13*ratio)
                if i == 0 {
                    trace.move(to:p)
                    ctx.fill(Path(ellipseIn:CGRect(x:p.x-1.5,y:p.y-1.5,width:3,height:3)),with:.color(.tideLow))
                } else { trace.addLine(to:p) }
            }
            ctx.stroke(trace,with:.color(.tideLow),lineWidth:1)
        }.frame(width:107,height:19)
    }

    @ViewBuilder private var lowerSection: some View {
        if busy {
            VStack(alignment:.leading,spacing:10) {
                Text(store.phase == .ready ? "确认修复" : "修复设备").font(.system(size:13,weight:.semibold))
                Text(store.dockNote).font(.system(size:12)).lineLimit(4).help(store.dockNote)
                Spacer(minLength:2)
                HStack {
                    Spacer()
                    if store.phase != .sent {
                        Button("取消",action:store.cancelRepair).buttonStyle(TidePress(55,30))
                    }
                    if store.phase == .ready {
                        Button("确认修复",action:store.confirmRepair).buttonStyle(TidePress(101,34,.record,color:0xffc4a6))
                    }
                }
            }.padding(.horizontal,18).padding(.vertical,8)
        } else if store.looksOpen {
            VStack(spacing:8) {
                HStack { Text("外观"); Spacer(); Button("返回",action:store.toggleLooks).buttonStyle(TidePress(42,26)) }
                HStack(spacing:0) {
                    ForEach(actorLabels.indices,id:\.self) { i in
                        Button {
                            store.headerActor=i
                            store.toggleLooks()
                        } label: {
                            VStack(spacing:5) {
                                TidePortrait(actor:i,width:42,running:false)
                                Text(actorLabels[i]).font(.system(size:10.5)).lineLimit(1)
                                    .foregroundStyle(i==store.headerActor ? Color.tideLight : Color.tideLow)
                            }
                        }.buttonStyle(TidePress(64,88,i == store.headerActor ? .record : .bare))
                    }
                }
                Spacer(minLength:0)
            }.padding(.horizontal,15)
        } else if store.historyOpen {
            VStack(spacing:5) {
                HStack { Text("最近检查"); Spacer(); trace; Spacer(); Button("返回"){ store.historyOpen=false }.buttonStyle(TidePress(42,28)) }
                ScrollView {
                    ForEach(Array(store.samples.reversed().enumerated()),id:\.offset) { i, sample in
                        HStack {
                            Text(i == 0 ? "本次检查" : "前 \(i) 次")
                            Spacer()
                            Text("\(sample.summary.healthy) / \(sample.summary.total) 台通过")
                            Text("· \(sample.elapsed_ms) ms").foregroundStyle(Color.tideLow)
                        }.font(.system(size:11.5)).padding(.vertical,4)
                    }
                }
            }.padding(.horizontal,18)
        } else { deviceView }
    }

    private var tideFooter: some View {
        HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 5) {
                Text(identity).font(.system(size: 13, weight: .semibold))
                Text(store.dockNote).font(.system(size: 11.5))
                    .foregroundStyle(store.active?.ok == false ? Color.tideAmber : Color.tideLow)
            }.lineLimit(1).help(store.dockNote)
            Spacer(minLength: 0)
            Button(action: store.repairOne) {
                HStack(spacing: 8) { Text("一键修复"); Image(systemName: "arrow.right") }
            }.buttonStyle(TidePress(104,34,hasRepair ? .record : .bare,color:0xffc4a6))
                .disabled(!hasRepair)
                .help(hasRepair ? "核对一台设备再修复" : alert ? "需先连接并取得修复授权" : "无需修复")
        }.padding(.horizontal, 18)
    }

    private var tideSettings: some View {
        VStack(spacing: 0) {
            HStack(spacing: 11) {
                Button(action: store.closeInside) {
                    HStack(spacing: 6) { Image(systemName: "chevron.left"); Text("返回") }
                }.buttonStyle(TidePress(64,32))
                Rectangle().fill(Color.white.opacity(0.1)).frame(width: 1, height: 16)
                Text("设置").font(.system(size: 13)).foregroundStyle(Color.tideLow)
                Spacer()
                Menu { windowOptions } label: { Text("巡线台").font(.system(size: 12)) }
                    .menuStyle(.borderlessButton).fixedSize().padding(.trailing, 16)
            }.frame(height: 44)
            Group {
                if let url = store.insideURL {
                    InsidePanel(page: url) {
                        if store.insideURL == url { store.panelFailed() }
                    }.id(url)
                } else if let message = store.panelFailure {
                    ScrollView {
                        Text(message).font(.system(size: 12)).padding(.vertical, 12)
                        if let notice = store.actionNotice { Text(notice).font(.system(size: 12)) }
                        setupTabView
                    }.padding(.horizontal, 16)
                } else {
                    Text("正在读取本机状态…").foregroundStyle(Color.tideLow).font(.system(size: 12))
                }
            }.frame(width: 356, height: 486)
        }.background(Color(red:0.125,green:0.133,blue:0.133))
    }
}
