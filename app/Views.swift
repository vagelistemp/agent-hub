import SwiftUI
import Charts
import ServiceManagement
@preconcurrency import UserNotifications

final class Held<T>: ObservableObject { @Published var v: T; init(_ v: T) { self.v = v } }

let hues: [String: Color] = ["claude": .orange, "codex": .teal, "grok": .gray, "gemini": .blue, "local": .indigo, "image": .pink, "team": .purple, "compare": .mint]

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
            if a.easy == true { Button("Bypass permissions from now on") { hub.set("bypass", true) }.buttonStyle(.link).font(.caption).disabled(!ready).help("Ordinary work is no longer asked about. Risky things still are. Switch it off in the menu, under Now.") }
        }.task { try? await Task.sleep(for: .milliseconds(500)); ready = true }
    }
}

struct Panel: View {
    @ObservedObject var hub: Hub
    @StateObject private var tabBox: Held<String>
    private var tab: String { tabBox.v }
    init(hub: Hub, start: String = "Now") { self.hub = hub; _tabBox = .init(wrappedValue: Held(start)) }
    var body: some View {
        VStack(spacing: 0) {
            Picker("", selection: $tabBox.v) { ForEach(["Now", "Models", "Usage", "Pictures", "History", "Settings"].filter { $0 != "Pictures" || hub.state?.pictures == true }, id: \.self) { Text($0) } }.pickerStyle(.segmented).labelsHidden().padding(10)
            Divider()
            if hub.offline || hub.state == nil {
                ContentUnavailableView { Label("The hub is not running", systemImage: "bolt.horizontal.circle") } actions: {
                    Button("Start it") { hub.shell("/bin/launchctl", ["kickstart", "-k", "gui/\(getuid())/\(Config.label)"]) } }.frame(height: 420)
            } else if let s = hub.state {
                ScrollView {
                    Group {
                        switch tab {
                        case "Models": ModelsView(hub: hub, s: s)
                        case "Usage": UsageView(hub: hub, s: s)
                        case "Pictures": PictureView(hub: hub, s: s)
                        case "History": HistoryView(hub: hub)
                        case "Settings": SettingsView(hub: hub, s: s)
                        default: NowView(hub: hub, s: s)
                        }
                    }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
                }.frame(height: 500)
            }
            if let m = hub.message ?? hub.state?.error?.text {
                HStack { Text(m).font(.callout).lineLimit(3); Spacer(); if hub.message != nil { Button("OK") { hub.message = nil } } }.padding(10).background(.yellow.opacity(0.2))
            }
            Divider()
            HStack {
                Button(role: .destructive) { hub.post("/hub/stop", ["job": "all"]) } label: { Label("Stop everything", systemImage: "stop.fill") }.help("Stops all jobs")
                Spacer()
                Menu("Open") {
                    Button("Hermes") { hub.openApp("Hermes") }; Divider()
                    if let s = hub.state { if !s.notes.vault.isEmpty { Button("Notes") { hub.open(s.notes.vault) } }; Button("Logs") { hub.open(s.logs) }; Button("Guide") { hub.open(s.guide) }; Divider() }
                    Button("Quit Agent Hub menu") { NSApp.terminate(nil) }
                }.fixedSize()
            }.padding(10)
        }.frame(width: 450)
    }
}
struct Box<C: View>: View {
    let title: String; @ViewBuilder let content: C
    var body: some View { VStack(alignment: .leading, spacing: 8) { Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(.secondary); content }.padding(10).frame(maxWidth: .infinity, alignment: .leading).background(.quaternary.opacity(0.35), in: .rect(cornerRadius: 10)) }
}

