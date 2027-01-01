import SwiftUI
import Charts
import ServiceManagement
@preconcurrency import UserNotifications

final class Held<T>: ObservableObject { @Published var v: T; init(_ v: T) { self.v = v } }

let hues: [String: Color] = ["claude": .orange, "codex": .teal, "grok": .gray, "gemini": .blue, "local": .indigo, "image": .pink, "team": .purple, "compare": .mint, "speed": .indigo]

@main struct HubApp: App {
    @StateObject private var hub = Hub()
    init() { if let d = ProcessInfo.processInfo.environment["HUB_RENDER"] { Task { @MainActor in await render(d) } } }
    var body: some Scene {
        MenuBarExtra { Panel(hub: hub) } label: { Image(systemName: hub.symbol).accessibilityLabel("Agent Hub") }.menuBarExtraStyle(.window)
    }
}

struct ApprovalStack: View {
    @ObservedObject var hub: Hub
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let a = hub.state?.approvals.first { ApprovalCard(hub: hub, a: a).id(a.id) }
            if let n = hub.state?.approvals.count, n > 1 { Text("\(n - 1) more waiting").font(.caption).foregroundStyle(.secondary) }
        }.padding(16).frame(width: 460)
    }
}
struct ApprovalCard: View {
    let hub: Hub; let a: Approval
    @StateObject private var readyBox = Held<Bool>(false); private var ready: Bool { get { readyBox.v } nonmutating set { readyBox.v = newValue } }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: a.danger ? "exclamationmark.triangle.fill" : "hand.raised.fill").foregroundStyle(a.danger ? .red : hues[a.agent] ?? .blue)
                Text("\(a.name) wants to \(a.title.prefix(1).lowercased() + a.title.dropFirst())").font(.headline).lineLimit(3)
            }
            ScrollView { Text(a.detail).font(.system(.callout, design: .monospaced)).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading).padding(8) }
                .frame(minHeight: 40, maxHeight: 220).fixedSize(horizontal: false, vertical: true).background(.quaternary.opacity(0.5), in: .rect(cornerRadius: 8))
            Text(a.cwd.replacingOccurrences(of: NSHomeDirectory(), with: "~")).font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.head)
            if a.danger { Text("This can delete or publish things, so it is asked every time.").font(.caption).foregroundStyle(.red) }
            HStack {
                Button("Deny") { hub.answer(a, "deny") }
                Spacer()
                if !a.danger { Button("Allow for this session") { hub.answer(a, "session") } }
                Button("Allow once") { hub.answer(a, "once") }.buttonStyle(.borderedProminent)
            }.disabled(!ready)
            if a.easy == true { Button("Bypass permissions from now on") { hub.set("bypass", true) }.buttonStyle(.link).font(.caption).disabled(!ready).help("Ordinary work is no longer asked about. Risky things still are. Switch it off in the menu, under Home.") }
        }.task { try? await Task.sleep(for: .milliseconds(500)); ready = true }
    }
}

struct Box<C: View>: View {
    let title: String; @ViewBuilder let content: C
    var body: some View { VStack(alignment: .leading, spacing: 8) { Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(.secondary); content }.padding(10).frame(maxWidth: .infinity, alignment: .leading).background(.quaternary.opacity(0.35), in: .rect(cornerRadius: 10)) }
}

