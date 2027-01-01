import SwiftUI
import ServiceManagement
@preconcurrency import UserNotifications

struct ModelInfo: Codable, Identifiable { let name: String; let gb: Double; var runs, split: String?; var layers, cpu: Int?; var can_split, later, page: Bool?
    var title, about, choice, engine: String?; var engines: [String]?; var speeds: [String: Speed]?; var backup_until: Double?
    var id: String { name }; var label: String { title ?? name }
}
struct Speed: Codable { let write, at: Double; let read: Int; let battery: Bool }
let engineNames = ["splash": "Splash", "llama": "llama.cpp", "mlx": "MLX", "npu": "Apple's own engine"]
struct Mem: Codable { let percent: Int?; let free_gb: Double?; let total_gb: Int? }
struct Pick: Codable, Equatable { var use = true, model = "", effort = "", advisor_on = false, advisor = "", advisor_effort = "" }
struct AnyPick: Codable, Equatable {}   // only whether there is something to go back to
struct AIModel: Codable, Identifiable { let id, name, about: String; let efforts: [String]; let older: Bool; let `default`: Bool }
struct AgentInfo: Codable { let name, good_at, problem, login: String; let installed: Bool; let models: [AIModel] }
struct HubSettings: Codable, Equatable {
    var profile = "balanced", claude_on = true, codex_on = true, claude_mode = "ask", codex_mode = "ask", handoff_mode = "edits", handoff_effort = "medium"
    var cutoff = 80, warn = 80, idle_min = 15, image_bits = "auto", picture_by = "local"
    var grok_on = true, gemini_on = true, grok_mode = "ask", gemini_mode = "ask", lead = "claude", reviewer = "", notes = "projects", project_log = true, journal = false, claude_chrome = false, chat_ok = true, bypass = false
    var picks: [String: [String: Pick]] = [:], picks_before: [String: [String: AnyPick]] = [:], notes_for: [String] = []
    func on(_ a: String) -> Bool { ["claude": claude_on, "codex": codex_on, "grok": grok_on, "gemini": gemini_on][a] ?? true }
    func mode(_ a: String) -> String { ["claude": claude_mode, "codex": codex_mode, "grok": grok_mode, "gemini": gemini_mode][a] ?? "ask" }
}
struct Approval: Codable, Identifiable, Equatable { let id, job, agent, name, kind, title, detail, cwd: String; let danger: Bool; var easy: Bool?; let at: Double }
struct JobInfo: Codable, Identifiable { let id, kind, agent, name, title, cwd, status, doing: String; let started: Double }
struct Limit: Codable { let at: Double; let windows: [String: [Double?]] }
struct Session: Codable, Identifiable { let key, agent, cwd, mode: String; let title: String?; let updated: Double?; var id: String { key } }
struct Past: Codable, Identifiable {
    let id, kind, agent, title, status: String; let started, ended: Double; let note: String?
    var cwd: String?; var files: String?; var tokens_in, tokens_cached, tokens_out: Int?
    var fileList: [String] { (try? JSONDecoder().decode([String].self, from: Data((files ?? "[]").utf8))) ?? [] }
}
struct Setup: Codable, Identifiable { let id, name, about: String; let active: Bool }
struct Trouble: Codable { let at: Double; let text: String }
struct HubState: Codable {
    let rev: Int; let loaded: String?; let active: Int; let switching, picture: Bool; let models: [ModelInfo]; let memory: Mem; let settings: HubSettings
    let approvals: [Approval]; let jobs: [JobInfo]; let limits: [String: Limit?]; let blocked: [String: String]; let agents: [String: AgentInfo]; let setups: [Setup]; let sessions: [Session]; let recent: [Past]; let error: Trouble?; let notes: Notes; let pictures: Bool; let picture_folder: String; let logs, guide: String
    var version: String?
    var local: Bool { agents["local"]?.installed == true }
}
struct UseRow: Codable, Identifiable { let name, source: String; let input, cached, output: Int; var id: String { name + source }; var fresh: Int { input + output } }
struct Usage: Codable { let days: Int; let day, model, project: [UseRow] }
struct History: Codable { let jobs: [Past] }