struct NowView: View {
    let hub: Hub; let s: HubState
    @StateObject private var askBox = Held<ModelInfo?>(nil); private var ask: ModelInfo? { get { askBox.v } nonmutating set { askBox.v = newValue } }
    var busy: Bool { s.switching || s.picture }
    var body: some View {
        VStack(spacing: 10) {
            ForEach(s.approvals) { a in Box(title: "Waiting for you") { ApprovalCard(hub: hub, a: a) } }
            if !s.jobs.isEmpty { Box(title: "Working") { ForEach(s.jobs) { JobRow(hub: hub, j: $0) } } }
            Box(title: "Permissions") {
                Toggle(isOn: Binding(get: { s.settings.bypass }, set: { hub.set("bypass", $0) })) { Text("Bypass permissions").fontWeight(.medium).frame(maxWidth: .infinity, alignment: .leading) }.toggleStyle(.switch).controlSize(.small).tint(.orange)
                Text(s.settings.bypass ? "Commands and edits in the project run without asking. Deleting, publishing, files outside the project, connected tools and apps are still asked. This is a filter, not a wall: a script can do more than its command shows." : "You are asked, as set for each provider. Switch on to let ordinary work run without asking.").font(.caption).foregroundStyle(s.settings.bypass ? .orange : .secondary).fixedSize(horizontal: false, vertical: true)
            }
            Box(title: "Mode") {
                Picker("", selection: Binding(get: { s.settings.profile }, set: { hub.set("profile", $0) })) { Text("Save tokens").tag("save"); Text("Balanced").tag("balanced"); Text("Heavy project").tag("heavy") }.pickerStyle(.segmented).labelsHidden()
                Text(["save": s.local ? "Local models only. All subscriptions are off." : "All subscriptions are off.", "balanced": "Claude and Codex on. Handoffs stop at \(s.settings.cutoff)% of a limit.", "heavy": "Claude and Codex on, thinking harder. Handoffs stop at \(s.settings.cutoff)%."][s.settings.profile] ?? "").font(.caption).foregroundStyle(.secondary)
            }
            Box(title: "Subscriptions") { ForEach(cloud.filter { s.agents[$0]?.installed == true }, id: \.self) { AgentRow(hub: hub, s: s, agent: $0) } }
            if !s.models.isEmpty { Box(title: "Local model") {
                HStack {
                    Circle().fill(s.loaded != nil ? .green : .secondary.opacity(0.4)).frame(width: 8, height: 8)
                    Text(s.picture ? "Resting while a picture is made" : s.switching ? "Loading or unloading..." : s.loaded.map { $0 + (s.active > 0 ? " is writing" : " is ready") } ?? "Asleep. Wakes when Hermes needs it.")
                    Spacer()
                    if busy { ProgressView().controlSize(.small) }
                    if s.loaded != nil, !busy { Button("Unload") { hub.post("/hub/model", [:]) }.disabled(s.active > 0) }
                    Menu(s.loaded == nil ? "Wake" : "Change") { ForEach(s.models) { m in Button("\(m.name)  (about \(String(format: "%.0f", m.gb)) GB)") { pick(m) }.disabled(m.name == s.loaded) } }.fixedSize().disabled(busy || s.active > 0)
                }
                if let m = ask {
                    VStack(alignment: .leading) {
                        Text("\(m.name) needs about \(String(format: "%.0f", m.gb)) GB and \(String(format: "%.1f", room)) GB is free. Your Mac may get slow. Closing some apps helps.").font(.callout)
                        HStack { Button("Cancel") { ask = nil }; Button("Load anyway") { hub.post("/hub/model", ["name": m.name]); ask = nil } }
                    }.padding(8).background(.yellow.opacity(0.2), in: .rect(cornerRadius: 8))
                }
                if let p = s.memory.percent, let f = s.memory.free_gb {
                    ProgressView(value: Double(100 - p), total: 100).tint(p < 15 ? .red : p < 30 ? .orange : .green)
                    Text("Memory: \(String(format: "%.1f", f)) GB of \(s.memory.total_gb ?? 16) GB free").font(.caption).foregroundStyle(.secondary)
                }
            } }
        }
    }
    var room: Double { (s.memory.free_gb ?? 0) + (s.models.first { $0.name == s.loaded }?.gb ?? 0) }
    func pick(_ m: ModelInfo) { if m.gb > room { ask = m } else { ask = nil; hub.post("/hub/model", ["name": m.name]) } }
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
struct AgentRow: View {
    let hub: Hub; let s: HubState; let agent: String
    var using: String { let p = s.settings.picks[agent]?["solo"] ?? Pick(); return modelName(s, agent, p.model) + (p.effort.isEmpty ? "" : ", \(effortNames[p.effort] ?? p.effort)") + (p.advisor_on ? ", with advisor" : "") }
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Toggle(isOn: Binding(get: { s.settings.on(agent) }, set: { hub.set(agent + "_on", $0) })) { HStack { Text(names[agent]!).fontWeight(.medium); Text(using).font(.caption).foregroundStyle(.secondary).lineLimit(1) }.frame(maxWidth: .infinity, alignment: .leading) }.toggleStyle(.switch).controlSize(.small)
            if let l = s.limits[agent] ?? nil {
                ForEach(["5h", "week"], id: \.self) { w in
                    if let v = l.windows[w], v.count == 2, let p = v[0] {
                        HStack(spacing: 8) {
                            Text(w == "5h" ? "5 hours" : "Week").font(.caption).frame(width: 48, alignment: .leading)
                            ProgressView(value: min(p, 100), total: 100).tint(p >= Double(s.settings.warn) ? .red : hues[agent])
                            Text("\(Int(p))%").font(.caption.monospacedDigit()).frame(width: 34, alignment: .trailing)
                            Text(v[1].map { $0 > Date().timeIntervalSince1970 ? "resets " + when($0) : "was reset" } ?? "").font(.caption).foregroundStyle(.secondary).frame(width: 104, alignment: .leading)
                        }
                    }
                }
                Text("As of \(when(l.at))\(agent == "claude" ? ". Updates when Claude runs through Hermes." : "")").font(.caption2).foregroundStyle(.secondary)
            } else { Text(["claude": "Limits appear after Claude's first job from Hermes.", "codex": "Limits not read yet."][agent] ?? "\(names[agent]!) does not tell the hub how much of its limit is used.").font(.caption).foregroundStyle(.secondary) }
        }.padding(.vertical, 2)
        .task { if agent == "codex" { hub.post("/hub/refresh", [:]) } }
    }
}