struct JobRow: View {
    let hub: Hub; let j: JobInfo
    var body: some View {
        HStack(alignment: .top) {
            Image(systemName: j.status == "waiting" ? "hand.raised.fill" : "circle.dotted").foregroundStyle(hues[j.agent] ?? .blue)
            VStack(alignment: .leading, spacing: 2) {
                Text(j.title.isEmpty ? j.name : j.title).lineLimit(2)
                TimelineView(.periodic(from: .now, by: 1)) { t in Text("\(j.name)\(j.kind == "team" ? " leads a team" : j.kind == "advisor" ? " gives advice" : j.kind == "compared" ? " answers for Compare" : ""), \(span(t.date.timeIntervalSince1970 - j.started))\(j.status == "waiting" ? ", waiting for you" : j.doing.isEmpty ? "" : ": " + j.doing)").font(.caption).foregroundStyle(.secondary).lineLimit(2) }
            }
            Spacer(); Button("Stop") { hub.post("/hub/stop", ["job": j.id]) }.controlSize(.small)
        }
    }
}
// ---- models
func modelName(_ s: HubState, _ agent: String, _ id: String) -> String {
    let ms = s.agents[agent]?.models ?? []
    return id.isEmpty ? ms.first { $0.default }?.name ?? "its own default" : ms.first { $0.id == id }?.name ?? id
}
func effortsOf(_ s: HubState, _ agent: String, _ id: String) -> [String] { let ms = s.agents[agent]?.models ?? []; return (id.isEmpty ? ms.first { $0.default } : ms.first { $0.id == id })?.efforts ?? [] }

struct EffortPicker: View {
    let title: String; let levels: [String]; let value: Binding<String>
    var body: some View { if !levels.isEmpty { Picker(title, selection: value) { ForEach([""] + levels + (value.wrappedValue.isEmpty || levels.contains(value.wrappedValue) ? [] : [value.wrappedValue]), id: \.self) { Text(effortNames[$0] ?? $0).tag($0) } } } }
}
struct SignIn: View {
    let hub: Hub; let name, command: String
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("Not signed in. Run this once in the Terminal:").font(.callout)
            HStack { Text(command).font(.system(.callout, design: .monospaced)).textSelection(.enabled); Button("Copy") { NSPasteboard.general.clearContents(); NSPasteboard.general.setString(command, forType: .string) }.controlSize(.small); Button("Check again") { hub.post("/hub/refresh", [:]) }.controlSize(.small) }
        }
    }
}

struct UsageView: View {
    @ObservedObject var hub: Hub; let s: HubState
    @StateObject private var daysBox = Held<Int>(7); private var days: Int { get { daysBox.v } nonmutating set { daysBox.v = newValue } }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Picker("", selection: $daysBox.v) { Text("Today").tag(1); Text("7 days").tag(7); Text("30 days").tag(30) }.pickerStyle(.segmented).labelsHidden()
            if let u = hub.usage {
                let sum = { (src: String, k: KeyPath<UseRow, Int>) in u.day.filter { $0.source == src }.reduce(0) { $0 + $1[keyPath: k] } }
                HStack { ForEach((s.local ? ["claude", "codex", "local"] : ["claude", "codex"]) + ["grok", "gemini"].filter { a in u.day.contains { $0.source == a } }, id: \.self) { src in Box(title: src == "local" ? "On this Mac" : names[src]!) {
                    Text(short(sum(src, \.input) + sum(src, \.output))).font(.title2.weight(.semibold)).foregroundStyle(hues[src]!)
                    Text("\(short(sum(src, \.output))) written\n\(short(sum(src, \.cached))) re-read").font(.caption).foregroundStyle(.secondary) } } }
                if days > 1 {
                    Chart(u.day) { BarMark(x: .value("Day", String($0.name.suffix(5))), y: .value("Tokens", $0.fresh)).foregroundStyle(by: .value("Who", $0.source == "local" ? "This Mac" : names[$0.source] ?? "")) }
                        .chartForegroundStyleScale(domain: ["Claude", "Codex", "Grok", "Gemini"] + (s.local ? ["This Mac"] : []), range: [Color.orange, .teal, .gray, .blue, .indigo])
                        .chartYAxis { AxisMarks { v in AxisGridLine(); AxisValueLabel { if let n = v.as(Int.self) { Text(short(n)) } } } }.frame(height: 150)
                }
                Rows(title: "By model", rows: Array(u.model.prefix(10))); Rows(title: "By project", rows: Array(u.project.prefix(12)))
                Text("New tokens read plus tokens written. Re-read tokens are repeated context from earlier in a chat; they count much less toward limits. Includes your use of the Claude and Codex apps on this Mac.").font(.caption2).foregroundStyle(.secondary)
            } else { ProgressView().frame(maxWidth: .infinity) }
        }.task(id: days) { hub.loadUsage(days) }
    }
}
struct Rows: View {
    let title: String; let rows: [UseRow]
    var body: some View { Box(title: title) { ForEach(rows) { r in HStack { Circle().fill(hues[r.source] ?? .gray).frame(width: 7, height: 7); Text(r.name).lineLimit(1).truncationMode(.middle); Spacer(); Text(short(r.fresh)).monospacedDigit(); Text("+\(short(r.cached)) re-read").font(.caption).foregroundStyle(.secondary).frame(width: 96, alignment: .trailing) }.font(.callout) } } }
}