let cloud = ["claude", "codex", "grok", "gemini"]
let effortNames = ["": "Automatic", "none": "None", "minimal": "Minimal", "low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra high", "max": "Max", "ultra": "Ultra"]
@MainActor var names = ["claude": "Claude", "codex": "Codex", "grok": "Grok", "gemini": "Gemini", "local": "Local model", "image": "Pictures", "team": "Team", "compare": "Compare", "speed": "Speed test"]
let modeNames = [("plan", "Plan only"), ("ask", "Ask me"), ("edits", "Edit freely, ask for commands")]
/// The same settings file the service reads (see service/config.py). Only what is needed to find the service.
struct Config {
    static let env = ProcessInfo.processInfo.environment
    static let home = env["HOME"] ?? NSHomeDirectory()
    static let d = (try? JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: env["HUB_CONFIG"] ?? (home + "/.config/agent-hub/config.json"))))) as? [String: Any] ?? [:]
    static let root = (d["root"] as? String).map { $0.hasPrefix("~") ? home + $0.dropFirst() : $0 } ?? (home + "/.agent-hub")
    static let port = env["HUB_PORT"] ?? String(d["port"] as? Int ?? 8010)
    static let state = env["HUB_STATE"] ?? (root + "/state")
    static let label = d["label"] as? String ?? "local.agent-hub"
}
struct Notes: Codable { let vault, folder: String }

struct Draft { var text = "", shape = "square", by = UserDefaults.standard.string(forKey: "maker") ?? "", file: String? }
let makers = [("local", "This Mac"), ("gemini", "Nano Banana"), ("codex", "ChatGPT")]

@MainActor final class Hub: ObservableObject {
    @Published var state: HubState?
    @Published var offline = false
    @Published var usage: Usage?
    @Published var history: [Past] = []
    @Published var message: String?
    @Published var muted = false
    @Published var draft = Draft()   // here, so it survives the menu closing while a file is chosen
    let port = Config.port, folder = Config.state
    private var known = Set<String>(), warned = Set<String>(), jobs: Set<String>?, panel: ApprovalPanel?

