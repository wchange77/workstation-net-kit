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
            Capsule().fill(kind == 1 ? Color.white : Color.white.opacity(0.08))
        }
    }
}

struct TidePress: ButtonStyle {
    enum Finish: Int32 { case porcelain = 1, bare, record, icon }
    @Environment(\.accessibilityReduceMotion) private var still
    @Environment(\.isEnabled) private var enabled
    @Environment(\.colorScheme) private var scheme
    @State private var aim = CGPoint.zero
    @State private var over = false
    let size: CGSize
    let finish: Finish
    let color: UInt32?

    init(_ w: CGFloat, _ h: CGFloat, _ finish: Finish = .bare, color: UInt32? = nil) {
        self.size = CGSize(width: w, height: h)
        self.finish = finish
        self.color = color
    }
    private var tint: UInt32 {
        switch finish {
        case .porcelain: return scheme == .light ? 0x1f1e1c : 0xf2efe9
        case .record: return color ?? (scheme == .light ? 0x1f1e1c : 0x353432)
        default: return scheme == .light ? 0x26221c : 0xf2efe9
        }
    }
    func makeBody(configuration: Configuration) -> some View {
        let lightSurface = finish == .porcelain
            ? (scheme != .light)
            : (finish == .record && tint >= 0x900000 && tint != 0xd91f37 && tint != 0xf70121)
        let darkSolid = (finish == .porcelain && scheme == .light) || (finish == .record && !lightSurface)
        let down = configuration.isPressed && enabled
        let target = !enabled || still ? CGPoint.zero : aim
        let optical = TideMaterial(kind: finish.rawValue, size: size, tint: tint, point: target,
                                   press: down ? 1 : 0, hover: enabled && over ? 1 : 0)
        let fg: Color = lightSurface
            ? Color(red: 0.08, green: 0.08, blue: 0.08)
            : darkSolid
                ? Color.white
                : (scheme == .light
                    ? Color(red: 0.15, green: 0.13, blue: 0.11).opacity(enabled ? 0.86 : 0.42)
                    : Color(red: 0.95, green: 0.94, blue: 0.91).opacity(enabled ? 0.84 : 0.44))
        return configuration.label
            .font(.system(size: 12.5, weight: (lightSurface || darkSolid) ? .medium : .regular))
            .foregroundStyle(fg)
            .scaleEffect(down && !still ? 0.975 : 1.0)
            .frame(width: size.width, height: size.height)
            .background(optical.animation(still ? nil : .easeOut(duration: 0.11), value: optical.animatableData))
            .contentShape(Capsule())
            .onContinuousHover { phase in
                switch phase {
                case .active(let p):
                    over = true
                    if !still { aim = CGPoint(x: p.x * 2 / size.width - 1, y: p.y * 2 / size.height - 1) }
                case .ended:
                    over = false
                    aim = .zero
                }
            }
    }
}