struct PictureView: View {
    let hub: Hub; let s: HubState
    @StateObject private var textBox = Held<String>(""); private var text: String { get { textBox.v } nonmutating set { textBox.v = newValue } }
    @StateObject private var shapeBox = Held<String>("square"); private var shape: String { get { shapeBox.v } nonmutating set { shapeBox.v = newValue } }
    var job: JobInfo? { s.jobs.first { $0.agent == "image" } }
    var body: some View {
        VStack(spacing: 10) {
            Box(title: "Make a picture") {
                TextField("Describe the picture", text: $textBox.v, axis: .vertical).lineLimit(3...6).textFieldStyle(.roundedBorder)
                Picker("Shape", selection: $shapeBox.v) { Text("Square").tag("square"); Text("Landscape").tag("landscape"); Text("Portrait").tag("portrait"); Text("Wide").tag("wide"); Text("Tall").tag("tall") }
                HStack { Button("Create") { hub.post("/hub/picture", ["prompt": text, "aspect": shape]) }.buttonStyle(.borderedProminent).disabled(text.trimmingCharacters(in: .whitespaces).isEmpty || job != nil); Spacer() }
                Text(s.local ? "Can take a few minutes. The local model rests meanwhile." : "Can take a few minutes.").font(.caption).foregroundStyle(.secondary)
            }
            if let j = job { Box(title: "In progress") { JobRow(hub: hub, j: j) } }
            if let r = s.recent.first(where: { $0.agent == "image" }) {
                Box(title: "Last one from Hermes or this menu") {
                    Text(r.title).lineLimit(2)
                    if r.status == "done", let f = r.note { Button("Show it") { hub.open(f) } } else { Text(r.status == "stopped" ? "Stopped" : r.note ?? "Failed").font(.caption).foregroundStyle(.secondary) }
                }
            }
            Box(title: "Picture model") {
                Picker("Quality", selection: Binding(get: { s.settings.image_bits }, set: { hub.set("image_bits", $0) })) { Text("Choose by free memory").tag("auto"); Text("Best (8-bit)").tag("8"); Text("Less memory (4-bit)").tag("4") }
            }
            Text("In Hermes, just ask: \"make a picture of ...\". To change a picture, give its file path.").font(.caption).foregroundStyle(.secondary)
        }
    }
}

