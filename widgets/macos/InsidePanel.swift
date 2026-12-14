import AppKit
import SwiftUI
import WebKit

// Keep the borderless panel itself keyboard-capable for the setup fields.
final class WardPanel: NSPanel {
    override var canBecomeKey: Bool { true }
}

/// The web content is a child view, never a second NSWindow. It needs
/// neither a native message bridge nor access to the user's browser data.
struct InsidePanel: NSViewRepresentable {
    let page: URL
    let failed: () -> Void

    @MainActor final class Coordinator: NSObject, WKNavigationDelegate {
        let page: URL
        let failed: () -> Void

        init(_ panel: InsidePanel) {
            page = panel.page
            failed = panel.failed
        }
        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            let allow = action.targetFrame?.isMainFrame == true && action.request.url == page
            decisionHandler(allow ? .allow : .cancel)
        }
        func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                     decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
            let allow = response.isForMainFrame && response.canShowMIMEType && response.response.mimeType == "text/html"
            decisionHandler(allow ? .allow : .cancel)
        }
        func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { failed() }
        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { failed() }
        }
        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
            if (error as NSError).code != NSURLErrorCancelled { failed() }
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.preferences.javaScriptCanOpenWindowsAutomatically = false
        let view = WKWebView(frame: .zero, configuration: config)
        view.allowsBackForwardNavigationGestures = false
        view.navigationDelegate = context.coordinator
        view.underPageBackgroundColor = NSColor(white: 0.13, alpha: 1)
        view.load(URLRequest(url: page, timeoutInterval: 15))
        return view
    }
    func updateNSView(_ view: WKWebView, context: Context) {}
    static func dismantleNSView(_ view: WKWebView, coordinator: Coordinator) {
        view.navigationDelegate = nil
        view.stopLoading()
    }
}
