import AppKit
import SwiftUI
import Foundation
import WebKit

// Dedicated smoke-test process; no menu, window ordering, activation or installation.
@main
enum MacViewSmoke {
    @MainActor static func main() throws {
        let root = FileManager.default.currentDirectoryPath
        precondition(ProcessInfo.processInfo.environment["WNK_REPO_DIR"] == nil)
        precondition(Bundle.main.resourceURL?.appendingPathComponent("kit").path == root)
        precondition(FileManager.default.fileExists(atPath: root + "/fixture-only"))
        precondition(ProcessInfo.processInfo.environment["WNK_CONFIG"] == root + "/fixture.json")
        _ = NSApplication.shared.setActivationPolicy(.prohibited)
        let store = WardStore()
        precondition(WardStore.poses != nil && WardStore.pin != nil, "missing native artwork")
        precondition(TideMaterial.image(kind: 3, size: CGSize(width:100, height:33), tint: 0x9ddacc,
                                       point: .zero, press: 0.5, hover: 1) != nil, "no live 3D key")
        precondition(TideMaterial.image(kind: 5, size: CGSize(width: 356, height: 116), tint: 0x9ddacc,
                                      point: .zero, press: 0, hover: 0,
                                      stations: [1, 3, 1, 1], selected: 1) != nil, "no coast geometry")
        // Built with only the application entry point and preference writes excluded.
        store.isPetMode = true
        let view = NSHostingView(rootView: WardRootView(store: store, onHide: {}))
        let window = WardPanel(contentRect: NSRect(x: 0, y: 0, width: 196, height: 214),
                             styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        window.contentView = view
        FileManager.default.createFile(atPath: root + "/painted", contents: Data())
        store.start()
        let deadline = Date().addingTimeInterval(15)
        while (store.isRefreshing || store.isDoctorRefreshing) && Date() < deadline {
            RunLoop.current.run(until: Date().addingTimeInterval(0.04))
        }
        guard store.report?.hosts.count == 2, store.doctor != nil else { print("missing fixture", store.isRefreshing, store.isDoctorRefreshing,store.report?.hosts.count ?? -1,store.doctor != nil); exit(1) }
        func snapshot(_ name: String, _ size: NSSize) throws {
            window.setContentSize(size)
            RunLoop.current.run(until: Date().addingTimeInterval(0.35))
            view.layoutSubtreeIfNeeded()
            guard let pixels = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { exit(2) }
            view.cacheDisplay(in: view.bounds, to: pixels)
            let url = URL(fileURLWithPath: root + "/" + name + ".png")
            try pixels.representation(using: .png, properties: [:])?.write(to: url)
            guard view.bounds.size == size else { print("clipped view"); exit(3) }
            print("rendered", name, pixels.pixelsWide, pixels.pixelsHigh)
        }
        guard store.panelSize == NSSize(width: 196, height: 214) else { exit(4) }
        try snapshot("pet", store.panelSize)
        store.openCat()
        guard store.panelSize == NSSize(width: 356, height: 530) else { exit(5) }
        try snapshot("card", store.panelSize)
        if !CommandLine.arguments.contains("--idle") {
            for choice in [0, 2, 3, 4, 1] {
                store.headerActor = choice
                try snapshot("profile-\(choice)", store.panelSize)
            }
            store.toggleLooks()
            try snapshot("looks", store.panelSize)
            store.toggleLooks()
            FileManager.default.createFile(atPath: root + "/fault", contents: Data())
            FileManager.default.createFile(atPath: root + "/four", contents: Data())
            store.connectDevices()
            let end = Date().addingTimeInterval(10)
            while store.isRefreshing && Date() < end { RunLoop.current.run(until: Date().addingTimeInterval(0.02)) }
            precondition(store.candidates.count == 1)
            precondition(store.ratio == 0.75)
            store.choose("other")
            precondition(store.active?.id == "other")
            try snapshot("direct", store.panelSize)
            store.historyOpen = true
            try snapshot("history", store.panelSize)
            store.historyOpen = false
            store.repairOne()
            while store.phase == .checking && Date() < end { RunLoop.current.run(until: Date().addingTimeInterval(0.02)) }
            precondition(store.phase == .ready && store.dockNote.contains("笔记本"))
            try snapshot("confirm", store.panelSize)
            store.cancelRepair()
            precondition(!FileManager.default.fileExists(atPath: root + "/repaired"))
        }
        if CommandLine.arguments.contains("--idle") {
            let start = Date()
            let cpu = clock()
            DispatchQueue.main.asyncAfter(deadline: .now() + 300) {
                let seconds = Date().timeIntervalSince(start)
                let used = Double(clock() - cpu) / Double(CLOCKS_PER_SEC)
                print(String(format: "SwiftUI offscreen elapsed=%.2fs cpu=%.3fs one_core=%.3f%%", seconds, used, 100*used/seconds))
                store.stop()
                exit(0)
            }
            NSApp.run()
        }
        func browser(_ parent: NSView) -> WKWebView? {
            if let web = parent as? WKWebView { return web }
            for subview in parent.subviews {
                if let web = browser(subview) { return web }
            }
            return nil
        }
        func until(_ reason: String, condition: () -> Bool) {
            let end = Date().addingTimeInterval(17)
            while !condition() && Date() < end {
                RunLoop.current.run(until: Date().addingTimeInterval(0.035))
                view.layoutSubtreeIfNeeded()
            }
            if !condition() { print("FAIL", reason, store.panelFailure ?? ""); exit(7) }
        }
        for section in [WardStore.Page.overview, .fleet] {
            let selected = store.activeID
            store.openInside(section)
            until("waiting for in-window \(section)") {
                guard let web = browser(view), let url = store.insideURL else { return false }
                return web.url == url && web.url?.fragment == section.rawValue && !web.isLoading
                       && FileManager.default.fileExists(atPath: root + "/overview-read")
            }
            guard let web = browser(view), let pid = store.insidePID else { exit(8) }
            precondition(window.canBecomeKey && web.window === window && !web.configuration.websiteDataStore.isPersistent)
            precondition(store.panelSize == NSSize(width: 356, height: 530))
            try snapshot(section == .overview ? "settings" : "devices", store.panelSize)
            precondition(web.bounds.width >= 350 && web.bounds.height >= 480, "view clipped")
            if section == .overview {
                var captured: NSImage?
                web.takeSnapshot(with: nil) { image, _ in captured = image }
                until("could not capture real WebKit") { captured != nil }
                if let data = captured?.tiffRepresentation, let pixels = NSBitmapImageRep(data: data) {
                    let url = URL(fileURLWithPath: root + "/inside.png")
                    try pixels.representation(using: .png, properties: [:])?.write(to: url)
                }
            }
            var result: String?
            web.evaluateJavaScript("""
              (()=>{
                const r=document.documentElement, id=k=>document.getElementById(k);
                if(r.dataset.panel!=='inside'||r.dataset.screen!=='\(section.rawValue)'||!id('looks').hidden)return 'entry';
                if(document.querySelectorAll('.hud-row').length<6||document.body.scrollWidth>innerWidth+1)return 'readings';
                const url=location.href;
                for(const k of ['inspect','setup','fleet','overview']){
                  document.querySelector('[data-view='+k+']').click();
                  if(r.dataset.screen!==k||id('view-'+k).hidden||location.href!==url)return k;
                }
                return 'ok';
              })()
              """) { value, _ in result = value as? String ?? "error" }
            until("web interaction timeout") { result != nil }
            guard result == "ok" else { print("FAIL section",result ?? ""); exit(9) }
            store.closeInside()
            until("back left hosted page") {
                browser(view) == nil && FileManager.default.fileExists(atPath: root + "/closed-" + String(pid))
            }
            precondition(store.activeID == selected && window.contentView === view)
        }
        store.stop()
        print("PASS macOS: cat, devices, inline looks, active repair, cancellation, settings, five header choices")
    }
}