// ---- models
func modelName(_ s: HubState, _ agent: String, _ id: String) -> String {
    let ms = s.agents[agent]?.models ?? []
    return id.isEmpty ? ms.first { $0.default }?.name ?? "its own default" : ms.first { $0.id == id }?.name ?? id
}
func effortsOf(_ s: HubState, _ agent: String, _ id: String) -> [String] { let ms = s.agents[agent]?.models ?? []; return (id.isEmpty ? ms.first { $0.default } : ms.first { $0.id == id })?.efforts ?? [] }

/// Which layers of a local model work on the graphics chip, and three ways to divide them.
struct SplitBox: View {
    let hub: Hub; let s: HubState
    let about = ["gpu": "Reads long texts fastest. Leaves the least memory for other apps.", "balanced": "Writes about as fast, reads a little slower. Leaves more memory for other apps.", "cpu": "Easiest on the graphics chip and leaves the most memory. Reads and writes slower."]
    var body: some View {
        Box(title: "Local models: GPU and CPU") {
            ForEach(s.models.filter { $0.runs != nil }) { m in
                VStack(alignment: .leading, spacing: 5) {
                    HStack { Text(m.name).fontWeight(.medium); if m.name == s.loaded { Text("awake").font(.caption).foregroundStyle(.green) }; Spacer(); Text(note(m)).font(.caption).foregroundStyle(.secondary) }
                    if m.can_split == true, let n = m.layers, let c = m.cpu {
                        HStack(spacing: 1.5) { ForEach(0..<min(n, 120), id: \.self) { i in RoundedRectangle(cornerRadius: 1).fill(i < c ? Color.orange : .indigo).frame(height: 12) } }
                            .accessibilityElement().accessibilityLabel("\(c) of \(n) layers use the CPU")
                        Picker("How \(m.name) is divided", selection: Binding(get: { m.split ?? "" }, set: { hub.post("/hub/split", ["name": m.name, "mode": $0]) })) {
                            Text("GPU heavy").tag("gpu"); Text("Balanced").tag("balanced"); Text("CPU heavy").tag("cpu") }.pickerStyle(.segmented).labelsHidden().disabled(s.switching || s.picture)
                        Text(m.later == true ? (s.switching ? "Loading again with the new mode..." : "The new mode starts with your next message.") : about[m.split ?? ""] ?? "Set by hand in the models file.").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                    }
                }.padding(.vertical, 3)
            }
            if s.models.contains(where: { $0.can_split == true }) {
                HStack(spacing: 5) { RoundedRectangle(cornerRadius: 2).fill(.indigo).frame(width: 9, height: 9); Text("all on GPU"); RoundedRectangle(cornerRadius: 2).fill(.orange).frame(width: 9, height: 9).padding(.leading, 6); Text("heavy part on CPU") }.font(.caption).foregroundStyle(.secondary)
            }
        }
    }
    func note(_ m: ModelInfo) -> String {
        if m.runs == "npu" { return "runs on the NPU" }
        if m.runs == "splash" { return "runs on Splash, the faster engine" }
        let n = m.layers ?? 0; if m.can_split == true { return "\(m.cpu ?? 0) of \(n) layers use the CPU" }
        return n > 0 ? "\(n) layers, all on GPU" : "all on GPU"
    }
}

