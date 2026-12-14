import AppKit
import Combine
import Foundation
import SwiftUI

// WardWidget.swift — Sanitized native macOS menu-bar & interactive desktop pet widget for workstation-net-kit.
// Supports both Standalone (1 machine) and optional Fleet (N machines via local ~/.config/workstation-net-kit/fleet.json).
// Key features & safeguards:
//   1. Strict single-instance guard via NSRunningApplication (never spawns duplicate HUDs/pets).
//   2. Two seamless modes in one window: Interactive Floating Desktop Pet <-> Frosted Status HUD Card.
//   3. Live animated chibi cyber-cat guardian mascot (floating bob, blinking, tail wag, pet-to-blush hearts, alert mood).
//   4. Adaptive polling: 30s when visible, 120s when hidden to menu bar (+ pauses animation when hidden), immediate refresh on reopen (>10s stale).
//   5. Zero side-effect verification via `/usr/bin/python3 bin/wnk-fleet-probe.py` (never invokes Tailscale.app).

struct FleetSummary: Decodable {
    var healthy: Int { max(0, ok - warnings) }
    let total: Int
    let ok: Int
    let warnings: Int
    let errors: Int
    let pending: Int?
    let offline: Int?
    let presentation: [String: Int]?
    var unconfigured: Int { presentation?["unconfigured"] ?? 0 }
    var hasErrors: Bool { errors > (offline ?? 0) + unconfigured }
}