    let quiet: Bool   // the design check shows no approval window
    init(quiet: Bool = false) { self.quiet = quiet || ProcessInfo.processInfo.environment["HUB_RENDER"] != nil; Task { await watch() }
        // approvals need this app, so it opens at login unless switched off in Settings
        if !self.quiet, !UserDefaults.standard.bool(forKey: "loginSet") { UserDefaults.standard.set(true, forKey: "loginSet"); try? SMAppService.mainApp.register() }
    }
    private func request(_ path: String, _ body: [String: Any]? = nil) -> URLRequest {
        var r = URLRequest(url: URL(string: "http://127.0.0.1:\(port)\(path)")!); r.timeoutInterval = 40
        let k = (try? String(contentsOfFile: folder + "/control.key", encoding: .utf8))?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
        r.setValue("Bearer " + k, forHTTPHeaderField: "Authorization")
        if let body { r.httpMethod = "POST"; r.httpBody = try? JSONSerialization.data(withJSONObject: body) }
        return r
    }
    private func watch() async {
        var rev = 0
        while true {
            do {
                let (d, _) = try await URLSession.shared.data(for: request("/hub/state?rev=\(rev)&wait=25"))
                let s = try JSONDecoder().decode(HubState.self, from: d); rev = s.rev; offline = false; for (k, v) in s.agents { names[k] = v.name }; state = s; react(s)
                try? await Task.sleep(for: .milliseconds(150))
            } catch { offline = true; rev = 0; if !"\(error)".contains("-1004") { NSLog("hub: \(error)") }; try? await Task.sleep(for: .seconds(2)) }
        }
    }
    func post(_ path: String, _ body: [String: Any]) {
        Task {
            do {
                let (d, r) = try await URLSession.shared.data(for: request(path, body))
                if (r as? HTTPURLResponse)?.statusCode != 200, let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any], let e = o["error"] as? [String: Any] { message = e["message"] as? String }
            } catch { message = "The hub is not answering." }
        }
    }
    func set(_ k: String, _ v: Any) { post("/hub/settings", [k: v]) }
    func pick(_ agent: String, _ use: String, _ k: String, _ v: Any) { set("picks", [agent: [use: [k: v]]]) }
    func answer(_ a: Approval, _ d: String) { post("/hub/approve", ["id": a.id, "decision": d]) }
    func loadUsage(_ days: Int) { Task { if let (d, _) = try? await URLSession.shared.data(for: request("/hub/usage?days=\(days)")) { usage = try? JSONDecoder().decode(Usage.self, from: d) } } }
    func loadHistory() { Task { if let (d, _) = try? await URLSession.shared.data(for: request("/hub/history?n=100")) { history = (try? JSONDecoder().decode(History.self, from: d).jobs) ?? [] } } }

    // ---- approvals, notifications
    private func react(_ s: HubState) {
        if quiet { return }
        if s.approvals.isEmpty { panel?.close(); panel = nil }
        else {
            if panel == nil { panel = ApprovalPanel(hub: self) }
            if s.approvals.contains(where: { !known.contains($0.id) }) { panel?.show(); NSSound(named: "Tink")?.play() }
        }
        known = Set(s.approvals.map(\.id))
        if let old = jobs { for r in s.recent where old.contains(r.id) && r.ended - r.started > 20 && r.status != "stopped" && r.kind != "task" {
            notify("\(names[r.agent] ?? r.agent) \(r.status == "done" ? "finished" : "failed")", r.status == "done" ? r.title : (r.note ?? r.title)) } }
        jobs = Set(s.jobs.map(\.id))
        for (agent, l) in s.limits { for (w, v) in l?.windows ?? [:] {
            guard v.count == 2, let p = v[0], let reset = v[1] else { continue }
            let k = "\(agent)\(w)\(Int(reset / 600))"
            if p >= Double(s.settings.warn), warned.insert(k).inserted { notify("\(names[agent] ?? agent) is at \(Int(p))%", "of its \(w == "5h" ? "5-hour" : "weekly") limit. It resets \(when(reset)).") }
        } }
    }
    func checkMuted() { Task { muted = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus == .denied } }
    func notify(_ title: String, _ text: String) {
        guard Bundle.main.bundleIdentifier != nil else { return }
        let c = UNUserNotificationCenter.current()
        c.requestAuthorization(options: [.alert, .sound]) { ok, _ in
            guard ok else { return }
            let n = UNMutableNotificationContent(); n.title = title; n.body = String(text.prefix(180)); n.sound = .default
            c.add(UNNotificationRequest(identifier: UUID().uuidString, content: n, trigger: nil))
        }
    }
    var symbol: String {
        guard let s = state, !offline else { return "bolt.horizontal.circle" }
        if !s.approvals.isEmpty { return "exclamationmark.bubble.fill" }
        if s.picture { return "photo.circle.fill" }
        if !s.jobs.isEmpty || s.active > 0 { return "brain.fill" }
        return s.loaded == nil ? "brain" : "brain.head.profile"
    }
    func open(_ path: String) { NSWorkspace.shared.open(URL(fileURLWithPath: path)) }
    func openApp(_ name: String) { NSWorkspace.shared.openApplication(at: URL(fileURLWithPath: "/Applications/\(name).app"), configuration: .init()) { _, e in if e != nil { Task { @MainActor in self.message = "\(name) could not be opened." } } } }
    func shell(_ exe: String, _ args: [String]) { let p = Process(); p.executableURL = URL(fileURLWithPath: exe); p.arguments = args; try? p.run() }
    /// Loads the model and opens the chat page of the engine it runs on.
    func chat(_ m: ModelInfo) {
        message = "Starting the chat page with \(m.label)..."
        Task {
            var r = request("/hub/chat", ["name": m.name]); r.timeoutInterval = 400
            guard let (d, _) = try? await URLSession.shared.data(for: r), let o = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { message = "The hub is not answering."; return }
            if let u = (o["url"] as? String).flatMap(URL.init) { message = nil; NSWorkspace.shared.open(u) } else { message = (o["error"] as? [String: Any])?["message"] as? String ?? "The chat page did not start." }
        }
    }
}
func when(_ t: Double) -> String { let d = Date(timeIntervalSince1970: t); return d.formatted(Calendar.current.isDateInToday(d) ? .dateTime.hour().minute() : .dateTime.weekday(.abbreviated).hour().minute()) }
func short(_ n: Int) -> String { n < 1000 ? "\(n)" : n < 1_000_000 ? String(format: n < 10_000 ? "%.1fK" : "%.0fK", Double(n) / 1e3) : String(format: "%.1fM", Double(n) / 1e6) }
func span(_ s: Double) -> String { s < 60 ? "\(Int(max(0, s))) s" : s < 3600 ? "\(Int(s / 60)) min" : String(format: "%.1f h", s / 3600) }

@MainActor final class ApprovalPanel {
    let panel: NSPanel
    init(hub: Hub) {
        panel = NSPanel(contentRect: .init(x: 0, y: 0, width: 460, height: 300), styleMask: [.titled, .nonactivatingPanel, .fullSizeContentView, .utilityWindow], backing: .buffered, defer: false)
        panel.title = "Agent Hub"; panel.titleVisibility = .hidden; panel.titlebarAppearsTransparent = true; panel.level = .floating; panel.hidesOnDeactivate = false; panel.isReleasedWhenClosed = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]; panel.isMovableByWindowBackground = true
        let v = NSHostingController(rootView: ApprovalStack(hub: hub)); v.sizingOptions = .preferredContentSize; panel.contentViewController = v
    }
    func show() {
        panel.layoutIfNeeded()
        if !panel.isVisible, let f = NSScreen.main?.visibleFrame { panel.setFrameTopLeftPoint(.init(x: f.maxX - 480, y: f.maxY - 12)) }
        panel.orderFrontRegardless()
    }
    func close() { panel.orderOut(nil) }
}