struct ModelsView: View {
    @ObservedObject var hub: Hub; let s: HubState
    @StateObject private var useBox: Held<String>
    init(hub: Hub, s: HubState, use: String = "solo") { self.hub = hub; self.s = s; _useBox = .init(wrappedValue: Held(use)) }
    var use: String { useBox.v }
    var team: [String] { (cloud + (s.local ? ["local"] : [])).filter { s.settings.picks[$0]?["team"]?.use == true && (s.blocked[$0] ?? "").isEmpty } }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Picker("", selection: $useBox.v) { Text("My chats").tag("solo"); Text("Team").tag("team"); Text("Compare").tag("compare") }.pickerStyle(.segmented).labelsHidden()
            if use == "solo", !s.models.isEmpty { SplitBox(hub: hub, s: s) }
            SetupsBox(hub: hub, s: s)
            Text(use == "solo" ? "For your own chats, pick the model and effort in Hermes. Here you choose who is on and who gives advice. Model and effort here are for jobs Hermes hands off." : use == "compare" ? "Pick \"compare\" in Hermes and ask one question. Everyone switched on here answers side by side. They only read. Then reply \"judge\" to have the answers weighed." : "Pick \"team\" in Hermes. The lead makes a plan, everyone switched on here gets the tasks that suit them, and somebody else reviews.").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if use == "team" {
                Box(title: "Roles") {
                    Picker("Leads and plans", selection: Binding(get: { s.settings.lead }, set: { hub.set("lead", $0) })) { ForEach(cloud, id: \.self) { Text(names[$0]!).tag($0) } }
                    Picker("Reviews", selection: Binding(get: { s.settings.reviewer }, set: { hub.set("reviewer", $0) })) { Text("Automatic (not the lead)").tag(""); ForEach(cloud, id: \.self) { Text(names[$0]!).tag($0) } }
                    Text(team.isEmpty ? "Nobody is ready to take part." : "Ready now: " + team.map { names[$0]! }.joined(separator: ", ")).font(.caption).foregroundStyle(team.isEmpty ? .red : .secondary)
                    if !(s.blocked[s.settings.lead] ?? "").isEmpty { Text("The lead cannot work now: \(s.blocked[s.settings.lead]!).").font(.caption).foregroundStyle(.red) }
                }
            }
            ForEach(use == "solo" || !s.local ? cloud : cloud + ["local"], id: \.self) { ProviderCard(hub: hub, s: s, agent: $0, use: use) }
        }.task { hub.post("/hub/refresh", [:]) }
    }
}
struct SetupsBox: View {
    let hub: Hub; let s: HubState
    var body: some View {
        Box(title: "One-click setups") {
            HStack {
                ForEach(s.setups) { x in
                    Button { hub.post("/hub/setup", ["name": x.id]) } label: { Label(x.name, systemImage: x.active ? "checkmark.circle.fill" : ["cheap": "leaf", "best": "star", "second": "person.2"][x.id] ?? "circle").frame(maxWidth: .infinity) }.tint(x.active ? .accentColor : nil).help(x.about)
                }
            }
            Text(s.setups.first(where: \.active)?.about ?? "Sets models, effort and advisors for My chats, Team and Compare at once. Who is switched on stays as it is.").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if !s.settings.picks_before.isEmpty { Button("Back to my own choices") { hub.post("/hub/setup", ["name": "undo"]) }.controlSize(.small) }
        }
    }
}
struct ProviderCard: View {
    let hub: Hub; let s: HubState; let agent, use: String
    var p: Pick { s.settings.picks[agent]?[use] ?? Pick() }
    var info: AgentInfo? { s.agents[agent] }
    var on: Bool { use == "solo" ? s.settings.on(agent) : p.use }
    func bind(_ v: String, _ k: String) -> Binding<String> { Binding(get: { v }, set: { hub.pick(agent, use, k, $0) }) }
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Toggle(isOn: Binding(get: { on }, set: { use == "solo" ? hub.set(agent + "_on", $0) : hub.pick(agent, use, "use", $0) })) {
                HStack(spacing: 7) { Circle().fill(hues[agent] ?? .gray).frame(width: 9, height: 9); Text(names[agent]!).font(.headline) }.frame(maxWidth: .infinity, alignment: .leading)
            }.toggleStyle(.switch).controlSize(.small)
            Text(info?.good_at ?? "").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            if info?.installed == false { Label("Not installed on this Mac yet.", systemImage: "arrow.down.circle").font(.callout) }
            else if info?.problem.contains("signed in") == true { SignIn(hub: hub, name: names[agent]!, command: info!.login) }
            else if agent != "local" { Group {
                if use == "solo", !on { Text(s.settings.profile == "save" ? "Off because the mode is Save tokens. You can still choose:" : "Off. You can still choose:").font(.caption).foregroundStyle(.orange) }
                else if use != "solo", on, let b = s.blocked[agent], !b.isEmpty { Text("Not taking part now: \(b).").font(.caption).foregroundStyle(.orange) }
                Picker("Model", selection: bind(p.model, "model")) {
                    Text("Automatic (\(modelName(s, agent, "")))").tag("")
                    ForEach((info?.models ?? []).filter { !$0.older }) { Text($0.name).tag($0.id) }
                    let old = (info?.models ?? []).filter(\.older)
                    if !old.isEmpty { Section("Older") { ForEach(old) { Text($0.name).tag($0.id) } } }
                    if !p.model.isEmpty, info?.models.contains(where: { $0.id == p.model }) != true { Text(p.model).tag(p.model) }
                }
                if let a = info?.models.first(where: { $0.id == p.model })?.about, !a.isEmpty { Text(a).font(.caption).foregroundStyle(.secondary) }
                EffortPicker(title: "Effort", levels: effortsOf(s, agent, p.model), value: bind(p.effort, "effort"))
                if use != "compare" { Toggle("Advisor: may ask another model for advice", isOn: Binding(get: { p.advisor_on }, set: { hub.pick(agent, use, "advisor_on", $0) })).toggleStyle(.checkbox) }
                if p.advisor_on, use != "compare" { VStack(alignment: .leading, spacing: 8) {
                    Picker("Advisor", selection: bind(p.advisor, "advisor")) {
                        ForEach(cloud.filter { s.agents[$0]?.installed == true }, id: \.self) { a in Section(names[a]!) {
                            Text("\(names[a]!): automatic").tag(a + ":"); ForEach((s.agents[a]?.models ?? []).filter { !$0.older }) { Text($0.name).tag(a + ":" + $0.id) } } }
                    }
                    let q = p.advisor.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false).map(String.init)
                    if q.count == 2 { EffortPicker(title: "Its effort", levels: effortsOf(s, q[0], q[1]), value: bind(p.advisor_effort, "advisor_effort")) }
                    if q == [agent, p.model] { Text("Same model as above: a second look, not a stronger one.").font(.caption).foregroundStyle(.orange) }
                    if q.count == 2, let b = s.blocked[q[0]], !b.isEmpty { Text("Not available now: \(b).").font(.caption).foregroundStyle(.red) }
                }.padding(.leading, 18) }
            }.opacity(on ? 1 : 0.6) }
        }.padding(10).frame(maxWidth: .infinity, alignment: .leading).background(.quaternary.opacity(0.35), in: .rect(cornerRadius: 10))
    }
}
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