struct FleetHost: Decodable, Identifiable {
    struct Facts: Decodable { let local: String }
    let presentation: Facts?
    var needsSetup: Bool { presentation?.local == "unconfigured" }
    var hasReadings: Bool { reachable && !needsSetup && presentation?.local != "unknown" }
    var urgency: Int { !reachable || !ok ? 0 : (status == "warn" ? 1 : 2) }
    let id: String
    let name: String
    let platform: String
    let reachable: Bool
    let ok: Bool
    let status: String
    let blocking_count: Int
    let warning_count: Int
    let port: Int
    let listening: Bool
    let controller_ok: Bool
    let runtime_mode: String
    let pinned_group: String
    let pinned_now: String?
    let pinned_target: String
    let pinned_ok: Bool
    let alive_nodes: Int
    let fail_closed_groups: Bool
    let router_kind: String
    let router_state: String
    let tailscale_installed: Bool
    let tailscale_source: String
    let tailscale_exit: Bool
    let remote_bypass_ok: Bool
    let ipv6_off: Bool
    let issues: [String]
    let elapsed_ms: Int
    let local: Bool?
    let access: String?
    let note: String?
    let brief: Bool?
    let action: String?
    let proof: String?
    var repairable: Bool {
        guard let proof, !ok, reachable, access == "local" || access == "paired",
              action == "start" || action == "restore" else { return false }
        return id.range(of: #"\A[A-Za-z0-9][A-Za-z0-9_.-]{0,62}\z"#, options: .regularExpression) != nil &&
            proof.range(of: #"\A[0-9a-f]{64}\z"#, options: .regularExpression) != nil
    }
}

struct FleetReport: Decodable {
    let partial: Bool?
    let mode: String
    let collected_at: Double
    let elapsed_ms: Int
    let summary: FleetSummary
    let hosts: [FleetHost]
}

struct GuardedAppConfig: Decodable {
    let label: String?
    let cmd: [String]?
}

struct LocalMachinePartial: Decodable {
    let guarded_app: GuardedAppConfig?
}

struct InstallPlan: Decodable {
    let component: String
    let method: String
    let auto_supported: Bool
    let cmd_display: String
    let url: String
    let note: String
}

struct DoctorItem: Decodable, Identifiable {
    let id: String
    let component: String
    let name: String
    let installed: Bool
    let ready: Bool
    let status: String
    let detail: String
    let install_plan: InstallPlan?
}

struct DoctorSummary: Decodable {
    let total: Int
    let ready: Int
    let all_ready: Bool
    let missing_installs: [String]
    let needs_vps: Bool
}

struct DoctorReport: Decodable {
    let platform: String
    let host: String
    let summary: DoctorSummary
    let items: [DoctorItem]
}

struct InstallResult: Decodable {
    let ok: Bool
    let manual_required: Bool?
    let component: String?
    let url: String?
    let cmd: String?
    let message: String?
}

enum PetMood {
    case loading
    case happy
    case warn
    case alert
}

let actorLabels = ["深海猫", "侧脸巡线员", "晴空巡线员", "灯塔", "星夜猫"]
#if WARD_PREVIEW
let sideBySide = true
#else
let sideBySide = false
#endif

@MainActor
final class WardStore: ObservableObject {
    enum Page: String { case overview, setup, fleet }
    @Published private(set) var insideURL: URL?
    @Published private(set) var panelFailure: String?
    private var panelProc: Process?
    private var panelInput: Pipe?
    var insidePID: Int32? { panelProc?.processIdentifier }
    @Published var headerActor: Int = {
        let actor = UserDefaults.standard.object(forKey: "wnk.ward.actor") as? Int ?? 1
        return actorLabels.indices.contains(actor) ? actor : 1
    }() {
        didSet {
            #if !WARD_SMOKE
            UserDefaults.standard.set(headerActor, forKey: "wnk.ward.actor")
            #endif
        }
    }
    @Published var isLightTheme: Bool = {
        #if WARD_SMOKE
        return false
        #else
        return UserDefaults.standard.bool(forKey: "wnk.ward.lightTheme")
        #endif
    }() {
        didSet {
            #if !WARD_SMOKE
            UserDefaults.standard.set(isLightTheme, forKey: "wnk.ward.lightTheme")
            #endif
        }
    }
    @Published var report: FleetReport?
    @Published var activeID: String?
    @Published var historyOpen = false
    private(set) var samples: [FleetReport] = []
    var active: FleetHost? {
        report?.hosts.first { $0.id == activeID } ?? report?.hosts.first
    }
    var ratio: Double? {
        guard let report, report.partial != true, report.summary.total > 0 else { return nil }
        return Double(report.summary.healthy) / Double(report.summary.total)
    }
    func choose(_ id: String) {
        guard phase == .idle else { return }
        activeID = id
        receipt = nil
        actionNotice = nil
        historyOpen = false
        looksOpen = false
    }
    @Published var isRefreshing = false
    @Published var lastUpdatedText = "巡检结界中…"
    @Published var actionNotice: String?
    @Published var actionIsError = false
    enum Phase { case idle, checking, ready, sent }
    @Published private(set) var phase: Phase = .idle
    @Published var looksOpen = false
    @Published private var receipt: String?
    private var input: Pipe?
    private var target: FleetHost?
    @Published var isPinned = true {
        didSet { onPinChanged?(isPinned) }
    }
    @Published var isPetMode: Bool = (UserDefaults.standard.object(forKey: "wnk.ward.petMode") as? Bool) ?? !sideBySide {
        didSet {
            #if !WARD_SMOKE
            UserDefaults.standard.set(isPetMode, forKey: "wnk.ward.petMode")
            #endif
            if isPetMode { cancelRepair(); closeInside(); historyOpen = false; looksOpen = false }
            onModeChanged?()
        }
    }
    @Published var isWindowVisible = true
    @Published var selectedTab = 0
    @Published var doctor: DoctorReport?
    @Published var isDoctorRefreshing = false
    @Published var installingComponent: String?
    @Published var guardedAppLabel: String?
    @Published var guardedAppCmd: [String] = []
    @Published var antifyInstalled = false

    // Interactive pet state
    @Published var isPetted = false
    @Published var petBubbleText: String?

    var onPinChanged: ((Bool) -> Void)?
    var onModeChanged: (() -> Void)?
    var onPinOpen: (() -> Void)?
    var panelSize: NSSize {
        if isPetMode { return NSSize(width: 264, height: 106) }
        return NSSize(width: 356, height: 530)
    }
    var onSummaryChanged: (() -> Void)?

    private let visibleInterval: TimeInterval = 30.0
    private let hiddenInterval: TimeInterval = 120.0
    private let staleThreshold: TimeInterval = 10.0
    var updateCaption: String {
        guard let report, report.partial != true else { return lastUpdatedText }
        let interval = isWindowVisible ? visibleInterval : hiddenInterval
        return lastUpdatedText + " · \(Int(interval))s"
    }

    private var timer: Timer?
    private var petResetWork: DispatchWorkItem?
    private var lastSuccessTime: Date?
    private var happyLineIndex = 0

    private let happyLines = [
        "这次检查通过啦，伸个懒腰吧。",
        "岬灯亮着，我在这里陪你。",
        "本机检查和出口实测分开记录哦。",
        "巡线结束，记得让眼睛歇一会儿。",
    ]

    var mood: PetMood {
        guard let s = report?.summary else { return isRefreshing ? .loading : .warn }
        if (s.pending ?? 0) > 0 && s.errors == 0 { return isRefreshing ? .loading : .warn }
        if s.hasErrors { return .alert }
        if s.errors > 0 || s.ok < s.total { return .warn }
        if s.warnings > 0 { return .warn }
        return .happy
    }

    var compactBadgeText: String {
        guard let s = report?.summary else { return isRefreshing ? "巡检中…" : "检查未完成" }
        if let pending = s.pending, pending > 0 {
            return "\(s.healthy)/\(s.total) · \(pending) \(isRefreshing ? "待返回" : "未完成")"
        }
        if s.hasErrors { return "\(s.healthy)/\(s.total) · 待处理" }
        if s.unconfigured == s.total { return "未配置" }
        if let offline = s.offline, offline > 0 { return "\(s.healthy)/\(s.total) · \(offline) 离线" }
        if s.unconfigured > 0 { return "\(s.healthy)/\(s.total) · \(s.unconfigured) 未配置" }
        if s.warnings > 0 { return "\(s.healthy)/\(s.total) 提醒" }
        return "\(s.healthy)/\(s.total) 检查通过"
    }

    func petMascot() {
        petResetWork?.cancel()
        isPetted = true
        switch mood {
        case .happy:
            if let doc = doctor, !doc.summary.all_ready {
                petBubbleText = "还有 \(doc.summary.total - doc.summary.ready) 项待配置，点「设置」查看。"
            } else {
                let line = happyLines[happyLineIndex % happyLines.count]
                happyLineIndex += 1
                petBubbleText = line
            }
        case .warn:
            if report == nil {
                petBubbleText = "没有收到检查结果，点刷新再试一次。"
            } else if report?.summary.unconfigured == report?.summary.total {
                petBubbleText = "打开「设置」，完成本机配置。"
            } else if (report?.summary.offline ?? 0) > 0 {
                petBubbleText = "有设备没有回应，稍后可以再刷新。"
            } else {
                petBubbleText = "有一处需要留意。点开看检查依据。"
            }
        case .alert:
            petBubbleText = "有检查未通过，点开看原因。"
        case .loading:
            petBubbleText = "还在等检查结果，稍等一下。"
        }
        let work = DispatchWorkItem { [weak self] in
            Task { @MainActor in
                self?.isPetted = false
                self?.petBubbleText = nil
            }
        }
        petResetWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 3.2, execute: work)
    }

    func start() {
        reloadLocalOptions()
        refresh()
        refreshDoctor()
        rescheduleTimer()
    }

    func stop() {
        cancelRepair()
        closeInside()
        timer?.invalidate()
        timer = nil
        petResetWork?.cancel()
    }

    func setWindowVisible(_ visible: Bool) {
        if !visible { cancelRepair(); closeInside() }
        isWindowVisible = visible
        rescheduleTimer()
        if visible {
            let stale = lastSuccessTime.map { Date().timeIntervalSince($0) > staleThreshold } ?? true
            if stale {
                refresh()
            }
        }
    }

    private func rescheduleTimer() {
        timer?.invalidate()
        let interval = isWindowVisible ? visibleInterval : hiddenInterval
        timer = Timer.scheduledTimer(withTimeInterval: interval, repeats: true) { [weak self] _ in
            Task { @MainActor in
                self?.refresh()
            }
        }
    }

    private static func resolveRepoDir() -> String? {
        let fm = FileManager.default
        var candidates: [String] = []
        if let envRepo = ProcessInfo.processInfo.environment["WNK_REPO_DIR"], !envRepo.isEmpty {
            candidates.append(envRepo)
        }
        if let resources = Bundle.main.resourceURL {
            candidates.append(resources.appendingPathComponent("kit").path)
        }
        if let plistRepo = Bundle.main.object(forInfoDictionaryKey: "WNKRepoDir") as? String, !plistRepo.isEmpty {
            candidates.append(plistRepo)
        }
        let home = NSHomeDirectory()
        candidates.append("\(home)/.local/share/workstation-net-kit")
        candidates.append("\(home)/workstation-net-kit")
        candidates.append("\(home)/projects/workstation-net-kit")
        return candidates.first(where: { fm.isReadableFile(atPath: ($0 as NSString).appendingPathComponent("bin/wnk-fleet-probe.py")) })
    }

    private static func art(_ file: String, _ width: Int, _ height: Int) -> NSImage? {
        guard let folder = resolveRepoDir(),
              let image = NSImage(contentsOfFile: folder + "/widgets/" + file),
              let bitmap = image.representations.first,
              bitmap.pixelsWide == width, bitmap.pixelsHigh == height else { return nil }
        return image
    }
    static let poses = art("ward-poses.png", 512, 512 * actorLabels.count)
    static let pin = art("ward-pin.png", 132, 160)
    private static func resolveConfigPath() -> String {
        if let envCfg = ProcessInfo.processInfo.environment["WNK_CONFIG"], !envCfg.isEmpty {
            return (envCfg as NSString).expandingTildeInPath
        }
        return "\(NSHomeDirectory())/.config/workstation-net-kit/machine.json"
    }

    func reloadLocalOptions() {
        antifyInstalled = FileManager.default.fileExists(atPath: "/Applications/Antify.app")
        let cfgPath = Self.resolveConfigPath()
        if let data = FileManager.default.contents(atPath: cfgPath),
           let parsed = try? JSONDecoder().decode(LocalMachinePartial.self, from: data),
           let ga = parsed.guarded_app,
           let cmd = ga.cmd, !cmd.isEmpty {
            guardedAppLabel = ga.label ?? "Safe Launch App"
            guardedAppCmd = cmd
        } else {
            guardedAppLabel = nil
            guardedAppCmd = []
        }
    }

    // Finder launches have a minimal PATH. Never resolve Python against the current directory.
    nonisolated private static var pythonExecutable: URL {
        let candidates = ["/usr/bin/python3", "/opt/homebrew/bin/python3", "/usr/local/bin/python3"]
        let path = candidates.first { FileManager.default.isExecutableFile(atPath: $0) }
        return URL(fileURLWithPath: path ?? candidates[0])
    }

    var candidates: [FleetHost] {
        guard !sideBySide, phase == .idle, !isRefreshing, installingComponent == nil,
              let report, report.partial != true else { return [] }
        return report.hosts.filter(\.repairable)
    }

    var dockNote: String {
        if phase != .idle, let host = target {
            if phase == .checking { return host.name + " · 正在核对故障…" }
            if phase == .sent { return host.name + " · 正在修复并复查…" }
            return host.name + (host.action == "start" ? " · 启动已停止的代理服务？" : " · 恢复上次的网络与浏览器设置？")
        }
        if let receipt { return receipt }
        if let notice = actionNotice { return notice }
        if isRefreshing { return "正在连接设备…" }
        if sideBySide { return "独立试用 · 不操作日用设备" }
        guard let host = active, report?.partial != true else { return "检查未完成，请重新连接。" }
        if host.needsSetup { return "请在设置中完成本机配置。" }
        if !host.reachable { return "未连接，请检查设备状态。" }
        if host.ok && host.status != "warn" { return "检查通过，无需修复" }
        return host.note ?? "需要本机检查。"
    }

    func openCat() {
        isPetMode = false
        if lastSuccessTime.map({ Date().timeIntervalSince($0) > staleThreshold }) ?? true { refresh() }
    }

    func connectDevices() {
        guard phase == .idle, !isRefreshing else { return }
        receipt = nil
        actionNotice = nil
        selectedTab = 0
        looksOpen = false
        historyOpen = false
        refresh()
    }

    func toggleLooks() {
        guard phase == .idle else { return }
        selectedTab = 0
        historyOpen = false
        looksOpen.toggle()
    }

    func repairOne() {
        guard phase == .idle else { return }
        selectedTab = 0
        looksOpen = false
        receipt = nil
        let eligible = candidates
        historyOpen = false
        if eligible.count == 1 { prepareRepair(eligible[0]) }
        else if let host = active, host.repairable { prepareRepair(host) }
        else if !eligible.isEmpty { receipt = "请先选择需要修复的设备。" }
    }

    func prepareRepair(_ host: FleetHost) {
        guard let proof = host.proof, let repo = Self.resolveRepoDir(), !isPetMode, isWindowVisible,
              candidates.contains(where: { $0.id == host.id && $0.proof == proof }) else { return }
        let proc = Process(), output = Pipe(), channel = Pipe()
        proc.executableURL = Self.pythonExecutable
        proc.arguments = ["-B", repo + "/bin/wnk-dock.py", "--config", Self.resolveConfigPath(),
                          "--repair", host.id, proof]
        proc.standardOutput = output
        proc.standardInput = channel
        proc.standardError = FileHandle.nullDevice
        do { try proc.run() } catch { receipt = "暂时无法核对故障，请重新连接"; return }
        input = channel
        target = host
        activeID = host.id
        historyOpen = false
        looksOpen = false
        phase = .checking
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var buffer = Data(), result = ""
            let reader = output.fileHandleForReading
            // The helper keeps its stdout open after 'ready'. Do not wait
            // for a full buffer while it is waiting for the user's choice.
            while true {
                let data = reader.availableData
                if data.isEmpty { break }
                buffer.append(data)
                if buffer.count > 128 { break }
                while let newline = buffer.firstIndex(of: 10) {
                    let line = String(decoding: buffer[..<newline], as: UTF8.self)
                    buffer.removeSubrange(...newline)
                    if line == "ready" {
                        DispatchQueue.main.async { [weak self] in
                            guard let self, self.input === channel, self.phase == .checking else { return }
                            if self.isWindowVisible && !self.isPetMode { self.phase = .ready }
                            else { self.cancelRepair() }
                        }
                    } else { result = line }
                }
            }
            proc.waitUntilExit()
            let reply = proc.terminationStatus == 0 ? result : ""
            DispatchQueue.main.async { [weak self] in
                guard let self, self.input === channel else { return }
                let sent = self.phase == .sent
                try? channel.fileHandleForWriting.close()
                self.input = nil
                self.target = nil
                let summary: String
                switch reply {
                case "verified" where sent: summary = "修复完成，复查通过"
                case "stale": summary = "状态已变，请重新检查"
                case "expired": summary = "确认已过期，未执行"
                case "failed": summary = "修复未完成"
                case "incomplete": summary = "复查仍有问题，请在设备上检查"
                case "cancelled": summary = "已取消"
                default: summary = sent ? "结果未确认，请先复查，不要重复提交" : "预检未完成，未执行"
                }
                self.receipt = host.name + " · " + summary
                self.phase = .idle
                self.refresh()
            }
        }
    }

