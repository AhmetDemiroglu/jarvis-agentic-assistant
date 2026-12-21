// Jarvis masaustu penceresi: HUD'u (127.0.0.1) tarayicisiz, tam ekran olabilen yerel bir pencerede gosterir.
// Yalniz goruntuler: komut ve onay yine iMessage'dan gelir.
import Carbon.HIToolbox
import Cocoa
import WebKit
import CoreLocation

final class AppDelegate: NSObject, NSApplicationDelegate, WKNavigationDelegate, CLLocationManagerDelegate {
    // Konum: hava durumu icin. Yalniz yerel Jarvis sunucusuna (127.0.0.1) bildirilir.
    let loc = CLLocationManager()
    let geo = CLGeocoder()
    var lastSent = Date.distantPast

    func startLocation() {
        loc.delegate = self
        loc.desiredAccuracy = kCLLocationAccuracyKilometer
        loc.distanceFilter = 1000
        loc.requestWhenInUseAuthorization()
        loc.startUpdatingLocation()
        Timer.scheduledTimer(withTimeInterval: 1800, repeats: true) { _ in self.loc.requestLocation() }
    }
    func locationManagerDidChangeAuthorization(_ m: CLLocationManager) { m.startUpdatingLocation() }
    func locationManager(_ m: CLLocationManager, didFailWithError e: Error) {}
    func locationManager(_ m: CLLocationManager, didUpdateLocations ls: [CLLocation]) {
        guard let l = ls.last, Date().timeIntervalSince(lastSent) > 120 else { return }
        lastSent = Date()
        geo.reverseGeocodeLocation(l) { marks, _ in
            let p = marks?.first
            let place = [p?.subLocality, p?.locality, p?.administrativeArea].compactMap { $0 }.reduce(into: [String]()) { if !$0.contains($1) { $0.append($1) } }.joined(separator: ", ")
            self.send(lat: l.coordinate.latitude, lon: l.coordinate.longitude, place: place)
        }
    }
    func send(lat: Double, lon: Double, place: String) {
        var r = URLRequest(url: url.appendingPathComponent("api/location"))
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.setValue("1", forHTTPHeaderField: "X-Jarvis")
        r.httpBody = try? JSONSerialization.data(withJSONObject: ["lat": lat, "lon": lon, "place": place])
        URLSession.shared.dataTask(with: r).resume()
    }

    var window: NSWindow!
    var web: WKWebView!
    let url = URL(string: "http://127.0.0.1:\(ProcessInfo.processInfo.environment["JARVIS_HUD_PORT"] ?? "7733")/")!

    func applicationDidFinishLaunching(_ note: Notification) {
        let frame = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        window = NSWindow(contentRect: frame.insetBy(dx: 80, dy: 60),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Jarvis"
        // Standart baslik cubugu: pencere buradan tutulup tasinir.
        window.backgroundColor = NSColor(red: 0.012, green: 0.027, blue: 0.039, alpha: 1)
        window.collectionBehavior = [.fullScreenPrimary]
        window.appearance = NSAppearance(named: .darkAqua)
        window.setFrameAutosaveName("JarvisMain")
        web = WKWebView(frame: .zero, configuration: WKWebViewConfiguration())
        web.navigationDelegate = self
        web.setValue(false, forKey: "drawsBackground")
        window.contentView = web
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        buildMenu()
        load()
        startLocation()
        registerStopKey()
    }

    // Control+Option+J: Jarvis'i susturur. Uygulama onde olmasa da calisir, mikrofona bagli degildir.
    func registerStopKey() {
        var ref: EventHotKeyRef?
        let id = EventHotKeyID(signature: OSType(0x4A525653), id: 1)
        RegisterEventHotKey(UInt32(kVK_ANSI_J), UInt32(controlKey | optionKey), id, GetApplicationEventTarget(), 0, &ref)
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, _, _ in
            let port = ProcessInfo.processInfo.environment["JARVIS_HUD_PORT"] ?? "7733"
            var req = URLRequest(url: URL(string: "http://127.0.0.1:\(port)/api/stop")!)
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.setValue("1", forHTTPHeaderField: "X-Jarvis")
            req.httpBody = "{}".data(using: .utf8)
            URLSession.shared.dataTask(with: req).resume()
            return noErr
        }, 1, &spec, nil, nil)
    }

    func load() { web.load(URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData)) }

    // HUD sunucusu henuz acik degilse 3 saniyede bir yeniden dener.
    func webView(_ w: WKWebView, didFailProvisionalNavigation n: WKNavigation!, withError e: Error) { retry() }
    func webView(_ w: WKWebView, didFail n: WKNavigation!, withError e: Error) { retry() }
    func retry() {
        web.loadHTMLString("<body style='background:#03070a;color:#6a8d92;font:13px Menlo;display:flex;height:100vh;align-items:center;justify-content:center'>Jarvis bekleniyor...</body>", baseURL: nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 3) { self.load() }
    }
    // Yalniz yerel HUD adresi acilir: baska hicbir adrese gidilmez.
    func webView(_ w: WKWebView, decidePolicyFor a: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let u = a.request.url
        if u?.host == "127.0.0.1" || u?.scheme == "about" { decisionHandler(.allow); return }
        // Dis baglantilar (anahtar sayfalari) pencerede degil, varsayilan tarayicida acilir.
        if a.navigationType == .linkActivated, let u = u, u.scheme == "https" { NSWorkspace.shared.open(u) }
        decisionHandler(.cancel)
    }

    func buildMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem(); main.addItem(appItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "Jarvis'i Gizle", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: "Jarvis Penceresini Kapat", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        let viewItem = NSMenuItem(); main.addItem(viewItem)
        let viewMenu = NSMenu(title: "Görünüm")
        let fs = viewMenu.addItem(withTitle: "Tam Ekran", action: #selector(NSWindow.toggleFullScreen(_:)), keyEquivalent: "f")
        fs.keyEquivalentModifierMask = [.command, .control]
        viewMenu.addItem(withTitle: "Yenile", action: #selector(reload), keyEquivalent: "r")
        viewItem.submenu = viewMenu
        NSApp.mainMenu = main
    }
    @objc func reload() { load() }
    func applicationShouldTerminateAfterLastWindowClosed(_ s: NSApplication) -> Bool { true }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