struct HistoryView: View {
    @ObservedObject var hub: Hub
    @StateObject private var openBox = Held<String?>(nil); private var open: String? { get { openBox.v } nonmutating set { openBox.v = newValue } }
    var body: some View {
        LazyVStack(alignment: .leading, spacing: 6) {
            if hub.history.isEmpty { Text("Nothing yet.").foregroundStyle(.secondary) }
            ForEach(hub.history) { h in
                VStack(alignment: .leading, spacing: 4) {
                    Button { open = open == h.id ? nil : h.id } label: {
                        HStack(alignment: .top) {
                            Image(systemName: h.status == "done" ? "checkmark.circle.fill" : h.status == "stopped" ? "stop.circle" : "xmark.circle.fill").foregroundStyle(h.status == "done" ? .green : h.status == "stopped" ? .secondary : Color.red)
                            VStack(alignment: .leading) { Text(h.title).lineLimit(open == h.id ? 6 : 1); Text("\(names[h.agent] ?? h.agent)  \(when(h.started))  \(span(h.ended - h.started))").font(.caption).foregroundStyle(.secondary) }
                            Spacer()
                        }.contentShape(.rect)
                    }.buttonStyle(.plain)
                    if open == h.id {
                        VStack(alignment: .leading, spacing: 3) {
                            if let c = h.cwd, !c.isEmpty { Button(c.replacingOccurrences(of: NSHomeDirectory(), with: "~")) { hub.open(c) }.buttonStyle(.link) }
                            if h.tokens_out ?? 0 > 0 { Text("Tokens: \(short(h.tokens_in ?? 0)) read, \(short(h.tokens_out ?? 0)) written, \(short(h.tokens_cached ?? 0)) re-read") }
                            if !h.fileList.isEmpty { Text("Changed: " + h.fileList.joined(separator: ", ")).textSelection(.enabled) }
                            if let n = h.note, !n.isEmpty, h.agent != "image" { Text(n).textSelection(.enabled) }
                        }.font(.caption).padding(.leading, 24)
                    }
                    Divider()
                }
            }
        }.task { hub.loadHistory() }
    }
}

/// For checking the design: draws every page into picture files, without showing a window.
@MainActor func render(_ dir: String) async {
    print("opens at login: \(SMAppService.mainApp.status == .enabled)"); fflush(stdout)
    let hub = Hub(quiet: true); try? await Task.sleep(for: .seconds(2))
    for w in NSApp.windows where String(describing: type(of: w)).contains("StatusBar") { print("menu bar icon: \(w.frame), visible \(w.isVisible), on screen \(w.occlusionState.contains(.visible)), \(w.screen?.localizedName ?? "no screen")") }
    print(hub.state.map { "connected on port \(Config.port), \($0.guide)" } ?? "not connected"); fflush(stdout)
    print("notifications: \(await UNUserNotificationCenter.current().notificationSettings().authorizationStatus.rawValue) (0 not answered, 1 off, 2 on)"); fflush(stdout)
    func shot<V: View>(_ v: V, _ name: String, _ size: NSSize) async {
        let w = NSWindow(contentRect: .init(origin: .init(x: -5000, y: -5000), size: size), styleMask: [.borderless], backing: .buffered, defer: false)
        let h = NSHostingView(rootView: v.background(Color(nsColor: .windowBackgroundColor))); w.contentView = h; w.orderBack(nil); try? await Task.sleep(for: .milliseconds(900))
        h.layoutSubtreeIfNeeded(); guard let r = h.bitmapImageRepForCachingDisplay(in: h.bounds) else { return }
        h.cacheDisplay(in: h.bounds, to: r); try? r.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: "\(dir)/\(name).png")); w.orderOut(nil)
    }
    for (t, o) in [("Home", nil), ("Home", "codex"), ("Models", nil), ("Models", hub.state?.models.first { ($0.engines ?? []).count > 1 }?.name ?? "-"), ("Models", hub.state?.models.first { $0.can_split == true }?.name ?? "-"), ("Agents", nil), ("Agents", "claude"), ("Agents", "team"), ("Activity", nil), ("Activity", "history"), ("Picture", nil), ("Settings", nil), ("Settings", "notes")] as [(String, String?)] {
        if t == "Activity", o == nil { hub.loadUsage(7); try? await Task.sleep(for: .seconds(4)) }
        await shot(Panel(hub: hub, start: t, open: o), t + (o.map { "-" + $0 } ?? ""), .init(width: 450, height: 600))
    }
    if hub.state?.approvals.isEmpty == false { await shot(ApprovalStack(hub: hub), "Approval", .init(width: 460, height: 340)) }
    exit(0)
}