    func confirmRepair() {
        guard phase == .ready, isWindowVisible, !isPetMode, let input else { return }
        phase = .sent
        try? input.fileHandleForWriting.write(contentsOf: Data("confirm\n".utf8))
        try? input.fileHandleForWriting.close()
    }

    func cancelRepair() {
        guard phase == .ready || phase == .checking else { return }
        try? input?.fileHandleForWriting.close()
        input = nil
        target = nil
        receipt = "已取消，未作更改"
        phase = .idle
    }

    func refresh() {
        guard !isRefreshing, phase == .idle else { return }
        reloadLocalOptions()
        guard let repoDir = Self.resolveRepoDir() else {
            report = nil
            onSummaryChanged?()
            lastUpdatedText = "未找到本机检查程序"
            actionIsError = true
            actionNotice = "请核对工作站工具的安装位置。"
            return
        }
        let scriptPath = (repoDir as NSString).appendingPathComponent("bin/wnk-fleet-probe.py")
        let cfgPath = Self.resolveConfigPath()
        isRefreshing = true

        DispatchQueue.global(qos: .utility).async { [weak self] in
            let proc = Process()
            proc.executableURL = Self.pythonExecutable
            proc.arguments = ["-B", scriptPath, "--config", cfgPath, "--progress"] + (sideBySide ? [] : ["--dock"])
            let output = Pipe()
            proc.standardOutput = output
            proc.standardError = FileHandle.nullDevice
            proc.standardInput = FileHandle.nullDevice
            let watchdog = DispatchWorkItem {
                if proc.isRunning { proc.terminate() }
            }
            var didStart = false
            var final: FleetReport?
            var local: FleetReport?
            do {
                try proc.run()
                didStart = true
                DispatchQueue.global(qos: .utility).asyncAfter(deadline: .now() + 22, execute: watchdog)
                defer { watchdog.cancel() }
                let decoder = JSONDecoder()
                var buffer = Data()
                while true {
                    let chunk = output.fileHandleForReading.availableData
                    if chunk.isEmpty { break }
                    buffer.append(chunk)
                    while let end = buffer.firstIndex(of: 10) {
                        let row = try decoder.decode(FleetReport.self, from: buffer[..<end])
                        buffer.removeSubrange(...end)
                        let pending = row.summary.pending ?? 0
                        guard !row.hosts.isEmpty, pending >= 0, final == nil,
                              row.summary.total >= row.hosts.count, row.summary.total - row.hosts.count == pending,
                              row.summary.ok >= 0, row.summary.ok <= row.hosts.count,
                              row.summary.errors == row.hosts.count - row.summary.ok,
                              (row.partial == true) == (pending > 0) else {
                            throw CocoaError(.fileReadCorruptFile)
                        }
                        if pending == 0 {
                            final = row
                        } else {
                            local = row
                            DispatchQueue.main.async { [weak self] in
                                guard let self, self.isRefreshing else { return }
                                if self.report == nil || self.report?.partial == true { self.report = row }
                                self.lastUpdatedText = "已收到本机结果，等待其他设备…"
                                self.onSummaryChanged?()
                            }
                        }
                    }
                }
                proc.waitUntilExit()
                if proc.terminationStatus != 0 || !buffer.isEmpty { final = nil }
            } catch {
                if proc.isRunning { proc.terminate() }
                final = nil
            }

            DispatchQueue.main.async { [weak self, final, local, didStart] in
                guard let self else { return }
                self.isRefreshing = false
                self.report = final ?? local
                if let final {
                    let now = Date()
                    self.lastSuccessTime = now
                    let prior = self.samples.last
                    self.samples.append(final)
                    if self.samples.count > 18 { self.samples.removeFirst() }
                    let previous = final.hosts.first { $0.id == self.activeID }
                    let fault = final.hosts.first(where: { $0.repairable }) ?? final.hosts.first(where: { !$0.ok })
                    let fresh = fault != nil && prior?.hosts.contains(where: { !$0.ok && $0.id == fault?.id }) != true
                    if previous == nil || (fresh && previous?.ok == true) {
                        self.activeID = (fault ?? final.hosts.first)?.id
                    }
                    let fmt = DateFormatter()
                    fmt.dateFormat = "HH:mm:ss"
                    self.lastUpdatedText = "\(fmt.string(from: now)) · \(final.elapsed_ms)ms"
                } else if !didStart {
                    self.lastUpdatedText = "检查程序未能启动，请核对 Python"
                } else {
                    self.lastUpdatedText = local == nil ? "未收到有效报告，请刷新" : "部分设备未返回，保留本机结果"
                }
                self.onSummaryChanged?()
            }
        }
    }

    func launchGuardedApp() {
        guard !guardedAppCmd.isEmpty, let repoDir = Self.resolveRepoDir() else { return }
        let guardScript = (repoDir as NSString).appendingPathComponent("bin/wnk-app-guard.py")
        let cfgPath = Self.resolveConfigPath()
        let cmd = guardedAppCmd
        let label = guardedAppLabel ?? "App"

        actionIsError = false
        actionNotice = "正在校验防漏门禁后再启动 \(label)…"

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let proc = Process()
            proc.executableURL = Self.pythonExecutable
            proc.arguments = [guardScript, "--config", cfgPath, "--"] + cmd
            let outPipe = Pipe()
            let errPipe = Pipe()
            proc.standardOutput = outPipe
            proc.standardError = errPipe
            proc.standardInput = FileHandle.nullDevice

            var failed = false
            var msg = ""
            do {
                try proc.run()
                let outData = outPipe.fileHandleForReading.readDataToEndOfFile()
                let errData = errPipe.fileHandleForReading.readDataToEndOfFile()
                proc.waitUntilExit()
                failed = proc.terminationStatus != 0
                let outStr = String(data: outData, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                let errStr = String(data: errData, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
                msg = failed ? (errStr.isEmpty ? "已由防漏门禁拦截" : errStr) : (outStr.isEmpty ? "已安全启动 \(label)" : outStr)
            } catch {
                failed = true
                msg = error.localizedDescription
            }

            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.actionIsError = failed
                self.actionNotice = msg
                self.refresh()
            }
        }
    }

    func openAntify() {
        let url = URL(fileURLWithPath: "/Applications/Antify.app")
        if FileManager.default.fileExists(atPath: url.path) {
            NSWorkspace.shared.openApplication(at: url, configuration: NSWorkspace.OpenConfiguration())
            actionIsError = false
            actionNotice = "已打开 Antify（请确认顽固 App 走 HTTP 上游并开启 Kill Switch）"
        } else {
            actionIsError = true
            actionNotice = "未找到 /Applications/Antify.app"
        }
    }

    func refreshDoctor() {
        guard !isDoctorRefreshing else { return }
        guard let repoDir = Self.resolveRepoDir() else { doctor = nil; return }
        let scriptPath = (repoDir as NSString).appendingPathComponent("bin/wnk-env.py")
        guard FileManager.default.isReadableFile(atPath: scriptPath) else { doctor = nil; return }
        let cfgPath = Self.resolveConfigPath()
        isDoctorRefreshing = true

        DispatchQueue.global(qos: .utility).async { [weak self] in
            let proc = Process()
            proc.executableURL = Self.pythonExecutable
            proc.arguments = ["-B", scriptPath, "doctor", "--config", cfgPath]
            let output = Pipe()
            proc.standardOutput = output
            proc.standardError = FileHandle.nullDevice
            proc.standardInput = FileHandle.nullDevice
            let watchdog = DispatchWorkItem {
                if proc.isRunning { proc.terminate() }
            }
            var decoded: DoctorReport?
            do {
                try proc.run()
                DispatchQueue.global(qos: .utility).asyncAfter(deadline: .now() + 15, execute: watchdog)
                defer { watchdog.cancel() }
                let data = output.fileHandleForReading.readDataToEndOfFile()
                proc.waitUntilExit()
                if proc.terminationStatus == 0 {
                    let report = try JSONDecoder().decode(DoctorReport.self, from: data)
                    if !report.items.isEmpty && report.items.count == report.summary.total { decoded = report }
                }
            } catch { decoded = nil }

            DispatchQueue.main.async { [weak self, decoded] in
                self?.isDoctorRefreshing = false
                self?.doctor = decoded
            }
        }
    }