struct SettingsView: View {
    @ObservedObject var hub: Hub; let s: HubState
    @StateObject private var loginBox = Held<Bool>(SMAppService.mainApp.status == .enabled); private var login: Bool { get { loginBox.v } nonmutating set { loginBox.v = newValue } }
    func bind<T>(_ k: KeyPath<HubSettings, T>, _ name: String) -> Binding<T> { Binding(get: { s.settings[keyPath: k] }, set: { hub.set(name, $0) }) }
    func modes(_ l: String, _ b: Binding<String>) -> some View { Picker(l, selection: b) { ForEach(modeNames, id: \.0) { Text($0.1).tag($0.0) } } }
    var body: some View {
        VStack(spacing: 10) {
            Box(title: "What they may do in new chats") {
                ForEach(cloud.filter { s.agents[$0]?.installed == true }, id: \.self) { a in modes(names[a]!, Binding(get: { s.settings.mode(a) }, set: { hub.set(a + "_mode", $0) })) }
                modes("Handoffs", bind(\.handoff_mode, "handoff_mode"))
                Toggle("When I'm away, ask in the chat too", isOn: bind(\.chat_ok, "chat_ok"))
                Text("After about 2 minutes without you at this Mac, the question appears in the Hermes chat. Reply yes or no there, also from your phone.").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                Text("Reading files in the project never asks. Deleting, pushing and publishing always ask, in every mode.").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            if !s.sessions.filter({ !["team", "compare"].contains($0.agent) }).isEmpty { Box(title: "Recent chats") { ForEach(s.sessions.filter { !["team", "compare"].contains($0.agent) }.prefix(6)) { x in
                HStack {
                    VStack(alignment: .leading) { Text(x.title ?? "").lineLimit(1); Text("\(names[x.agent] ?? "") in \((x.cwd as NSString).lastPathComponent)").font(.caption).foregroundStyle(.secondary).lineLimit(1) }.frame(maxWidth: .infinity, alignment: .leading)
                    Picker("", selection: Binding(get: { x.mode }, set: { hub.post("/hub/mode", ["key": x.key, "mode": $0]) })) { Text("Plan only").tag("plan"); Text("Ask me").tag("ask"); Text("Edit freely").tag("edits") }.labelsHidden().frame(width: 120)
                } } } }
            Box(title: s.notes.vault.isEmpty ? "Chrome" : "Notes and Chrome") {
                if !s.notes.vault.isEmpty {
                Picker("Notes they may read", selection: bind(\.notes, "notes")) { Text("None").tag("off"); Text("Project notes").tag("projects"); Text("All notes").tag("all") }
                if s.settings.notes != "off" { HStack { Text("Shared with"); Spacer(); ForEach(cloud, id: \.self) { a in Toggle(names[a]!, isOn: Binding(get: { s.settings.notes_for.contains(a) }, set: { on in hub.set("notes_for", on ? s.settings.notes_for + [a] : s.settings.notes_for.filter { $0 != a }) })).toggleStyle(.checkbox) } } }
                Toggle("Keep a log note per project", isOn: bind(\.project_log, "project_log"))
                Text("They write only in \(s.notes.folder)/Projects. What they read goes to that company.").font(.caption).foregroundStyle(.secondary)
                Toggle("Write my Claude Code, Codex and Hermes chats into my notes", isOn: bind(\.journal, "journal"))
                Text("One note per chat and one per day, in \(s.notes.folder)/logs. Made on this Mac from the programs' own logs, without tokens. Keys and passwords are taken out where they are recognised.").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }
                Toggle("Claude may use your Chrome (needs the Claude extension)", isOn: bind(\.claude_chrome, "claude_chrome"))
            }
            Box(title: "Limits") {
                Stepper("Warn me at \(s.settings.warn)%", value: bind(\.warn, "warn"), in: 10...100, step: 5)
                Stepper("Stop handoffs and teamwork at \(s.settings.cutoff)%", value: bind(\.cutoff, "cutoff"), in: 10...100, step: 5)
                Picker("Handoffs think", selection: bind(\.handoff_effort, "handoff_effort")) { Text("Quickly").tag("low"); Text("Normally").tag("medium"); Text("Hard").tag("high") }
                Text("Chats you open with Claude or Codex yourself are never cut off.").font(.caption).foregroundStyle(.secondary)
            }
            Box(title: "This Mac") {
                if let v = s.version { Text("Agent Hub \(v)").font(.caption).foregroundStyle(.secondary) }
                if hub.muted { HStack { Text("Notifications are off for Agent Hub.").foregroundStyle(.orange); Spacer(); Button("Turn on...") { NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=\(Bundle.main.bundleIdentifier ?? "")")!) } } }
                if !s.models.isEmpty { Stepper("Unload the model after \(s.settings.idle_min) min without use", value: bind(\.idle_min, "idle_min"), in: 5...120, step: 5) }
                Toggle("Open this menu at login", isOn: $loginBox.v).onChange(of: login) { _, on in
                    do { if on { try SMAppService.mainApp.register() } else { try SMAppService.mainApp.unregister() } } catch { hub.message = "macOS did not allow it: \(error.localizedDescription)"; login = SMAppService.mainApp.status == .enabled } }
            }
        }.task { hub.checkMuted() }
    }
}

/// For checking the design: draws every page into picture files, without showing a window.
@MainActor func render(_ dir: String) async {
    print("opens at login: \(SMAppService.mainApp.status == .enabled)"); fflush(stdout)
    let hub = Hub(quiet: true); try? await Task.sleep(for: .seconds(2))
    for w in NSApp.windows where String(describing: type(of: w)).contains("StatusBar") { print("menu bar icon: \(w.frame), visible \(w.isVisible), on screen \(w.occlusionState.contains(.visible)), \(w.screen?.localizedName ?? "no screen")") }
    print("notifications: \(await UNUserNotificationCenter.current().notificationSettings().authorizationStatus.rawValue) (0 not answered, 1 off, 2 on)"); fflush(stdout)
    func shot<V: View>(_ v: V, _ name: String, _ size: NSSize) async {
        let w = NSWindow(contentRect: .init(origin: .init(x: -5000, y: -5000), size: size), styleMask: [.borderless], backing: .buffered, defer: false)
        let h = NSHostingView(rootView: v.background(Color(nsColor: .windowBackgroundColor))); w.contentView = h; w.orderBack(nil); try? await Task.sleep(for: .milliseconds(900))
        h.layoutSubtreeIfNeeded(); guard let r = h.bitmapImageRepForCachingDisplay(in: h.bounds) else { return }
        h.cacheDisplay(in: h.bounds, to: r); try? r.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: "\(dir)/\(name).png")); w.orderOut(nil)
    }
    for t in ["Now", "Models", "Usage", "Pictures", "History", "Settings"] { await shot(Panel(hub: hub, start: t), t, .init(width: 450, height: 640)) }
    if let s = hub.state { for u in ["solo", "team", "compare"] { await shot(ModelsView(hub: hub, s: s, use: u).padding(12), "Models-" + u, .init(width: 450, height: 1250)) }; await shot(SettingsView(hub: hub, s: s).padding(12), "Settings-all", .init(width: 450, height: 1100)) }
    if hub.state?.approvals.isEmpty == false { await shot(ApprovalStack(hub: hub), "Approval", .init(width: 460, height: 340)) }
    exit(0)
}
