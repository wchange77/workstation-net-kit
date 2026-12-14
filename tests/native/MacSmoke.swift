// Compile alongside WardWidget.swift with -D WARD_SMOKE.
import AppKit
import Foundation

@main
enum MacSmoke {
    static func check(_ ok: Bool, _ message: String) {
        if !ok { print("FAIL Swift: " + message); exit(1) }
    }

    @MainActor static func main() throws {
        let root = ProcessInfo.processInfo.environment["WNK_REPO_DIR"]!
        precondition(FileManager.default.fileExists(atPath: root + "/fixture-only"))
        precondition(ProcessInfo.processInfo.environment["WNK_CONFIG"] == root + "/fixture.json")
        let store = WardStore()
        check(WardMascotView.gaze(CGPoint(x: 80,y: 12), size: 48) == CGPoint(x: 1, y: -0.5), "gaze bounds")
        check(WardMascotView.gaze(CGPoint(x: 58,y: 58), size: 116) == .zero, "neutral gaze")
        var early = false
        store.onSummaryChanged = {
            guard let summary = store.report?.summary, summary.total == 2, store.report?.hosts.count == 1 else { return }
            precondition(store.isRefreshing && store.compactBadgeText.contains("待返回"))
            early = FileManager.default.createFile(atPath: root + "/painted", contents: Data())
        }
        store.refresh()
        store.refreshDoctor()
        let limit = Date().addingTimeInterval(12)
        while (store.isRefreshing || store.isDoctorRefreshing) && Date() < limit {
            RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        }
        precondition(early && !store.isRefreshing)
        precondition(store.report?.hosts.count == 2 && store.compactBadgeText.contains("离线"))
        check(store.report?.hosts.last?.hasReadings == false, "metrics visible while offline")
        store.setWindowVisible(false)
        check(store.updateCaption.contains("120s"), "hidden cadence")
        store.setWindowVisible(true)
        check(store.updateCaption.contains("30s"), "visible cadence")
        precondition(!store.isRefreshing) // a fresh result must not trigger a duplicate read
        check(store.doctor != nil, "doctor report missing")
        func wait(_ name: String, for condition: () -> Bool) {
            let end = Date().addingTimeInterval(8)
            while !condition() && Date() < end {
                RunLoop.current.run(until: Date().addingTimeInterval(0.02))
            }
            check(condition(), name)
        }
        store.openCat()
        check(!store.isPetMode && store.candidates.isEmpty, "cat must open a non-actionable offline report")
        FileManager.default.createFile(atPath: root + "/fault", contents: Data())
        FileManager.default.createFile(atPath: root + "/four", contents: Data())
        store.connectDevices()
        wait("no direct status") { !store.isRefreshing }
        check(store.report?.hosts.count == 4 && store.candidates.count == 1, "wrong eligible count")
        store.repairOne()
        wait("missing first confirmation") { store.phase == .ready }
        check(store.dockNote.contains("笔记本"), "target not explicit")
        store.setWindowVisible(false)
        wait("hide did not cancel") { FileManager.default.fileExists(atPath: root + "/cancelled") }
        store.setWindowVisible(true)
        check(!FileManager.default.fileExists(atPath: root + "/repaired"), "cancel wrote a change")
        store.prepareRepair(store.candidates[0])
        wait("second confirmation missing") { store.phase == .ready }
        store.confirmRepair()
        store.confirmRepair()
        wait("repair never verified") { store.phase == .idle && !store.isRefreshing && store.report?.summary.ok == 4 }
        check(FileManager.default.fileExists(atPath: root + "/repaired"), "missing confirmed write")
        check(store.dockNote.contains("笔记本") && store.candidates.isEmpty, "lost repair receipt")
        check(store.ratio == 1 && store.samples.last?.summary.ok == 4, "meter or history out of date")
        check(!FileManager.default.fileExists(atPath: root + "/open-fleet"), "unexpected browser")
        store.openCat()
        store.openInside(.setup)
        wait("inside URL missing") { store.insideURL?.fragment == "setup" }
        let child = store.insidePID!
        store.setWindowVisible(false)
        wait("hide did not release settings") {
            FileManager.default.fileExists(atPath: root + "/closed-" + String(child))
        }
        check(store.insideURL == nil && store.selectedTab == 0, "hide left a hosted page")
        store.setWindowVisible(true)
        store.openInside()
        let abandoned = store.insidePID!
        store.closeInside()
        wait("early return left a server") {
            FileManager.default.fileExists(atPath: root + "/closed-" + String(abandoned))
        }
        FileManager.default.createFile(atPath: root + "/bad-handshake", contents: Data())
        store.openInside()
        wait("unverified server accepted") { store.panelFailure != nil }
        check(store.insideURL == nil && store.insidePID == nil, "invalid server not closed")
        store.closeInside()
        FileManager.default.createFile(atPath: root + "/fail-read", contents: Data())
        store.refresh()
        store.refreshDoctor()
        while (store.isRefreshing || store.isDoctorRefreshing) && Date() < limit {
            RunLoop.current.run(until: Date().addingTimeInterval(0.02))
        }
        check(store.compactBadgeText == "检查未完成", "failure stuck in loading")
        check(store.doctor == nil, "stale environment state")
        store.onSummaryChanged = nil
        store.stop()
        print("PASS Swift: partial, final, direct connect, hide cancels, targeted single repair, resume")
    }
}