    func installComponent(_ item: DoctorItem) {
        guard installingComponent == nil else { return }
        guard let plan = item.install_plan else { return }
        if !plan.auto_supported {
            if !plan.cmd_display.isEmpty {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(plan.cmd_display, forType: .string)
            }
            if !plan.url.isEmpty, let url = URL(string: plan.url) {
                NSWorkspace.shared.open(url)
                actionIsError = false
                actionNotice = "已打开 \(item.name) 官方下载页，并复制命令到剪贴板"
            } else {
                actionIsError = false
                actionNotice = "已复制安装命令：\(plan.cmd_display)"
            }
            return
        }

        guard let repoDir = Self.resolveRepoDir() else { return }
        let scriptPath = (repoDir as NSString).appendingPathComponent("bin/wnk-env.py")
        let cfgPath = Self.resolveConfigPath()
        let comp = item.component
        let label = item.name
        installingComponent = comp
        actionIsError = false
        actionNotice = "正在通过官方源执行 \(label) 安装，请稍候…"

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let proc = Process()
            proc.executableURL = Self.pythonExecutable
            proc.arguments = ["-B", scriptPath, "install", comp, "--config", cfgPath]
            let outPipe = Pipe()
            let errPipe = Pipe()
            proc.standardOutput = outPipe
            proc.standardError = errPipe
            proc.standardInput = FileHandle.nullDevice

            var outData = Data()
            var errMsg = ""
            do {
                try proc.run()
                outData = outPipe.fileHandleForReading.readDataToEndOfFile()
                let errData = errPipe.fileHandleForReading.readDataToEndOfFile()
                proc.waitUntilExit()
                errMsg = String(data: errData, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            } catch {
                errMsg = error.localizedDescription
            }

            let parsed = try? JSONDecoder().decode(InstallResult.self, from: outData)
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.installingComponent = nil
                if let parsed {
                    self.actionIsError = !parsed.ok
                    self.actionNotice = parsed.message ?? (parsed.ok ? "\(label) 安装完成" : "\(label) 安装未完成")
                } else {
                    self.actionIsError = true
                    self.actionNotice = errMsg.isEmpty ? "\(label) 安装失败，请查看终端输出" : errMsg
                }
                self.refreshDoctor()
                self.refresh()
            }
        }
    }

    func closeInside() {
        guard selectedTab == 1 || panelProc != nil else { return }
        releasePanel()
        selectedTab = 0
        panelFailure = nil
    }

    private func releasePanel() {
        insideURL = nil
        panelProc = nil
        panelInput?.fileHandleForWriting.closeFile()
        panelInput = nil
    }

    func panelFailed() {
        guard selectedTab == 1 else { return }
        releasePanel()
        panelFailure = "本机面板暂时不可用，请返回后重试。"
    }

    func openInside(_ section: Page = .overview) {
        guard phase == .idle, selectedTab == 0, !isPetMode else { return }
        historyOpen = false
        looksOpen = false
        selectedTab = 1
        guard let repo = Self.resolveRepoDir() else { panelFailed(); return }
        let cfg = Self.resolveConfigPath()
        let proc = Process(), owner = Pipe(), output = Pipe()
        proc.executableURL = Self.pythonExecutable
        var args = ["-B", repo + "/bin/wnk-ui.py", "--embedded", "--config", cfg]
        if sideBySide {
            args += ["--state-dir", (cfg as NSString).deletingLastPathComponent + "/recovery"]
        }
        proc.arguments = args
        proc.standardInput = owner
        proc.standardOutput = output
        proc.standardError = FileHandle.nullDevice
        proc.terminationHandler = { [weak self] ended in
            DispatchQueue.main.async {
                if self?.panelProc === ended { self?.panelFailed() }
            }
        }
        panelProc = proc
        panelInput = owner
        do { try proc.run() } catch { panelFailed(); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + 12) { [weak self] in
            if self?.panelProc === proc && self?.insideURL == nil { self?.panelFailed() }
        }
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let line = String(data: output.fileHandleForReading.availableData, encoding: .ascii) ?? ""
            let fields = line.dropLast().split(separator: " ", omittingEmptySubsequences: false)
            DispatchQueue.main.async { [weak self] in
                guard let self, self.panelProc === proc else { return }
                guard proc.isRunning, line.last == "\n", fields.count == 3,
                      fields[0] == "WNK-EMBED/1", fields[1] == String(proc.processIdentifier),
                      let port = UInt16(fields[2]), port > 0, String(port) == fields[2] else {
                    self.panelFailed()
                    return
                }
                let mode = self.isLightTheme ? "light" : "dark"
                self.insideURL = URL(string:"http://127.0.0.1:\(port)/?panel=1&role=\(self.headerActor)&mode=\(mode)#\(section.rawValue)")
            }
        }
    }
}

// MARK: - Cute Animated Chibi Cyber-Cat Spirit Mascot ("Kekkai-Neko")

private struct WardPress: ButtonStyle {
    @Environment(\.accessibilityReduceMotion) private var reduced
    @Environment(\.isEnabled) private var enabled
    @State private var hovering = false

    func makeBody(configuration: Configuration) -> some View {
        let scale: CGFloat = reduced || !enabled ? 1 : configuration.isPressed ? 0.94 : hovering ? 1.035 : 1
        return configuration.label
            .opacity(enabled ? 1 : 0.5)
            .scaleEffect(scale)
            .overlay(alignment: .topTrailing) {
                if !reduced && enabled, let pin = WardStore.pin {
                    Image(nsImage: pin).resizable().scaledToFit().frame(width: 15, height: 18)
                        .offset(x: 5, y: -7).allowsHitTesting(false).accessibilityHidden(true)
                        .opacity(configuration.isPressed ? 1 : 0)
                }
            }
            .animation(reduced ? nil : .spring(response: 0.22, dampingFraction: 0.72), value: scale)
            .onHover { hovering = $0 }
    }
}

struct WardMascotView: View {
    let mood: PetMood
    let isPetted: Bool
    let isRefreshing: Bool
    let isActive: Bool
    let size: CGFloat
    let onTap: () -> Void
    var actor: Int = 0

    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var heartFloat = false
    @State private var look = CGPoint.zero

    static func gaze(_ point: CGPoint, size: CGFloat) -> CGPoint {
        CGPoint(x: max(-1, min(1, 2 * point.x / size - 1)),
                y: max(-1, min(1, 2 * point.y / size - 1)))
    }

    private var haloColor: Color {
        switch mood {
        case .happy: return Color(red: 0.16, green: 0.80, blue: 0.56)
        case .warn: return Color(red: 0.96, green: 0.62, blue: 0.12)
        case .alert: return Color(red: 0.95, green: 0.28, blue: 0.42)
        case .loading: return Color(red: 0.22, green: 0.74, blue: 0.97)
        }
    }

    private var sakuraColor: Color { Color(red: 0.96, green: 0.46, blue: 0.69) }
    private var cyanAccent: Color { Color(red: 0.22, green: 0.74, blue: 0.97) }
    private var furColor: Color { Color(red: 0.99, green: 0.97, blue: 0.95) }
    private var inkColor: Color { Color(red: 0.13, green: 0.18, blue: 0.29) }