// Cindy Quota-Tray Exact Palette Tokens (Light & Dark)
private struct CindyPalette {
    let light: Bool
    var panelBase: Color { light ? Color(red: 0.906, green: 0.898, blue: 0.878) : Color(red: 0.137, green: 0.133, blue: 0.125) } // #E7E5E0 / #232220
    var panelTint: Color { light ? Color(red: 0.973, green: 0.969, blue: 0.953).opacity(0.72) : Color(red: 0.102, green: 0.098, blue: 0.094).opacity(0.62) }
    var panelGlow: Color { Color(red: 0.918, green: 0.420, blue: 0.090).opacity(light ? 0.11 : 0.14) } // #EA6B17 warm top-left glow
    var panelSheen: Color { light ? Color.white.opacity(0.54) : Color(red: 1.0, green: 0.957, blue: 0.894).opacity(0.045) }
    var edge: Color { light ? Color.white.opacity(0.82) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.11) }
    var line: Color { light ? Color(red: 0.149, green: 0.133, blue: 0.110).opacity(0.09) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.09) }
    var tile: Color { light ? Color.white.opacity(0.52) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.055) }
    var tileSelected: Color { light ? Color.white.opacity(0.86) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.11) }
    var ink: Color { light ? Color(red: 0.149, green: 0.133, blue: 0.110).opacity(0.92) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.94) }
    var ink2: Color { light ? Color(red: 0.149, green: 0.133, blue: 0.110).opacity(0.60) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.62) }
    var ink3: Color { light ? Color(red: 0.149, green: 0.133, blue: 0.110).opacity(0.42) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.42) }
    var insideBg: Color { light ? Color(red: 0.949, green: 0.949, blue: 0.929) : Color(red: 0.094, green: 0.094, blue: 0.094) } // #F2F2ED / #181818
    var pass: Color { light ? Color(red: 0.090, green: 0.486, blue: 0.235) : Color(red: 0.165, green: 0.682, blue: 0.357) } // #177C3C / #2AAE5B
    var warn: Color { light ? Color(red: 0.769, green: 0.318, blue: 0.055) : Color(red: 0.953, green: 0.631, blue: 0.082) } // #C4510E / #F3A115
    var alert: Color { light ? Color(red: 0.851, green: 0.122, blue: 0.216) : Color(red: 0.973, green: 0.443, blue: 0.443) } // #D91F37 / #F87171
    var brandBlue: Color { Color(red: 0.255, green: 0.486, blue: 0.867) } // #417CDD
    var crimson: Color { Color(red: 0.969, green: 0.004, blue: 0.129) } // #F70121 Cindy tray CTA chevron
    var ctaHex: UInt32 { light ? 0x1f1e1c : 0xf2efe9 }
    var repairHex: UInt32 { light ? 0x1f1e1c : 0xf2efe9 }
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
                    ctx.draw(Image(nsImage: sheet),
                             in: CGRect(x: -CGFloat(frame%4)*width, y: -CGFloat(frame/4)*width,
                                        width: 4*width, height: 20*width))
                }
            }
        }
        .frame(width: width, height: width).clipShape(Circle())
        .onContinuousHover { phase in
            if case .active(let p) = phase { gaze = min(1, max(-1, Int((2*p.x/width-1).rounded()))) }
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

// Cindy Signature Physical Damped Liquid-Wave Telemetry Tube
private struct LiquidWaveTube: View {
    let fillRatio: CGFloat
    let color: Color
    let active: Bool
    let light: Bool
    let pulseStart: Date
    let reduceMotion: Bool

    var body: some View {
        let elapsed = Date().timeIntervalSince(pulseStart)
        let activeWave = !reduceMotion && elapsed < 1.85
        TimelineView(.animation(minimumInterval: 1.0 / 45.0, paused: !activeWave)) { tick in
            let dt = max(0, tick.date.timeIntervalSince(pulseStart))
            let decay = activeWave ? exp(-dt * 2.1) : 0
            Canvas { ctx, size in
                let w = size.width
                let h = size.height
                let inner = CGRect(x: 2, y: 2, width: w - 4, height: h - 4)
                let clipPath = Path(roundedRect: inner, cornerRadius: 8.5, style: .continuous)

                // 1. Subtle diagonal cycle hatch inside upper glass cavity (Cindy quota-tube detail)
                ctx.drawLayer { layer in
                    layer.clip(to: clipPath)
                    var hatch = Path()
                    let step: CGFloat = 6
                    var x: CGFloat = -h
                    while x < w + h {
                        hatch.move(to: CGPoint(x: x, y: h))
                        hatch.addLine(to: CGPoint(x: x + h, y: 0))
                        x += step
                    }
                    layer.stroke(hatch, with: .color((light ? Color.black : Color.white).opacity(light ? 0.045 : 0.055)), lineWidth: 0.7)

                    // 2. Damped double-harmonic liquid surface
                    let baseTop = inner.maxY - max(10, inner.height * fillRatio)
                    let amp: CGFloat = CGFloat(decay) * (active ? 3.4 : 2.2)
                    var wave = Path()
                    wave.move(to: CGPoint(x: inner.minX, y: inner.maxY))
                    let steps = 18
                    for i in 0...steps {
                        let u = CGFloat(i) / CGFloat(steps)
                        let px = inner.minX + u * inner.width
                        let wy = baseTop + amp * (
                            sin(u * .pi * 2.1 - CGFloat(dt * 6.5))
                            + 0.42 * sin(u * .pi * 3.8 + CGFloat(dt * 9.2))
                        )
                        wave.addLine(to: CGPoint(x: px, y: wy))
                    }
                    wave.addLine(to: CGPoint(x: inner.maxX, y: inner.maxY))
                    wave.closeSubpath()

                    let liquidGrad = Gradient(colors: [
                        color.opacity(active ? 0.94 : 0.76),
                        color.opacity(active ? 0.70 : 0.48)
                    ])
                    layer.fill(
                        wave,
                        with: .linearGradient(liquidGrad, startPoint: CGPoint(x: inner.midX, y: baseTop), endPoint: CGPoint(x: inner.midX, y: inner.maxY))
                    )

                    // 3. Meniscus top bright rim highlight
                    var crest = Path()
                    for i in 0...steps {
                        let u = CGFloat(i) / CGFloat(steps)
                        let px = inner.minX + u * inner.width
                        let wy = baseTop + amp * (
                            sin(u * .pi * 2.1 - CGFloat(dt * 6.5))
                            + 0.42 * sin(u * .pi * 3.8 + CGFloat(dt * 9.2))
                        )
                        if i == 0 { crest.move(to: CGPoint(x: px, y: wy)) }
                        else { crest.addLine(to: CGPoint(x: px, y: wy)) }
                    }
                    layer.stroke(crest, with: .color(Color.white.opacity(light ? 0.68 : 0.42)), lineWidth: 1.0)
                }
            }
        }
    }
}

private struct ShoreLights: View {
    @ObservedObject var store: WardStore
    let tint: UInt32
    let palette: CindyPalette
    @State private var aim = CGPoint.zero
    @State private var pulseStart = Date()
    @GestureState private var down = false
    @Environment(\.accessibilityReduceMotion) var still

    private func tubeColumn(_ host: FleetHost, tubeW: CGFloat) -> some View {
        let active = host.id == store.active?.id
        let barColor: Color = host.signal == 3 ? palette.alert : host.signal == 2 ? palette.warn :
            host.signal == 1 ? palette.pass : palette.ink3
        let fillHeight: CGFloat = host.signal == 1 ? 0.86 : host.signal == 2 ? 0.60 : host.signal == 3 ? 0.34 : 0.18
        let metricLabel: String = !host.reachable ? "离线" :
            host.signal == 3 ? "异常" :
            host.elapsed_ms < 1000 ? "\(host.elapsed_ms) ms" : String(format: "%.1f s", Double(host.elapsed_ms) / 1000)
        let glassFill: Color = palette.light ? Color.white.opacity(0.76) : Color.black.opacity(0.32)
        let rimColor: Color = active ? palette.brandBlue.opacity(0.88) : palette.line
        let shadowAlpha: Double = active ? (palette.light ? 0.10 : 0.32) : 0.04
        return Button {
            pulseStart = Date()
            store.choose(host.id)
        } label: {
            VStack(spacing: 4) {
                Text(metricLabel)
                    .font(.system(size: 10, weight: active ? .semibold : .medium))
                    .monospacedDigit()
                    .foregroundStyle(active ? palette.ink : palette.ink2)
                    .lineLimit(1)

                ZStack {
                    if active {
                        // Fill-only translucent ghost backing for clean Cindy 3D stacked-card depth
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .fill(barColor.opacity(palette.light ? 0.16 : 0.20))
                            .frame(width: tubeW, height: 56)
                            .offset(x: 4.5, y: 2)
                    }
                    ZStack {
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .fill(glassFill)
                        LiquidWaveTube(
                            fillRatio: fillHeight,
                            color: barColor,
                            active: active,
                            light: palette.light,
                            pulseStart: pulseStart,
                            reduceMotion: still
                        )
                        RoundedRectangle(cornerRadius: 10, style: .continuous)
                            .stroke(rimColor, lineWidth: active ? 1.25 : 0.65)
                    }
                    .frame(width: tubeW, height: 60)
                    .shadow(color: .black.opacity(shadowAlpha), radius: active ? 6 : 2, y: active ? 3 : 1)
                }
                .offset(y: active && !still ? -2 : 0)
                .animation(still ? nil : .easeOut(duration: 0.18), value: active)

                Text(host.name)
                    .font(.system(size: 10, weight: active ? .semibold : .regular))
                    .foregroundStyle(active ? palette.ink : palette.ink2)
                    .lineLimit(1)
            }
            .padding(.vertical, 6)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .contentShape(Rectangle())
        }.buttonStyle(.plain)
            .accessibilityLabel(host.name + " · " + host.caption)
            .accessibilityAddTraits(active ? .isSelected : [])
            .help(host.name + " · " + host.caption + " (" + host.duration + ")")
    }

    var body: some View {
        let devices = store.report?.hosts ?? []
        let chosen = devices.firstIndex { $0.id == store.active?.id } ?? -1
        let coast = TideMaterial(kind: 5, size: CGSize(width: 356, height: 116), tint: tint,
                                 point: still ? .zero : aim, press: down && !still ? 1 : 0,
                                 hover: 0, stations: devices.map(\.signal), selected: chosen)
        let tubeW: CGFloat = min(40, max(26, 232 / CGFloat(max(devices.count, 1))))
        HStack(spacing: 10) {
            ForEach(devices) { host in
                tubeColumn(host, tubeW: tubeW)
            }
        }
        .padding(.horizontal, 22)
        .frame(width: 356, height: 116)
        .background(
            ZStack {
                coast.opacity(palette.light ? 0.16 : 0.28)
                    .animation(still ? nil : .easeOut(duration: 0.13), value: coast.animatableData)
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(palette.tile)
                    .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(palette.line, lineWidth: 0.65))
                    .padding(.horizontal, 16)
                    .padding(.vertical, 3)
            }
        )
        .contentShape(Rectangle())
        .simultaneousGesture(DragGesture(minimumDistance: 0).updating($down) { _, hold, _ in hold = true })
        .onContinuousHover { phase in
            if case .active(let p) = phase { aim = CGPoint(x: p.x / 178 - 1, y: p.y / 58 - 1) }
            else { aim = .zero }
        }
        .onAppear { pulseStart = Date() }
        .onReceive(store.$report) { _ in pulseStart = Date() }
    }
}