    var body: some View {
        let moving = isActive && !reduceMotion
        Button(action: onTap) {
            TimelineView(.animation(minimumInterval: 0.11, paused: !moving)) { tick in
                mascot(at: moving ? tick.date.timeIntervalSinceReferenceDate : 0)
            }
            .frame(width: size, height: size)
            .contentShape(Circle())
        }
        .buttonStyle(WardPress())
        .accessibilityLabel(WardStore.poses == nil ? "和岬灯猫打招呼" : actorLabels[actor] + " · 点击互动")
        .onContinuousHover { phase in
            guard moving else { look = .zero; return }
            switch phase {
            case .active(let point): look = Self.gaze(point, size: size)
            case .ended: look = .zero
            }
        }
        .onBoolChange(moving) { if !$0 { look = .zero } }
        .onBoolChange(isPetted) { petted in
            heartFloat = false
            if petted && moving {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.03) { heartFloat = true }
            }
        }
    }

    private func mascot(at t: Double) -> some View {
        let swing = sin(t * .pi / 1.8)
        let bob = sin(t * .pi / 2.4)
        let isBlinking = mood != .alert && t.truncatingRemainder(dividingBy: 4.1) > 3.92
        let rotation = isRefreshing ? t.truncatingRemainder(dividingBy: 2.2) * 360 / 2.2 : swing * 12
        return ZStack {
            // Soft outer guardian aura
            Circle()
                .fill(haloColor.opacity(mood == .alert ? 0.24 : 0.15))
                .frame(width: size * 0.96, height: size * 0.96)
                .scaleEffect(1 + bob * 0.04)

            // Dashed hex/ring guardian halo
            Circle()
                .stroke(
                    haloColor.opacity(0.75),
                    style: StrokeStyle(lineWidth: max(1.3, size * 0.022), dash: [size * 0.08, size * 0.05])
                )
                .frame(width: size * 0.90, height: size * 0.90)
                .rotationEffect(.degrees(rotation))

            // One pose sheet, rendered from the same rigs as the interactive panel.
            // No new timers. Keep the original vector art for a missing sheet.
            Canvas { ctx, canvasSize in
                let w = canvasSize.width
                let h = canvasSize.height
                let s = min(w, h) / 100.0
                if let sheet = WardStore.poses {
                    let ix = Int(look.x.rounded()) + 1, iy = Int(look.y.rounded()) + 1
                    let index = reduceMotion || !isActive ? 15 : isPetted ? 12 + ix : isBlinking ? 9 + ix : iy * 3 + ix
                    let tile = index + actor * 16
                    let d = 80 * s
                    ctx.translateBy(x: w / 2, y: h / 2)
                    if isActive && !reduceMotion { ctx.rotate(by: .degrees(look.x * 5)) }
                    ctx.clip(to: Path(ellipseIn: CGRect(x: -d/2, y: -d/2, width: d, height: d)))
                    ctx.draw(Image(nsImage: sheet), in: CGRect(x: -(CGFloat(tile%4)+0.5)*d,
                        y: -(CGFloat(tile/4)+0.5)*d, width: d*4, height: d*CGFloat(4*actorLabels.count)))
                    return
                }
                let ox = (w - 100 * s) / 2
                let oy = (h - 100 * s) / 2
                func pt(_ x: CGFloat, _ y: CGFloat) -> CGPoint { CGPoint(x: ox + x * s, y: oy + y * s) }
                func rect(_ x: CGFloat, _ y: CGFloat, _ rw: CGFloat, _ rh: CGFloat) -> CGRect {
                    CGRect(x: ox + x * s, y: oy + y * s, width: rw * s, height: rh * s)
                }

                // 1. Swaying cat tail
                var tail = Path()
                let tailTipX: CGFloat = 84 + 4 * swing
                let tailTipY: CGFloat = 57 - 3 * swing
                tail.move(to: pt(66, 77))
                tail.addQuadCurve(to: pt(tailTipX, tailTipY), control: pt(85, 76))
                ctx.stroke(tail, with: .color(furColor), style: StrokeStyle(lineWidth: 7 * s, lineCap: .round))
                ctx.stroke(tail, with: .color(inkColor.opacity(0.65)), style: StrokeStyle(lineWidth: 1.5 * s, lineCap: .round))

                // 2. Plump sitting body
                let bodyPath = Path(roundedRect: rect(31, 61, 38, 28), cornerRadius: 14 * s)
                ctx.fill(bodyPath, with: .color(furColor))
                ctx.stroke(bodyPath, with: .color(inkColor.opacity(0.75)), lineWidth: 1.8 * s)

                // Turn the head around the collar, independently from the body.
                let bodyContext = ctx
                let gaze = isActive && !reduceMotion ? look : .zero
                ctx.translateBy(x: ox + (50 + gaze.x) * s, y: oy + (64 + gaze.y) * s)
                ctx.rotate(by: .degrees(gaze.x * 5))
                ctx.translateBy(x: -ox - 50 * s, y: -oy - 64 * s)

                // 3. Cat ears (left & right)
                var leftEar = Path()
                leftEar.move(to: pt(26, 40))
                leftEar.addLine(to: pt(22, 16))
                leftEar.addLine(to: pt(43, 27))
                leftEar.closeSubpath()
                ctx.fill(leftEar, with: .color(furColor))
                ctx.stroke(leftEar, with: .color(inkColor.opacity(0.8)), style: StrokeStyle(lineWidth: 1.8 * s, lineJoin: .round))

                var leftInner = Path()
                leftInner.move(to: pt(27.5, 36))
                leftInner.addLine(to: pt(25.5, 22))
                leftInner.addLine(to: pt(38, 29))
                leftInner.closeSubpath()
                ctx.fill(leftInner, with: .color(sakuraColor.opacity(0.65)))

                var rightEar = Path()
                rightEar.move(to: pt(74, 40))
                rightEar.addLine(to: pt(78, 16))
                rightEar.addLine(to: pt(57, 27))
                rightEar.closeSubpath()
                ctx.fill(rightEar, with: .color(furColor))
                ctx.stroke(rightEar, with: .color(inkColor.opacity(0.8)), style: StrokeStyle(lineWidth: 1.8 * s, lineJoin: .round))

                var rightInner = Path()
                rightInner.move(to: pt(72.5, 36))
                rightInner.addLine(to: pt(74.5, 22))
                rightInner.addLine(to: pt(62, 29))
                rightInner.closeSubpath()
                ctx.fill(rightInner, with: .color(sakuraColor.opacity(0.65)))

                // 4. Chibi rounded head
                let headPath = Path(ellipseIn: rect(21, 24, 58, 46))
                ctx.fill(headPath, with: .color(furColor))
                ctx.stroke(headPath, with: .color(inkColor.opacity(0.82)), lineWidth: 1.9 * s)

                // Cyber hair-clip charm on left temple
                var clip1 = Path()
                clip1.move(to: pt(63, 28))
                clip1.addLine(to: pt(72, 26))
                clip1.addLine(to: pt(68, 33))
                clip1.closeSubpath()
                ctx.fill(clip1, with: .color(cyanAccent))

                // 5. Tactical cyan ribbon & sakura bell charm at neck
                let scarf = Path(roundedRect: rect(34, 64, 32, 7), cornerRadius: 3.5 * s)
                ctx.fill(scarf, with: .color(cyanAccent))
                let bell = Path(ellipseIn: rect(46, 67, 8, 8))
                ctx.fill(bell, with: .color(sakuraColor))
                ctx.stroke(bell, with: .color(.white.opacity(0.85)), lineWidth: 1 * s)

                // 6. Rosy cheek blush
                let blushAlpha: Double = isPetted ? 0.65 : 0.36
                ctx.fill(Path(ellipseIn: rect(27, 51, 9, 4.8)), with: .color(sakuraColor.opacity(blushAlpha)))
                ctx.fill(Path(ellipseIn: rect(64, 51, 9, 4.8)), with: .color(sakuraColor.opacity(blushAlpha)))

                // 7. Expressive anime eyes
                let headContext = ctx
                ctx.translateBy(x: gaze.x * 1.7 * s, y: gaze.y * 1.3 * s)
                if isPetted || isBlinking {
                    // Happy smiling ^ ^ eyes
                    var le = Path()
                    le.move(to: pt(33, 47))
                    le.addQuadCurve(to: pt(43, 47), control: pt(38, 40.5))
                    ctx.stroke(le, with: .color(inkColor), style: StrokeStyle(lineWidth: 2.3 * s, lineCap: .round))

                    var re = Path()
                    re.move(to: pt(57, 47))
                    re.addQuadCurve(to: pt(67, 47), control: pt(62, 40.5))
                    ctx.stroke(re, with: .color(inkColor), style: StrokeStyle(lineWidth: 2.3 * s, lineCap: .round))
                } else if mood == .alert {
                    // Determined / worried > < alert eyes
                    var le = Path()
                    le.move(to: pt(33, 42))
                    le.addLine(to: pt(42, 46))
                    le.addLine(to: pt(33, 50))
                    ctx.stroke(le, with: .color(inkColor), style: StrokeStyle(lineWidth: 2.3 * s, lineCap: .round, lineJoin: .round))

                    var re = Path()
                    re.move(to: pt(67, 42))
                    re.addLine(to: pt(58, 46))
                    re.addLine(to: pt(67, 50))
                    ctx.stroke(re, with: .color(inkColor), style: StrokeStyle(lineWidth: 2.3 * s, lineCap: .round, lineJoin: .round))
                } else {
                    // Big glossy anime eyes with iris tint + double catchlight
                    for cx in [38.0, 62.0] {
                        ctx.fill(Path(ellipseIn: rect(cx - 4.4, 41.2, 8.8, 10.2)), with: .color(inkColor))
                        ctx.fill(Path(ellipseIn: rect(cx - 2.9, 46.2, 5.8, 4.2)), with: .color(haloColor.opacity(0.85)))
                        ctx.fill(Path(ellipseIn: rect(cx - 2.3, 42.3, 2.8, 2.8)), with: .color(.white))
                        ctx.fill(Path(ellipseIn: rect(cx + 0.9, 47.2, 1.5, 1.5)), with: .color(.white.opacity(0.9)))
                    }
                }

                ctx = headContext
                // 8. Cute cat mouth (ω when happy/normal, small o when alert)
                if mood == .alert && !isPetted {
                    ctx.stroke(Path(ellipseIn: rect(47.2, 54, 5.6, 4.6)), with: .color(inkColor), lineWidth: 1.7 * s)
                } else {
                    var mouth = Path()
                    mouth.move(to: pt(44.5, 54.5))
                    mouth.addQuadCurve(to: pt(50, 54.5), control: pt(47.2, 58.2))
                    mouth.addQuadCurve(to: pt(55.5, 54.5), control: pt(52.8, 58.2))
                    ctx.stroke(mouth, with: .color(inkColor), style: StrokeStyle(lineWidth: 1.7 * s, lineCap: .round, lineJoin: .round))
                }

                ctx = bodyContext
                // 9. Tiny paws tucked in front
                ctx.fill(Path(ellipseIn: rect(36, 78, 9, 6.5)), with: .color(furColor))
                ctx.stroke(Path(ellipseIn: rect(36, 78, 9, 6.5)), with: .color(inkColor.opacity(0.7)), lineWidth: 1.4 * s)
                ctx.fill(Path(ellipseIn: rect(55, 78, 9, 6.5)), with: .color(furColor))
                ctx.stroke(Path(ellipseIn: rect(55, 78, 9, 6.5)), with: .color(inkColor.opacity(0.7)), lineWidth: 1.4 * s)
            }
            .frame(width: size, height: size)
            .offset(y: size * 0.035 * bob)

            // Floating hearts when petted
            if isPetted && isActive && !reduceMotion {
                Text("♡")
                    .font(.system(size: max(12, size * 0.2), weight: .bold))
                    .foregroundStyle(sakuraColor)
                    .offset(x: size * 0.28, y: heartFloat ? -size * 0.44 : -size * 0.18)
                    .opacity(heartFloat ? 0.0 : 1.0)
                    .animation(.easeOut(duration: 0.9), value: heartFloat)
                Text("✦")
                    .font(.system(size: max(10, size * 0.15), weight: .bold))
                    .foregroundStyle(haloColor)
                    .offset(x: -size * 0.3, y: heartFloat ? -size * 0.40 : -size * 0.14)
                    .opacity(heartFloat ? 0.0 : 0.95)
                    .animation(.easeOut(duration: 0.85), value: heartFloat)
            }

            // Alert exclamation badge
            if mood == .alert {
                ZStack {
                    Circle().fill(Color(red: 0.90, green: 0.16, blue: 0.30))
                    Text("!")
                        .font(.system(size: max(10, size * 0.17), weight: .heavy))
                        .foregroundStyle(.white)
                }
                .frame(width: max(16, size * 0.25), height: max(16, size * 0.25))
                .overlay(Circle().stroke(.white, lineWidth: 1.5))
                .offset(x: size * 0.33, y: -size * 0.33)
            }
        }
        .frame(width: size, height: size)
    }
}

struct WardRootView: View {
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @ObservedObject var store: WardStore
    let onHide: () -> Void

    var body: some View {
        Group {
            if store.isPetMode {
                floatingPetView
            } else {
                tidePanel
            }
        }
    }

    // MARK: - Mode A: Cindy Dynamic Island + Corner-Perched Mini Mascot

    private struct IslandCornerMascot: View {
        @Environment(\.accessibilityReduceMotion) private var reduceMotion
        let actor: Int
        let mood: PetMood
        let isPetted: Bool
        let isRefreshing: Bool
        let isActive: Bool
        let onTap: () -> Void
        @State private var look = CGPoint.zero

        var body: some View {
            let moving = isActive && !reduceMotion
            TimelineView(.animation(minimumInterval: 0.11, paused: !moving)) { tick in
                content(at: moving ? tick.date.timeIntervalSinceReferenceDate : 0, moving: moving)
            }
            .frame(width: 50, height: 50)
            .contentShape(Circle())
            .onTapGesture(perform: onTap)
            .onContinuousHover { phase in
                switch phase {
                case .active(let p):
                    if moving { look = WardMascotView.gaze(p, size: 50) }
                case .ended:
                    look = .zero
                }
            }
            .accessibilityLabel("打开巡线台")
            .help("悬停展开灵动岛，点击固定巡线台")
        }

        private func content(at t: Double, moving: Bool) -> some View {
            let bob = moving ? sin(t * .pi / 2.2) * 1.4 : 0
            let blink = moving && mood != .alert && t.truncatingRemainder(dividingBy: 4.1) > 3.92
            let ix = Int(look.x.rounded()) + 1
            let iy = Int(look.y.rounded()) + 1
            let frame = !moving ? 15 : isPetted ? 12 + ix : blink ? 9 + ix : iy * 3 + ix
            let tile = frame + actor * 16
            return ZStack {
                if let sheet = WardStore.poses {
                    Canvas { ctx, size in
                        let d = size.width
                        ctx.translateBy(x: d / 2, y: d / 2)
                        if moving { ctx.rotate(by: .degrees(look.x * 5)) }
                        ctx.clip(to: Path(ellipseIn: CGRect(x: -d / 2 + 2, y: -d / 2 + 2, width: d - 4, height: d - 4)))
                        ctx.draw(
                            Image(nsImage: sheet),
                            in: CGRect(
                                x: -(CGFloat(tile % 4) + 0.5) * d,
                                y: -(CGFloat(tile / 4) + 0.5) * d,
                                width: d * 4,
                                height: d * CGFloat(4 * actorLabels.count)
                            )
                        )
                    }
                    .frame(width: 48, height: 48)
                    .shadow(color: .black.opacity(0.26), radius: 5, y: 2)
                } else {
                    WardMascotView(
                        mood: mood,
                        isPetted: isPetted,
                        isRefreshing: isRefreshing,
                        isActive: isActive,
                        size: 48,
                        onTap: onTap,
                        actor: actor
                    )
                }

                if isPetted && moving {
                    Text("♡")
                        .font(.system(size: 11, weight: .bold))
                        .foregroundStyle(Color(red: 1.0, green: 0.54, blue: 0.44))
                        .offset(x: 18, y: -20)
                }
                if mood == .alert {
                    ZStack {
                        Circle().fill(Color(red: 0.969, green: 0.004, blue: 0.129))
                        Text("!").font(.system(size: 9, weight: .heavy)).foregroundStyle(.white)
                    }
                    .frame(width: 14, height: 14)
                    .overlay(Circle().stroke(.white, lineWidth: 1.2))
                    .offset(x: 17, y: -15)
                }
            }
            .offset(y: bob)
        }
    }

    private var islandCornerMascot: some View {
        IslandCornerMascot(
            actor: store.headerActor == 4 ? 4 : 0,
            mood: store.mood,
            isPetted: store.isPetted,
            isRefreshing: store.isRefreshing,
            isActive: store.isWindowVisible,
            onTap: {
                store.onPinOpen?()
                store.openCat()
            }
        )
    }

    private var islandRestingPaws: some View {
        let fur = Color(red: 0.97, green: 0.955, blue: 0.92)
        let ink = Color(red: 0.15, green: 0.13, blue: 0.11).opacity(0.72)
        return HStack(spacing: 11) {
            Capsule()
                .fill(fur)
                .frame(width: 9.5, height: 5.5)
                .overlay(Capsule().stroke(ink, lineWidth: 0.75))
                .shadow(color: .black.opacity(0.18), radius: 1.8, y: 1.0)
            Capsule()
                .fill(fur)
                .frame(width: 9.5, height: 5.5)
                .overlay(Capsule().stroke(ink, lineWidth: 0.75))
                .shadow(color: .black.opacity(0.18), radius: 1.8, y: 1.0)
        }
        .allowsHitTesting(false)
    }

    private var islandMicroTubes: some View {
        let hosts = Array((store.report?.hosts ?? []).prefix(5))
        let isLight = store.isLightTheme
        let trackFill = isLight ? Color.black.opacity(0.08) : Color.white.opacity(0.11)
        return HStack(spacing: 3) {
            if hosts.isEmpty {
                ForEach(0..<3, id: \.self) { _ in
                    RoundedRectangle(cornerRadius: 2, style: .continuous)
                        .fill(trackFill)
                        .frame(width: 4.5, height: 15)
                }
            } else {
                ForEach(hosts) { host in
                    let barColor: Color = !host.reachable ? Color.gray.opacity(0.55) :
                        !host.ok ? Color(red: 0.969, green: 0.25, blue: 0.30) :
                        host.status == "warn" ? Color(red: 0.953, green: 0.631, blue: 0.082) :
                        Color(red: 0.165, green: 0.682, blue: 0.357)
                    let ratio: CGFloat = !host.reachable ? 0.24 : !host.ok ? 0.40 : host.status == "warn" ? 0.65 : 0.90
                    ZStack(alignment: .bottom) {
                        RoundedRectangle(cornerRadius: 2.2, style: .continuous)
                            .fill(trackFill)
                        RoundedRectangle(cornerRadius: 1.8, style: .continuous)
                            .fill(barColor)
                            .frame(height: max(3.5, 14 * ratio))
                            .padding(0.5)
                    }
                    .frame(width: 4.5, height: 15)
                }
            }
        }
    }

    private var floatingPetView: some View {
        let isLight = store.isLightTheme
        let islandBase = isLight
            ? LinearGradient(colors: [Color(red: 0.978, green: 0.973, blue: 0.956), Color(red: 0.925, green: 0.916, blue: 0.892)], startPoint: .top, endPoint: .bottom)
            : LinearGradient(colors: [Color(red: 0.145, green: 0.140, blue: 0.132), Color(red: 0.098, green: 0.095, blue: 0.091)], startPoint: .top, endPoint: .bottom)
        let warmGlow = Color(red: 0.918, green: 0.420, blue: 0.090).opacity(isLight ? 0.10 : 0.14)
        let capsuleInk = isLight ? Color(red: 0.149, green: 0.133, blue: 0.110).opacity(0.92) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.94)
        let capsuleSub = isLight ? Color(red: 0.149, green: 0.133, blue: 0.110).opacity(0.45) : Color(red: 0.949, green: 0.937, blue: 0.914).opacity(0.46)
        let rimStroke = LinearGradient(
            colors: [
                isLight ? Color.white.opacity(0.94) : Color.white.opacity(0.20),
                isLight ? Color(red: 0.15, green: 0.13, blue: 0.11).opacity(0.12) : Color.white.opacity(0.05)
            ],
            startPoint: .top, endPoint: .bottom
        )