extension WardRootView {
    private var busy: Bool { store.phase != .idle }
    private var alert: Bool { (store.ratio ?? 1) < 1 }
    private var hasRepair: Bool { !store.candidates.isEmpty }
    private var palette: CindyPalette { CindyPalette(light: store.isLightTheme) }
    private var accent: UInt32 { [0x417cdd, 0xf2efe9, 0x2aae5b, 0xea6b17, 0x7a9dff][store.headerActor] }

    private var headline: String {
        if store.isRefreshing { return "正在连接" }
        guard let report = store.report, report.partial != true else { return "检查未完成" }
        return alert ? "\(report.summary.total - report.summary.healthy) 台需处理" : "全部正常"
    }
    private var identity: String {
        guard let host = store.active else { return "本机" }
        let os = ["windows": "Windows", "win32": "Windows", "linux": "Linux", "darwin": "Mac"][host.platform] ?? "设备"
        return host.name + " · " + os
    }

    var tidePanel: some View {
        let p = palette
        return VStack(spacing: 0) {
            if store.selectedTab == 1 {
                tideSettings
            } else {
                tideHeader.frame(height: 58)
                summary.frame(height: 67)
                ShoreLights(store: store, tint: accent, palette: p).disabled(busy)
                lowerSection.frame(height: 217)
                Rectangle().fill(p.line).frame(width: 324, height: 1)
                tideFooter.frame(height: 71)
            }
        }
        .frame(width: 356, height: 530)
        .background(
            ZStack {
                p.panelBase
                p.panelTint
                RadialGradient(colors: [p.panelGlow, .clear], center: .topLeading, startRadius: 1, endRadius: 270)
                LinearGradient(colors: [.clear, p.panelSheen], startPoint: .topLeading, endPoint: .bottomTrailing)
            }
        )
        .foregroundStyle(p.ink)
        .environment(\.colorScheme, store.isLightTheme ? .light : .dark)
        .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 20, style: .continuous)
                .stroke(p.edge, lineWidth: 0.75)
        )
        .overlay(alignment: .top) {
            // Subtle Dynamic Island crown grab-bar connecting collapsed island & expanded sheet
            Capsule()
                .fill(p.ink.opacity(p.light ? 0.14 : 0.18))
                .frame(width: 34, height: 3.5)
                .padding(.top, 5)
                .allowsHitTesting(false)
        }
    }

    @ViewBuilder private var windowOptions: some View {
        Button(store.isLightTheme ? "切换暗色纸墨" : "切换浅色纸墨") { store.isLightTheme.toggle() }
        Button(store.isPinned ? "取消置顶" : "窗口置顶") { store.isPinned.toggle() }
        if let label = store.guardedAppLabel, !store.guardedAppCmd.isEmpty {
            Button(label, action: store.launchGuardedApp)
        }
        if store.antifyInstalled && !sideBySide { Button("Antify", action: store.openAntify) }
        Button("隐藏", action: onHide)
        Button("退出") { NSApp.terminate(nil) }
    }

    private var tideHeader: some View {
        let p = palette
        let statusAccent: Color = store.mood == .alert ? p.alert : store.mood == .warn ? p.warn : p.pass
        return HStack(spacing: 5) {
            Button(action: store.toggleLooks) {
                if WardStore.poses != nil {
                    TidePortrait(actor: store.headerActor, width: 22, running: store.isWindowVisible)
                        .overlay(Circle().stroke(p.line, lineWidth: 0.75))
                } else { Image(systemName: "shield.lefthalf.filled") }
            }.buttonStyle(TidePress(28, 28, .icon)).disabled(busy)
                .accessibilityLabel("切换左上角角色").help(actorLabels[store.headerActor])
            HStack(spacing: 1) {
                Text(sideBySide ? "巡线台 · 试用" : "巡线台")
                    .font(.system(size: 14, weight: .medium))
                    .foregroundStyle(p.ink)
                Circle()
                    .fill(statusAccent)
                    .frame(width: 4.5, height: 4.5)
                    .offset(y: 3)
            }
            Spacer(minLength: 0)
            // Direct 1-click Cindy Paper (Light) / Charcoal (Dark) toggle
            Button { store.isLightTheme.toggle() } label: {
                Image(systemName: store.isLightTheme ? "moon.fill" : "sun.max.fill")
                    .font(.system(size: 11, weight: .medium))
            }.buttonStyle(TidePress(28, 28, .icon)).disabled(busy)
                .accessibilityLabel(store.isLightTheme ? "切换暖炭深色" : "切换暖纸浅色")
                .help(store.isLightTheme ? "切换暖炭深色" : "切换暖纸浅色")
            Button("外观", action: store.toggleLooks).buttonStyle(TidePress(42, 28)).disabled(busy)
            Button { store.openInside() } label: {
                HStack(spacing: 4) { Image(systemName: "slider.horizontal.3").font(.system(size: 10.5)); Text("设置") }
            }.buttonStyle(TidePress(56, 28)).disabled(busy)
            Button { store.isPetMode = true } label: { Image(systemName: "chevron.up").font(.system(size: 10.5, weight: .semibold)) }
                .buttonStyle(TidePress(28, 28, .icon)).accessibilityLabel("收起为灵动岛").help("收起为灵动岛")
        }.padding(.horizontal, 14)
            .contextMenu {
                Button("对话配置向导") { store.openInside(.setup) }.disabled(busy)
                windowOptions
            }
    }

    private var summary: some View {
        let p = palette
        let lead = !hasRepair && !busy && !store.isRefreshing
        return HStack(alignment: .center) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(alignment: .firstTextBaseline, spacing: 7) {
                    if let report = store.report, report.partial != true, report.summary.total > 0 {
                        Text("\(report.summary.healthy)/\(report.summary.total)")
                            .font(.system(size: 26, weight: .semibold))
                            .monospacedDigit()
                            .tracking(-0.6)
                            .foregroundStyle(p.ink)
                        Text(headline)
                            .font(.system(size: 13, weight: .medium))
                            .foregroundStyle(alert ? p.alert : p.pass)
                    } else {
                        Text(headline)
                            .font(.system(size: 22, weight: .semibold))
                            .monospacedDigit()
                            .foregroundStyle(p.ink)
                    }
                }
                Group {
                    if let report = store.report, report.partial != true {
                        Text("\(report.summary.total) 台已登记 · \(String(store.lastUpdatedText.prefix(5))) 更新")
                    } else {
                        Text(store.isRefreshing ? "正在读取本机状态…" : "请重新连接")
                    }
                }.font(.system(size: 11)).monospacedDigit().foregroundStyle(p.ink2).lineLimit(1).help(store.updateCaption)
            }
            Spacer()
            Button(action: store.connectDevices) {
                HStack(spacing: 6) {
                    Image(systemName: store.isRefreshing ? "arrow.triangle.2.circlepath" : "link")
                        .font(.system(size: 11, weight: .medium))
                    Text("一键连接")
                }
            }.buttonStyle(TidePress(100, 32, lead ? .porcelain : .bare))
                .disabled(busy || store.isRefreshing).help("连接并复查已登记设备")
        }.padding(.horizontal, 16)
    }

    private func hostRow(_ host: FleetHost) -> some View {
        let p = palette
        let selected = host.id == store.active?.id
        let tint: Color = host.signal == 3 ? p.alert : host.signal == 2 ? p.warn :
            host.signal == 1 ? p.pass : p.ink3
        return Button {
            store.choose(host.id)
        } label: {
            HStack(spacing: 9) {
                ZStack(alignment: .bottomTrailing) {
                    RoundedRectangle(cornerRadius: 8, style: .continuous)
                        .fill(p.tile)
                        .frame(width: 26, height: 26)
                        .overlay(
                            RoundedRectangle(cornerRadius: 8, style: .continuous)
                                .stroke(selected ? tint.opacity(0.6) : p.line, lineWidth: selected ? 1 : 0.6)
                        )
                    Image(systemName: host.symbol)
                        .font(.system(size: 11.5))
                        .foregroundStyle(tint)
                        .frame(width: 26, height: 26)
                    Circle()
                        .fill(tint)
                        .frame(width: 6, height: 6)
                        .overlay(Circle().stroke(p.panelBase, lineWidth: 1))
                        .offset(x: 1, y: 1)
                }
                HStack(spacing: 5) {
                    Text(host.name).lineLimit(1).font(.system(size: 12.5, weight: selected ? .semibold : .medium))
                        .foregroundStyle(p.ink)
                    Text(host.role).fixedSize()
                        .font(.system(size: 9.5, weight: .medium))
                        .foregroundStyle(p.ink2)
                        .padding(.horizontal, 5).padding(.vertical, 1.5)
                        .background(Capsule().fill(p.ink.opacity(p.light ? 0.06 : 0.09)))
                }
                Spacer(minLength: 3)
                Text(host.duration).fixedSize().font(.system(size: 10.5)).monospacedDigit().foregroundStyle(p.ink2)
                Text(host.caption)
                    .font(.system(size: 10.5, weight: .medium))
                    .foregroundStyle(tint)
                    .padding(.horizontal, 6).padding(.vertical, 2)
                    .background(Capsule().fill(tint.opacity(p.light ? 0.11 : 0.16)))
                    .fixedSize()
            }
            .padding(.horizontal, 10)
            .frame(width: 324, height: 40)
            .background(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .fill(selected ? p.tileSelected : p.tile.opacity(0.65))
                    .overlay(
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .stroke(selected ? (host.signal == 3 ? p.alert.opacity(0.65) : p.brandBlue.opacity(0.58)) : p.line, lineWidth: selected ? 1 : 0.5)
                    )
            )
        }.buttonStyle(TidePress(324, 42)).help(host.name + " · " + host.caption)
            .accessibilityAddTraits(selected ? .isSelected : [])
    }

    private var deviceView: some View {
        let p = palette
        return VStack(spacing: 0) {
            HStack(spacing: 4) {
                Text("我的设备").font(.system(size: 12.5, weight: .medium)).foregroundStyle(p.ink2).padding(.leading, 2)
                Spacer()
                Button { store.historyOpen = true } label: {
                    HStack(spacing: 5) { Image(systemName: "clock.arrow.circlepath").font(.system(size: 11)); Text("记录") }
                }.buttonStyle(TidePress(58, 28)).accessibilityLabel("最近检查记录")
                Button { store.openInside(.fleet) } label: { Image(systemName: "plus").font(.system(size: 11.5, weight: .medium)) }
                    .buttonStyle(TidePress(28, 28, .icon)).help("添加设备或配对").accessibilityLabel("添加设备或配对")
            }.frame(height: 36)
            ScrollViewReader { proxy in
                ScrollView(.vertical, showsIndicators: (store.report?.hosts.count ?? 0) > 4) {
                    VStack(spacing: 3) {
                        ForEach(store.report?.hosts ?? []) { host in hostRow(host).id(host.id) }
                    }
                }.onReceive(store.$activeID) { id in
                    if let id { proxy.scrollTo(id, anchor: .center) }
                }
            }.frame(height: 174)
        }.frame(width: 324)
    }

    private var trace: some View {
        let p = palette
        return Canvas { ctx, size in
            var axis = Path()
            axis.move(to: CGPoint(x: 0, y: 18))
            axis.addLine(to: CGPoint(x: size.width, y: 18))
            ctx.stroke(axis, with: .color(p.ink3.opacity(0.45)), style: StrokeStyle(lineWidth: 0.6, dash: [1, 2]))
            var line = Path()
            var area = Path()
            var firstPt: CGPoint?
            var lastPt: CGPoint?
            let items = Array(store.samples.reversed())
            let denom = CGFloat(max(1, items.count - 1))
            let span = size.width - 6
            if items.count == 1, let only = items.first {
                let ratio = CGFloat(only.summary.healthy) / CGFloat(max(1, only.summary.total))
                let y = 18 - 14 * ratio
                let p0 = CGPoint(x: 3, y: y), p1 = CGPoint(x: size.width - 3, y: y)
                line.move(to: p0); line.addLine(to: p1)
                area.move(to: CGPoint(x: 3, y: 18)); area.addLine(to: p0); area.addLine(to: p1); area.addLine(to: CGPoint(x: size.width - 3, y: 18)); area.closeSubpath()
                firstPt = p1; lastPt = p0
            } else {
                for (i, sample) in items.enumerated() {
                    let ratio = CGFloat(sample.summary.healthy) / CGFloat(max(1, sample.summary.total))
                    let x = size.width - 3 - CGFloat(i) * span / denom
                    let pt = CGPoint(x: x, y: 18 - 14 * ratio)
                    if i == 0 {
                        line.move(to: pt)
                        area.move(to: CGPoint(x: pt.x, y: 18))
                        area.addLine(to: pt)
                        firstPt = pt
                    } else {
                        line.addLine(to: pt)
                        area.addLine(to: pt)
                    }
                    lastPt = pt
                }
            }
            if let lastPt, firstPt != nil {
                area.addLine(to: CGPoint(x: lastPt.x, y: 18))
                area.closeSubpath()
                ctx.fill(
                    area,
                    with: .linearGradient(
                        Gradient(colors: [p.brandBlue.opacity(0.28), p.brandBlue.opacity(0.02)]),
                        startPoint: CGPoint(x: 0, y: 4),
                        endPoint: CGPoint(x: 0, y: 18)
                    )
                )
            }
            ctx.stroke(line, with: .color(p.brandBlue.opacity(0.88)), style: StrokeStyle(lineWidth: 1.3, lineCap: .round, lineJoin: .round))
            if let pt = firstPt {
                ctx.fill(Path(ellipseIn: CGRect(x: pt.x - 2.2, y: pt.y - 2.2, width: 4.4, height: 4.4)), with: .color(p.brandBlue))
            }
        }.frame(width: 110, height: 20)
    }

    @ViewBuilder private var lowerSection: some View {
        let p = palette
        if busy {
            VStack(alignment: .leading, spacing: 10) {
                Text(store.phase == .ready ? "确认修复" : "修复设备").font(.system(size: 13, weight: .semibold)).foregroundStyle(p.ink)
                Text(store.dockNote).font(.system(size: 12)).foregroundStyle(p.ink2).lineLimit(4).help(store.dockNote)
                Spacer(minLength: 2)
                HStack {
                    Spacer()
                    if store.phase != .sent {
                        Button("取消", action: store.cancelRepair).buttonStyle(TidePress(56, 30))
                    }
                    if store.phase == .ready {
                        Button("确认修复", action: store.confirmRepair).buttonStyle(TidePress(102, 32, .record, color: 0xd91f37))
                    }
                }
            }
            .padding(.horizontal, 16).padding(.vertical, 10)
            .background(
                RoundedRectangle(cornerRadius: 14, style: .continuous)
                    .fill(p.tile)
                    .overlay(RoundedRectangle(cornerRadius: 14, style: .continuous).stroke(p.line, lineWidth: 0.6))
                    .padding(.horizontal, 16)
                    .padding(.vertical, 4)
            )
        } else if store.looksOpen {
            VStack(spacing: 10) {
                HStack {
                    Text("外观").font(.system(size: 13, weight: .medium)).foregroundStyle(p.ink)
                    Spacer()
                    // Cindy segmented Light / Dark pill switcher
                    HStack(spacing: 2) {
                        Button { store.isLightTheme = true } label: {
                            Text("暖纸").font(.system(size: 11, weight: store.isLightTheme ? .semibold : .regular))
                                .foregroundStyle(store.isLightTheme ? p.ink : p.ink2)
                                .padding(.horizontal, 9).padding(.vertical, 3)
                                .background(Capsule().fill(store.isLightTheme ? Color.white : .clear))
                        }.buttonStyle(.plain)
                        Button { store.isLightTheme = false } label: {
                            Text("暖炭").font(.system(size: 11, weight: !store.isLightTheme ? .semibold : .regular))
                                .foregroundStyle(!store.isLightTheme ? p.ink : p.ink2)
                                .padding(.horizontal, 9).padding(.vertical, 3)
                                .background(Capsule().fill(!store.isLightTheme ? p.ink.opacity(0.18) : .clear))
                        }.buttonStyle(.plain)
                    }
                    .padding(2)
                    .background(Capsule().fill(p.tile).overlay(Capsule().stroke(p.line, lineWidth: 0.6)))
                    Button("返回", action: store.toggleLooks).buttonStyle(TidePress(42, 26))
                }
                HStack(spacing: 0) {
                    ForEach(actorLabels.indices, id: \.self) { i in
                        Button {
                            store.headerActor = i
                            store.toggleLooks()
                        } label: {
                            VStack(spacing: 5) {
                                TidePortrait(actor: i, width: 42, running: false)
                                Text(actorLabels[i]).font(.system(size: 10.5)).lineLimit(1)
                                    .foregroundStyle(i == store.headerActor ? p.ink : p.ink2)
                            }
                        }.buttonStyle(TidePress(64, 88, i == store.headerActor ? .record : .bare, color: store.isLightTheme ? 0xdedbd4 : 0x353432))
                    }
                }
                Spacer(minLength: 0)
            }.padding(.horizontal, 16)
        } else if store.historyOpen {
            VStack(spacing: 6) {
                HStack {
                    Text("最近检查").font(.system(size: 13, weight: .medium)).foregroundStyle(p.ink)
                    Spacer()
                    trace
                    Spacer()
                    Button("返回") { store.historyOpen = false }.buttonStyle(TidePress(42, 28))
                }
                ScrollView {
                    VStack(spacing: 4) {
                        ForEach(Array(store.samples.reversed().enumerated()), id: \.offset) { i, sample in
                            HStack {
                                Text(i == 0 ? "本次检查" : "前 \(i) 次").foregroundStyle(p.ink)
                                Spacer()
                                Text("\(sample.summary.healthy) / \(sample.summary.total) 台通过").monospacedDigit().foregroundStyle(p.ink)
                                Text("· \(sample.elapsed_ms) ms").monospacedDigit().foregroundStyle(p.ink2)
                            }
                            .font(.system(size: 11.5))
                            .padding(.horizontal, 10).padding(.vertical, 6)
                            .background(RoundedRectangle(cornerRadius: 9, style: .continuous).fill(p.tile))
                        }
                    }
                }
            }.padding(.horizontal, 16)
        } else { deviceView }
    }

    private var tideFooter: some View {
        let p = palette
        return HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 3) {
                Text(identity).font(.system(size: 12.5, weight: .medium)).foregroundStyle(p.ink)
                Text(store.dockNote).font(.system(size: 11))
                    .foregroundStyle(store.active?.ok == false ? p.alert : p.ink2)
            }.lineLimit(1).help(store.dockNote)
            Spacer(minLength: 0)
            Button(action: store.repairOne) {
                HStack(spacing: 7) {
                    Text("一键修复")
                    Image(systemName: "chevron.right")
                        .font(.system(size: 10, weight: .bold))
                        .foregroundStyle(hasRepair ? p.crimson : p.ink2)
                }
                .frame(width: 106, height: 33)
                .background(
                    Group {
                        if !hasRepair {
                            Capsule()
                                .fill(p.ink.opacity(p.light ? 0.06 : 0.08))
                                .overlay(Capsule().stroke(p.line, lineWidth: 0.6))
                        }
                    }
                )
            }.buttonStyle(TidePress(106, 33, hasRepair ? .porcelain : .bare))
                .disabled(!hasRepair)
                .help(hasRepair ? "核对一台设备再修复" : alert ? "需先连接并取得修复授权" : "无需修复")
        }.padding(.horizontal, 16)
    }

    private var tideSettings: some View {
        let p = palette
        return VStack(spacing: 0) {
            HStack(spacing: 10) {
                Button(action: store.closeInside) {
                    HStack(spacing: 5) { Image(systemName: "chevron.left").font(.system(size: 11, weight: .medium)); Text("返回") }
                }.buttonStyle(TidePress(64, 30))
                Rectangle().fill(p.line).frame(width: 1, height: 15)
                Text("设置").font(.system(size: 12.5, weight: .medium)).foregroundStyle(p.ink2)
                Spacer()
                Menu { windowOptions } label: { Text("巡线台").font(.system(size: 12, weight: .medium)).foregroundStyle(p.ink2) }
                    .menuStyle(.borderlessButton).fixedSize().padding(.trailing, 14)
            }.frame(height: 44)
            Rectangle().fill(p.line).frame(height: 0.5)
            Group {
                if let url = store.insideURL {
                    InsidePanel(page: url, light: store.isLightTheme) {
                        if store.insideURL == url { store.panelFailed() }
                    }.id(url)
                } else if let message = store.panelFailure {
                    ScrollView {
                        Text(message).font(.system(size: 12)).foregroundStyle(p.ink2).padding(.vertical, 12)
                        if let notice = store.actionNotice { Text(notice).font(.system(size: 12)) }
                        setupTabView
                    }.padding(.horizontal, 16)
                } else {
                    Text("正在读取本机状态…").foregroundStyle(p.ink2).font(.system(size: 12))
                }
            }.frame(width: 356, height: 485.5)
        }.background(p.insideBg)
    }
}