        return ZStack(alignment: .top) {
            // Layer 1 (Back): Petite mascot peeking & perched on the top-right shoulder of the Dynamic Island
            islandCornerMascot
                .offset(x: 78, y: 0)

            // Layer 2 (Middle): Sleek Cindy Dynamic Island Capsule
            Button {
                store.onPinOpen?()
                withAnimation(reduceMotion ? nil : .spring(response: 0.24, dampingFraction: 0.86)) {
                    store.openCat()
                }
            } label: {
                ZStack(alignment: .topTrailing) {
                    Capsule()
                        .fill(islandBase)
                        .overlay(
                            Capsule()
                                .fill(RadialGradient(colors: [warmGlow, .clear], center: .topLeading, startRadius: 2, endRadius: 140))
                        )
                        // Soft diffused contact shadow beneath perched mascot (stays below the crisp rim stroke)
                        .overlay(
                            Ellipse()
                                .fill(Color.black.opacity(isLight ? 0.08 : 0.24))
                                .frame(width: 34, height: 5)
                                .blur(radius: 3.5)
                                .offset(x: 78, y: -19)
                                .allowsHitTesting(false)
                        )
                        .overlay(
                            Capsule()
                                .stroke(store.mood == .alert ? moodDotColor.opacity(0.68) : Color.clear, lineWidth: 1.0)
                        )
                        .overlay(
                            Capsule()
                                .stroke(rimStroke, lineWidth: 0.85)
                        )
                        .shadow(color: .black.opacity(isLight ? 0.15 : 0.38), radius: 11, y: 5)

                    HStack(spacing: 8) {
                        // Breathing status orb
                        ZStack {
                            Circle()
                                .fill(moodDotColor.opacity(0.24))
                                .frame(width: 15, height: 15)
                            Circle()
                                .fill(moodDotColor)
                                .frame(width: 7.5, height: 7.5)
                        }

                        Text(store.compactBadgeText)
                            .font(.system(size: 12, weight: .medium))
                            .monospacedDigit()
                            .foregroundStyle(capsuleInk)
                            .lineLimit(1)

                        Spacer(minLength: 2)

                        Rectangle()
                            .fill(capsuleInk.opacity(0.14))
                            .frame(width: 1, height: 14)

                        islandMicroTubes

                        Image(systemName: "chevron.down")
                            .font(.system(size: 8.5, weight: .bold))
                            .foregroundStyle(store.mood == .alert ? Color(red: 0.969, green: 0.004, blue: 0.129) : capsuleSub)
                    }
                    .padding(.horizontal, 13)
                    .frame(width: 236, height: 42)
                }
                .frame(width: 236, height: 42)
            }
            .buttonStyle(.plain)
            .offset(y: 36)
            .accessibilityLabel("展开巡线台灵动岛")
            .help("鼠标放上自动展开，点击固定巡线台")

            // Layer 3 (Front): Tiny resting cat paws gripping the top-right rim of the Dynamic Island
            islandRestingPaws
                .offset(x: 78, y: 34)

            // Layer 4 (Below Island): Optional gentle speech toast when petted
            if let bubble = store.petBubbleText {
                Text(bubble)
                    .font(.system(size: 10.5, weight: .medium))
                    .foregroundStyle(capsuleInk)
                    .lineLimit(1)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(
                        Capsule()
                            .fill(isLight ? Color(red: 0.976, green: 0.971, blue: 0.955).opacity(0.96) : Color(red: 0.14, green: 0.135, blue: 0.128).opacity(0.96))
                            .shadow(color: .black.opacity(0.18), radius: 6, y: 2)
                    )
                    .overlay(Capsule().stroke(capsuleInk.opacity(0.12), lineWidth: 0.6))
                    .offset(y: 80)
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
        .frame(width: 264, height: 106, alignment: .top)
        .background(Color.clear)
    }

    private var moodDotColor: Color {
        switch store.mood {
        case .happy: return Color(red: 0.165, green: 0.682, blue: 0.357) // Cindy #2AAE5B
        case .warn: return Color(red: 0.918, green: 0.420, blue: 0.090)  // Cindy #EA6B17
        case .alert: return Color(red: 0.851, green: 0.122, blue: 0.216) // Cindy #D91F37
        case .loading: return Color(red: 0.255, green: 0.486, blue: 0.867) // Cindy #417CDD
        }
    }

    var setupTabView: some View {
        VStack(alignment: .leading, spacing: 7) {
            HStack(spacing: 6) {
                VStack(alignment: .leading, spacing: 2) {
                    if let sum = store.doctor?.summary {
                        Text(sum.all_ready ? "本机环境已全部就绪 (\(sum.ready)/\(sum.total))" : "本机环境就绪 \(sum.ready)/\(sum.total)")
                            .font(.system(size: 12, weight: .semibold))
                    } else {
                        Text(store.isDoctorRefreshing ? "正在检查本机组件…" : "环境检查未完成")
                            .font(.system(size: 12, weight: .semibold))
                    }
                    Text("节点仅保存在本机，保存后不会自动应用。")
                        .font(.system(size: 10))
                        .foregroundStyle(.secondary)
                }
                Spacer(minLength: 4)
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 8)
            .background(RoundedRectangle(cornerRadius: 10).fill(Color.primary.opacity(0.06)))

            if let items = store.doctor?.items {
                ForEach(items) { item in
                    doctorCard(item)
                }
            } else {
                HStack(spacing: 8) {
                    if store.isDoctorRefreshing { ProgressView().controlSize(.small) }
                    Text(store.isDoctorRefreshing ? "正在读取组件状态…" : "未收到环境报告，点右上方刷新重试。")
                        .font(.system(size: 11))
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 24)
            }
        }
    }

    private func doctorCard(_ item: DoctorItem) -> some View {
        let dotCol: Color = item.status == "ready" ? .green : (item.status == "warn" ? .orange : (item.status == "optional" ? .secondary : .red))
        let isBusy = store.installingComponent == item.component
        return HStack(alignment: .center, spacing: 8) {
            Circle().fill(dotCol).frame(width: 7.5, height: 7.5)
            VStack(alignment: .leading, spacing: 2) {
                Text(item.name)
                    .font(.system(size: 11.5, weight: .semibold))
                Text(item.detail)
                    .font(.system(size: 10))
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
            }
            Spacer(minLength: 4)
            if item.id == "vps_nodes" {
                Text(item.ready ? "已就绪" : "待配置").font(.caption)
            } else if item.id == "verify_gate" {
                Button("重新检测") {
                    store.refresh()
                    store.refreshDoctor()
                }
                .buttonStyle(TidePress(76, 28))
            } else if item.ready {
                chip(text: "已就绪", color: .green)
            } else if let plan = item.install_plan {
                Button(isBusy ? "安装中…" : (plan.auto_supported ? "一键安装" : (plan.url.isEmpty ? "复制命令" : "官方下载"))) {
                    store.installComponent(item)
                }
                .buttonStyle(TidePress(76, 28, .porcelain))
                .disabled(store.installingComponent != nil)
            } else {
                chip(text: item.status == "optional" ? "可选" : "待配置", color: dotCol)
            }
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .background(RoundedRectangle(cornerRadius: 10).fill(Color.primary.opacity(0.05)))
        .overlay(
            RoundedRectangle(cornerRadius: 10)
                .stroke(item.ready ? Color.primary.opacity(0.08) : dotCol.opacity(0.35), lineWidth: 0.75)
        )
    }

    private func chip(text: String, color: Color) -> some View {
        Text(text)
            .font(.system(size: 10, weight: .medium))
            .foregroundStyle(color)
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(Capsule().fill(color.opacity(0.13)))
            .lineLimit(1)
    }

}

@MainActor
private final class HoverSensorView: NSView {
    var onEnter: (() -> Void)?
    var onExit: (() -> Void)?
    private var tracker: NSTrackingArea?

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let tracker { removeTrackingArea(tracker) }
        let area = NSTrackingArea(rect: bounds, options: [.mouseEnteredAndExited, .activeAlways, .inVisibleRect], owner: self, userInfo: nil)
        addTrackingArea(area)
        tracker = area
    }
    override func mouseEntered(with event: NSEvent) { onEnter?() }
    override func mouseExited(with event: NSEvent) { onExit?() }
    override func hitTest(_ point: NSPoint) -> NSView? { nil }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var statusItem: NSStatusItem!
    private var panel: NSPanel!
    private let store = WardStore()
    private var openedByHover = false
    private var hoverExpandedFromIsland = false
    private var hoveringTray = false
    private var hoveringPanel = false
    private var hoverOpenTask: DispatchWorkItem?
    private var islandHoverTask: DispatchWorkItem?
    private var hoverCloseTask: DispatchWorkItem?

    private static func makeTrayIcon(alert: Bool) -> NSImage {
        let size = NSSize(width: 18, height: 18)
        let img = NSImage(size: size, flipped: false) { _ in
            let ring = NSBezierPath(ovalIn: NSRect(x: 2.2, y: 2.2, width: 13.6, height: 13.6))
            ring.lineWidth = 1.6
            NSColor.labelColor.setStroke()
            ring.stroke()
            let star = NSBezierPath()
            star.move(to: NSPoint(x: 9, y: 13.2))
            star.line(to: NSPoint(x: 10.4, y: 10.4))
            star.line(to: NSPoint(x: 13.2, y: 9))
            star.line(to: NSPoint(x: 10.4, y: 7.6))
            star.line(to: NSPoint(x: 9, y: 4.8))
            star.line(to: NSPoint(x: 7.6, y: 7.6))
            star.line(to: NSPoint(x: 4.8, y: 9))
            star.line(to: NSPoint(x: 7.6, y: 10.4))
            star.close()
            NSColor.labelColor.setFill()
            star.fill()
            if alert {
                let dot = NSBezierPath(ovalIn: NSRect(x: 12.2, y: 12.2, width: 4.8, height: 4.8))
                NSColor(red: 0.969, green: 0.004, blue: 0.129, alpha: 1).setFill()
                dot.fill()
            }
            return true
        }
        img.isTemplate = !alert
        return img
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        // Strict single-instance guard: activate existing instance and terminate duplicate immediately.
        let bundleId = Bundle.main.bundleIdentifier ?? "dev.workstation-net-kit.ward-widget"
        let myPid = ProcessInfo.processInfo.processIdentifier
        let existing = NSRunningApplication.runningApplications(withBundleIdentifier: bundleId)
            .filter { $0.processIdentifier != myPid }
        if let first = existing.first {
            first.activate(options: [])
            NSApp.terminate(nil)
            return
        }

        NSApp.setActivationPolicy(.accessory)

        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let btn = statusItem.button {
            btn.image = Self.makeTrayIcon(alert: false)
            btn.title = " …"
            btn.imagePosition = .imageLeading
            btn.action = #selector(togglePanel)
            btn.target = self
            let sensor = HoverSensorView(frame: btn.bounds)
            sensor.autoresizingMask = [.width, .height]
            sensor.onEnter = { [weak self] in self?.handleTrayHover(true) }
            sensor.onExit = { [weak self] in self?.handleTrayHover(false) }
            btn.addSubview(sensor)
        }

        let host = NSHostingView(rootView: WardRootView(store: store, onHide: { [weak self] in self?.hidePanel() }))
        host.wantsLayer = true
        host.layer?.backgroundColor = NSColor.clear.cgColor
        let panelSensor = HoverSensorView(frame: host.bounds)
        panelSensor.autoresizingMask = [.width, .height]
        panelSensor.onEnter = { [weak self] in self?.handlePanelHover(true) }
        panelSensor.onExit = { [weak self] in self?.handlePanelHover(false) }
        host.addSubview(panelSensor)

        let initialSize = store.panelSize
        panel = WardPanel(
            contentRect: NSRect(origin: .zero, size: initialSize),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        panel.isFloatingPanel = true
        panel.level = .floating
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.hasShadow = true
        panel.isMovableByWindowBackground = true
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        panel.isReleasedWhenClosed = false
        panel.delegate = self
        panel.contentView = host

        if let screen = NSScreen.main?.visibleFrame {
            // Default to top-center Dynamic Island placement right below the menu bar.
            let x = sideBySide ? (screen.minX + 18) : round(screen.midX - initialSize.width / 2)
            let y = screen.maxY - initialSize.height - 2
            panel.setFrameOrigin(NSPoint(x: x, y: y))
        }

        store.onPinChanged = { [weak self] pinned in
            self?.panel.level = pinned ? .floating : .normal
            self?.panel.isFloatingPanel = pinned
        }
        store.onModeChanged = { [weak self] in self?.resizePanel() }
        store.onPinOpen = { [weak self] in
            self?.openedByHover = false
            self?.hoverExpandedFromIsland = false
            self?.hoverCloseTask?.cancel()
            self?.islandHoverTask?.cancel()
        }
        store.onSummaryChanged = { [weak self] in
            guard let self, let btn = self.statusItem.button else { return }
            btn.image = Self.makeTrayIcon(alert: self.store.mood == .alert)
            btn.title = (sideBySide ? " 试 " : " ") + self.store.compactBadgeText
        }

        NSWorkspace.shared.notificationCenter.addObserver(self, selector: #selector(didWake),
            name: NSWorkspace.didWakeNotification, object: nil)
        panel.orderFrontRegardless()
        store.start()
    }

    private func handleTrayHover(_ entered: Bool) {
        hoveringTray = entered
        hoverCloseTask?.cancel()
        hoverOpenTask?.cancel()
        if entered {
            guard !panel.isVisible || store.isPetMode else { return }
            let task = DispatchWorkItem { [weak self] in
                guard let self, self.hoveringTray else { return }
                if !self.panel.isVisible {
                    self.openedByHover = true
                    self.hoverExpandedFromIsland = false
                    if self.store.isPetMode { self.store.isPetMode = false }
                    self.anchorBelowStatusItem()
                    self.panel.orderFrontRegardless()
                    self.store.setWindowVisible(true)
                } else if self.store.isPetMode {
                    self.openedByHover = true
                    self.hoverExpandedFromIsland = true
                    self.store.isPetMode = false
                }
            }
            hoverOpenTask = task
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.16, execute: task)
        } else {
            scheduleHoverClose()
        }
    }

    private func handlePanelHover(_ entered: Bool) {
        hoveringPanel = entered
        hoverCloseTask?.cancel()
        islandHoverTask?.cancel()
        if entered {
            // Hovering directly over the Dynamic Island expands the Cindy Quota-Tray in place.
            if store.isPetMode {
                let task = DispatchWorkItem { [weak self] in
                    guard let self, self.hoveringPanel, self.store.isPetMode, NSEvent.pressedMouseButtons == 0 else { return }
                    self.openedByHover = true
                    self.hoverExpandedFromIsland = true
                    self.store.isPetMode = false
                }
                islandHoverTask = task
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.15, execute: task)
            }
        } else {
            scheduleHoverClose()
        }
    }

    private func scheduleHoverClose() {
        guard openedByHover, panel.isVisible, !hoveringTray, !hoveringPanel else { return }
        guard store.phase == .idle, store.selectedTab == 0, !store.looksOpen, !store.historyOpen else { return }
        let task = DispatchWorkItem { [weak self] in
            guard let self, self.openedByHover, !self.hoveringTray, !self.hoveringPanel else { return }
            guard self.store.phase == .idle, self.store.selectedTab == 0, !self.store.looksOpen, !self.store.historyOpen else { return }
            if self.hoverExpandedFromIsland {
                self.openedByHover = false
                self.hoverExpandedFromIsland = false
                self.store.isPetMode = true
            } else {
                self.hidePanel()
            }
        }
        hoverCloseTask = task
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.36, execute: task)
    }

    private func anchorBelowStatusItem() {
        let size = store.panelSize
        guard let btn = statusItem.button, let btnWin = btn.window else { resizePanel(); return }
        let btnRect = btnWin.convertToScreen(btn.convert(btn.bounds, to: nil))
        let screen = btnWin.screen?.visibleFrame ?? NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1280, height: 800)
        let x = min(max(screen.minX + 10, btnRect.maxX - size.width), screen.maxX - size.width - 10)
        let y = min(max(screen.minY + 10, btnRect.minY - size.height - 6), screen.maxY - size.height - 6)
        panel.setFrame(NSRect(origin: NSPoint(x: x, y: y), size: size), display: true, animate: false)
    }

    private func resizePanel() {
        let newSize = store.panelSize
        var frame = panel.frame
        // Anchor symmetrically to top-center so the Dynamic Island unfolds straight down and folds cleanly back.
        let oldMidX = frame.midX
        let oldTop = frame.maxY
        frame.size = newSize
        frame.origin.x = round(oldMidX - newSize.width / 2)
        frame.origin.y = round(oldTop - newSize.height)
        if let screen = panel.screen?.visibleFrame ?? NSScreen.main?.visibleFrame {
            frame.origin.x = min(max(screen.minX + 10, frame.origin.x), screen.maxX - newSize.width - 10)
            frame.origin.y = min(max(screen.minY + 10, frame.origin.y), screen.maxY - newSize.height - 2)
        }
        panel.setFrame(frame, display: true, animate: !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion)
    }

    @objc private func didWake() {
        if panel.isVisible { store.setWindowVisible(true) }
    }

    func applicationWillTerminate(_ notification: Notification) {
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        store.stop()
    }

    @objc private func togglePanel() {
        hoverOpenTask?.cancel()
        islandHoverTask?.cancel()
        hoverCloseTask?.cancel()
        if panel.isVisible && !openedByHover && !store.isPetMode {
            store.isPetMode = true
        } else {
            openedByHover = false
            hoverExpandedFromIsland = false
            if store.isPetMode { store.isPetMode = false }
            if !panel.isVisible { anchorBelowStatusItem() }
            panel.orderFrontRegardless()
            NSApp.activate(ignoringOtherApps: true)
            store.setWindowVisible(true)
        }
    }

    private func hidePanel() {
        openedByHover = false
        hoverExpandedFromIsland = false
        panel.orderOut(nil)
        store.setWindowVisible(false)
    }

    func windowWillClose(_ notification: Notification) {
        openedByHover = false
        store.setWindowVisible(false)
    }
}

#if !WARD_SMOKE
@main
enum WardWidgetApp {
    @MainActor
    static func main() {
        #if WARD_PREVIEW
        guard let root = Bundle.main.object(forInfoDictionaryKey: "WNKRepoDir") as? String else { return }
        let dir = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("Profile")
        guard (try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)) != nil else { return }
        setenv("WNK_CONFIG", dir.appendingPathComponent("machine.json").path, 1)
        setenv("WNK_FLEET", dir.appendingPathComponent("fleet.json").path, 1)
        setenv("WNK_REPO_DIR", root, 1)
        #endif
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.run()
    }
}
#endif

private extension View {
    @ViewBuilder
    func onBoolChange(_ value: Bool, perform action: @escaping (Bool) -> Void) -> some View {
        if #available(macOS 14.0, *) {
            self.onChange(of: value) { _, newValue in
                action(newValue)
            }
        } else {
            self.onChange(of: value, perform: action)
        }
    }
}
