import SwiftUI
import ServiceManagement

// ---- the window
struct Panel: View {
    @ObservedObject var hub: Hub
    @StateObject private var tabBox: Held<String>
    private let open: String?   // for the design check: a row that starts open
    init(hub: Hub, start: String = "Home", open: String? = nil) { self.hub = hub; self.open = open; _tabBox = .init(wrappedValue: Held(start)) }
    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 8) {
                Picker("Page", selection: $tabBox.v) { ForEach(["Home", "Models", "Agents", "Media", "Activity"].filter { $0 != "Models" || hub.state?.models.isEmpty == false }, id: \.self) { Text($0) } }.pickerStyle(.segmented).labelsHidden().fixedSize()
                Spacer()
                Button { tabBox.v = tabBox.v == "Settings" ? "Home" : "Settings" } label: { Image(systemName: tabBox.v == "Settings" ? "gearshape.fill" : "gearshape").font(.title3).frame(width: 26, height: 24).contentShape(.rect) }
                    .buttonStyle(.plain).foregroundStyle(tabBox.v == "Settings" ? Color.accentColor : .secondary).help("Settings").accessibilityLabel("Settings")
            }.padding(.horizontal, 12).padding(.vertical, 10)
            Divider()
            if hub.offline || hub.state == nil {
                ContentUnavailableView { Label("The hub is not running", systemImage: "bolt.horizontal.circle") } actions: {
                    Button("Start it") { hub.shell("/bin/launchctl", ["kickstart", "-k", "gui/\(getuid())/\(Config.label)"]) } }.frame(height: 420)
            } else if let s = hub.state {
                ScrollView {
                    VStack(alignment: .leading, spacing: 10) {
                        if tabBox.v != "Home", !s.approvals.isEmpty { Approvals(hub: hub, s: s) }
                        switch tabBox.v {
                        case "Models": ModelsView(hub: hub, s: s, open: open)
                        case "Agents": AgentsView(hub: hub, s: s, open: open)
                        case "Activity": ActivityView(hub: hub, s: s, show: open ?? "usage")
                        case "Media": MediaView(hub: hub, s: s, open: open)
                        case "Settings": SettingsView(hub: hub, s: s, open: open)
                        default: HomeView(hub: hub, s: s, open: open)
                        }
                    }.padding(12).frame(maxWidth: .infinity, alignment: .leading)
                }.frame(height: 500)
            }
            if let m = hub.message ?? hub.state?.error?.text {
                HStack { Text(m).font(.callout).lineLimit(4); Spacer(); if hub.message != nil { Button("OK") { hub.message = nil } } }.padding(10).background(.yellow.opacity(0.2))
            }
            Divider()
            HStack(spacing: 8) {
                Button { hub.openApp("Hermes") } label: { Label("Hermes", systemImage: "bubble.left.and.bubble.right") }
                let pages = (hub.state?.models ?? []).filter { $0.page == true }
                if !pages.isEmpty { Menu { ForEach(pages) { m in Button(m.label) { hub.chat(m) } } } label: { Label("Chat page", systemImage: "globe") }.fixedSize().help("A plain chat in your browser with one of your local models") }
                Menu {
                    if let s = hub.state { if !s.notes.vault.isEmpty { Button("Notes") { hub.open(s.notes.vault) } }; Button("Logs") { hub.open(s.logs) }; Button("Guide") { hub.open(s.guide) }; Divider() }
                    Button("Quit Agent Hub menu") { NSApp.terminate(nil) }
                } label: { Image(systemName: "ellipsis") }.menuIndicator(.hidden).fixedSize().accessibilityLabel("More")
                Spacer(minLength: 0)
                Button(role: .destructive) { hub.post("/hub/stop", ["job": "all"]) } label: { Label("Stop all", systemImage: "stop.fill") }.help("Stops all jobs" + (hub.state?.models.isEmpty == false ? " and unloads the local model" : ""))
            }.controlSize(.small).padding(10)
        }.frame(width: 450)
    }
}

// ---- parts
struct Card<C: View>: View {
    @ViewBuilder let content: C
    var body: some View { VStack(alignment: .leading, spacing: 10) { content }.padding(12).frame(maxWidth: .infinity, alignment: .leading).background(.quaternary.opacity(0.35), in: .rect(cornerRadius: 12)) }
}
struct Note: View { let t: String; var c: Color = .secondary; init(_ t: String, _ c: Color = .secondary) { self.t = t; self.c = c }
    var body: some View { Text(t).font(.caption).foregroundStyle(c).fixedSize(horizontal: false, vertical: true) } }
struct Line<C: View>: View {   // a name on the left, its control on the right
    let t: String; @ViewBuilder let content: C
    var body: some View { HStack { Text(t); Spacer(); content } }
}
/// A row that opens to show its details. Only one on a page is open.
struct Fold<T: View, C: View>: View {
    let id, title, sub: String; var dot: Color? = nil; var subColor: Color = .secondary; @ObservedObject var open: Held<String?>
    @ViewBuilder let side: T; @ViewBuilder let content: C
    var on: Bool { open.v == id }
    var body: some View {
        Card {
            HStack(spacing: 8) {
                Button { withAnimation(.easeOut(duration: 0.15)) { open.v = on ? nil : id } } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "chevron.right").font(.caption2.weight(.semibold)).foregroundStyle(.tertiary).rotationEffect(.degrees(on ? 90 : 0))
                        if let dot { Circle().fill(dot).frame(width: 8, height: 8) }
                        VStack(alignment: .leading, spacing: 1) { Text(title).fontWeight(.medium); if !sub.isEmpty { Text(sub).font(.caption).foregroundStyle(subColor).lineLimit(on ? 3 : 1) } }
                        Spacer(minLength: 4)
                    }.contentShape(.rect)
                }.buttonStyle(.plain).accessibilityLabel("\(title), \(sub)").accessibilityHint(on ? "Closes the details" : "Shows the details")
                side
            }
            if on { Divider(); content }
        }
    }
}
struct Approvals: View { let hub: Hub; let s: HubState
    var body: some View { ForEach(s.approvals) { a in Box(title: "Waiting for you") { ApprovalCard(hub: hub, a: a) } } } }

// ---- home
struct HomeView: View {
    let hub: Hub; let s: HubState
    @StateObject private var askBox = Held<ModelInfo?>(nil)
    @StateObject private var open: Held<String?>
    init(hub: Hub, s: HubState, open: String?) { self.hub = hub; self.s = s; _open = .init(wrappedValue: Held(open)) }
    var busy: Bool { s.switching || s.picture }
    var now: ModelInfo? { s.models.first { $0.name == s.loaded } }
    var body: some View {
        Approvals(hub: hub, s: s)
        if !s.jobs.isEmpty { Box(title: "Working") { ForEach(s.jobs) { JobRow(hub: hub, j: $0) } } }
        if !s.models.isEmpty { Card {
            HStack(spacing: 10) {
                Circle().fill(now != nil ? .green : .secondary.opacity(0.4)).frame(width: 9, height: 9)
                VStack(alignment: .leading, spacing: 1) {
                    Text(now?.label ?? (s.picture ? "Resting" : s.switching ? "One moment" : "No model awake")).font(.headline)
                    Text(s.picture ? "A picture is being made" : s.switching ? "Loading or unloading..." : now.map { (s.active > 0 ? "Writing" : "Ready") + " on " + (engineNames[$0.engine ?? ""] ?? "this Mac") } ?? "One wakes when Hermes needs it").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                if busy { ProgressView().controlSize(.small) }
                if now != nil, !busy { Button("Unload") { hub.post("/hub/model", [:]) }.disabled(s.active > 0) }
                Menu(now == nil ? "Wake" : "Change") { ForEach(s.models) { m in Button(m.label) { pick(m) }.disabled(m.name == s.loaded) } }.fixedSize().disabled(busy || s.active > 0)
            }
            if let t = now?.backup_until { Note("Splash did not work, so this runs on its backup, llama.cpp. Splash is tried again when the model next loads after \(when(t)).", .orange) }
            if let m = askBox.v {
                VStack(alignment: .leading) {
                    Text("Only \(String(format: "%.1f", room)) GB of memory is free. Your Mac may get slow with \(m.label). Closing some apps helps.").font(.callout).fixedSize(horizontal: false, vertical: true)
                    HStack { Button("Cancel") { askBox.v = nil }; Button("Load anyway") { hub.post("/hub/model", ["name": m.name]); askBox.v = nil } }
                }.padding(8).background(.yellow.opacity(0.2), in: .rect(cornerRadius: 8))
            }
            if let p = s.memory.percent, let f = s.memory.free_gb {
                HStack(spacing: 10) { Text("Memory").font(.caption).foregroundStyle(.secondary); ProgressView(value: Double(100 - p), total: 100).tint(p < 15 ? .red : p < 30 ? .orange : .green); Text("\(String(format: "%.1f", f)) GB free").font(.caption.monospacedDigit()).foregroundStyle(.secondary) }
            }
        } }
        Card {
            Text("Who works").fontWeight(.medium)
            Picker("Who works", selection: Binding(get: { s.settings.profile }, set: { hub.set("profile", $0) })) { Text(s.models.isEmpty ? "Save tokens" : "Only this Mac").tag("save"); Text("Balanced").tag("balanced"); Text("Heavy project").tag("heavy") }.pickerStyle(.segmented).labelsHidden()
            Note(["save": "All subscriptions are off.", "balanced": "With Claude and Codex, up to \(s.settings.cutoff)% of a limit.", "heavy": "Claude and Codex think harder, up to \(s.settings.cutoff)% of a limit."][s.settings.profile] ?? "")
            Divider()
            ForEach(cloud.filter { s.agents[$0]?.installed == true }, id: \.self) { AgentLine(hub: hub, s: s, agent: $0, open: open) }
        }
        Card {
            Toggle(isOn: Binding(get: { s.settings.bypass }, set: { hub.set("bypass", $0) })) { VStack(alignment: .leading, spacing: 1) { Text("Bypass permissions").fontWeight(.medium); Note(s.settings.bypass ? "Ordinary commands and edits run without asking" : "You are asked before commands") }.frame(maxWidth: .infinity, alignment: .leading) }.toggleStyle(.switch).controlSize(.small).tint(.orange)
            if s.settings.bypass { Note("Deleting, publishing, files outside the project, connected tools and apps are still asked. This is a filter, not a wall: a script can do more than its command shows.", .orange) }
        }
    }
    var room: Double { (s.memory.free_gb ?? 0) + min(now?.gb ?? 0, 8) }   // the model that is awake makes room first
    /// The big models read most of their file from the disk as they go, so they need far less memory than their size.
    func pick(_ m: ModelInfo) { if min(m.gb, 4) > room { askBox.v = m } else { askBox.v = nil; hub.post("/hub/model", ["name": m.name]) } }
}
/// One subscription on one line: how much of its limit is used, and its switch. A click shows the rest.
struct AgentLine: View {
    let hub: Hub; let s: HubState; let agent: String; @ObservedObject var open: Held<String?>
    var l: Limit? { s.limits[agent] ?? nil }
    func used(_ w: String) -> Double? { guard let v = l?.windows[w], v.count == 2, let p = v[0] else { return nil }; return p }
    var most: (String, Double)? { ["5h", "week"].compactMap { w in used(w).map { (w, $0) } }.max { $0.1 < $1.1 } }
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Button { withAnimation(.easeOut(duration: 0.15)) { open.v = open.v == agent ? nil : agent } } label: {
                    HStack(spacing: 8) {
                        Circle().fill(hues[agent] ?? .gray).frame(width: 8, height: 8); Text(names[agent]!).frame(width: 58, alignment: .leading)
                        if let (w, p) = most { ProgressView(value: min(p, 100), total: 100).tint(p >= Double(s.settings.warn) ? .red : hues[agent]); Text("\(Int(p))% of \(w == "5h" ? "5 hours" : "week")").font(.caption.monospacedDigit()).foregroundStyle(.secondary).frame(width: 98, alignment: .leading) }
                        else { Text("limit not known").font(.caption).foregroundStyle(.tertiary); Spacer() }
                        Image(systemName: "chevron.right").font(.caption2.weight(.semibold)).foregroundStyle(.tertiary).rotationEffect(.degrees(open.v == agent ? 90 : 0))
                    }.contentShape(.rect)
                }.buttonStyle(.plain)
                Toggle(names[agent]!, isOn: Binding(get: { s.settings.on(agent) }, set: { hub.set(agent + "_on", $0) })).toggleStyle(.switch).controlSize(.mini).labelsHidden()
            }
            if open.v == agent { VStack(alignment: .leading, spacing: 4) {
                ForEach(["5h", "week"], id: \.self) { w in if let p = used(w) { Note("\(w == "5h" ? "5 hours" : "Week"): \(Int(p))%, " + ((l?.windows[w]?[1]).map { $0 > Date().timeIntervalSince1970 ? "resets " + when($0) : "was reset since" } ?? "")) } }
                if let l { Note("As of \(when(l.at))\(agent == "claude" ? ". Updates when Claude runs through Hermes." : "")") } else { Note(["claude": "Shown after Claude's first job from Hermes.", "codex": "Not read yet."][agent] ?? "\(names[agent]!) does not tell how much of its limit is used.") }
            }.padding(.leading, 16) }
        }.task { if agent == "codex" { hub.post("/hub/refresh", [:]) } }
    }
}

// ---- local models
struct ModelsView: View {
    let hub: Hub; let s: HubState
    @StateObject private var open: Held<String?>
    init(hub: Hub, s: HubState, open: String?) { self.hub = hub; self.s = s; _open = .init(wrappedValue: Held(open)) }
    var body: some View { ForEach(s.models) { ModelRow(hub: hub, s: s, m: $0, open: open) } }
}
struct ModelRow: View {
    let hub: Hub; let s: HubState; let m: ModelInfo; let open: Held<String?>
    var l: [String] { m.engines ?? [] }
    var fastest: Double? { m.speeds?[m.engine ?? ""]?.write }
    var testing: JobInfo? { s.jobs.first { $0.agent == "speed" && $0.title == m.label } }
    let splits = ["gpu": "Reads long texts fastest. Leaves the least memory for other apps.", "balanced": "Writes about as fast, reads a little slower. Leaves more memory for other apps.", "cpu": "Leaves the most memory. Reads and writes slower."]
    var body: some View {
        Fold(id: m.name, title: m.label, sub: m.about ?? "", dot: m.name == s.loaded ? .green : .secondary.opacity(0.3), open: open) {
            VStack(alignment: .trailing, spacing: 1) { Text(engineNames[m.engine ?? ""] ?? "").font(.callout); Text(fastest.map { "\(Int($0)) tokens/s" } ?? "not measured").font(.caption).foregroundStyle(.secondary) }
        } content: {
            if l.count > 1 {
                Line(t: "Engine") { Picker("Engine", selection: Binding(get: { m.choice ?? "auto" }, set: { hub.post("/hub/engine", ["name": m.name, "engine": $0]) })) { Text("Automatic").tag("auto"); ForEach(l, id: \.self) { Text(engineNames[$0] ?? $0).tag($0) } }.pickerStyle(.segmented).labelsHidden().fixedSize().disabled(s.switching || s.picture) }
                if let t = m.backup_until { Note("Splash did not work, so llama.cpp is used. Splash is tried again after \(when(t)).", .orange) }
                else { Note(["auto": "Uses \(engineNames[l[0]] ?? ""), the faster one. If it fails, \(engineNames[l[1]] ?? "") takes over.", "splash": "Always Splash. If it fails you get a message, not the backup.", "llama": "Always llama.cpp. Slower, but you choose how much the graphics chip does."][m.choice ?? "auto"] ?? "") }
            } else { Line(t: "Engine") { Text("\(engineNames[l.first ?? ""] ?? "") only").foregroundStyle(.secondary) } }
            if m.can_split == true, let n = m.layers, let c = m.cpu {
                Line(t: "Work on") { Picker("How \(m.label) is divided", selection: Binding(get: { m.split ?? "" }, set: { hub.post("/hub/split", ["name": m.name, "mode": $0]) })) { Text("GPU heavy").tag("gpu"); Text("Balanced").tag("balanced"); Text("CPU heavy").tag("cpu") }.pickerStyle(.segmented).labelsHidden().fixedSize().disabled(s.switching || s.picture) }
                HStack(spacing: 1.5) { ForEach(0..<min(n, 120), id: \.self) { i in RoundedRectangle(cornerRadius: 1).fill(i < c ? Color.orange : .indigo).frame(height: 8) } }.accessibilityElement().accessibilityLabel("\(c) of \(n) layers use the CPU")
                Note("\(c) of \(n) layers use the CPU (orange). " + (m.later == true ? (s.switching ? "Loading again with the new choice..." : "The new choice starts with your next message.") : splits[m.split ?? ""] ?? "Set by hand in the models file."))
            }
            Divider()
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Speed on this Mac")
                    if let t = testing { HStack(spacing: 6) { ProgressView().controlSize(.mini); Note(t.doing.isEmpty ? "starting" : t.doing) } }
                    let got = l.filter { m.speeds?[$0] != nil }
                    if got.isEmpty, testing == nil { Note("Not measured yet. Takes about a minute.") }
                    ForEach(got, id: \.self) { e in let v = m.speeds![e]!; Note("\(engineNames[e] ?? e): writes \(Int(v.write)), reads \(v.read) tokens/s\(v.battery ? " (on battery)" : "")") }
                }
                Spacer()
                if let t = testing { Button("Stop") { hub.post("/hub/stop", ["job": t.id]) } } else { Button("Test speed") { hub.post("/hub/speed", ["name": m.name]) }.disabled(s.switching || s.picture || s.active > 0 || !s.jobs.isEmpty) }
            }
            HStack {
                if m.name == s.loaded { Button("Unload") { hub.post("/hub/model", [:]) }.disabled(s.active > 0 || s.switching) } else { Button("Wake") { hub.post("/hub/model", ["name": m.name]) }.disabled(s.active > 0 || s.switching || s.picture) }
                if m.page == true { Button("Open chat page") { hub.chat(m) }.disabled(s.active > 0 || s.switching || s.picture) }
                Spacer(); Note((m.runs == "npu" || m.gb <= 0 ? "" : "\(Int(max(1, m.gb - 1).rounded())) GB on disk. ") + "In Hermes: \(m.name)")
            }
        }
    }
}

// ---- Claude, Codex, Grok, Gemini
struct AgentsView: View {
    let hub: Hub; let s: HubState
    @StateObject private var open: Held<String?>
    @StateObject private var use: Held<String>
    init(hub: Hub, s: HubState, open: String?, use: String = "solo") { self.hub = hub; self.s = s; _open = .init(wrappedValue: Held(open)); _use = .init(wrappedValue: Held(use)) }
    var team: [String] { (cloud + (s.local ? ["local"] : [])).filter { s.settings.picks[$0]?["team"]?.use == true && (s.blocked[$0] ?? "").isEmpty } }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(cloud + (s.local ? ["local"] : []), id: \.self) { AgentCard(hub: hub, s: s, agent: $0, open: open, use: use) }
            Fold(id: "setups", title: "Quick setup", sub: s.setups.first(where: \.active).map { $0.name + " is set" } ?? "Cheap, best or second opinion, for everyone at once", open: open) {} content: {
                HStack { ForEach(s.setups) { x in Button { hub.post("/hub/setup", ["name": x.id]) } label: { Text(x.name).lineLimit(1).fixedSize().frame(maxWidth: .infinity) }.tint(x.active ? .accentColor : nil).help(x.about) } }
                Note(s.setups.first(where: \.active)?.about ?? "Sets models, effort and advisors. Who is switched on stays as it is.")
                if !s.settings.picks_before.isEmpty { Button("Back to my own choices") { hub.post("/hub/setup", ["name": "undo"]) }.controlSize(.small) }
            }
            Fold(id: "team", title: "Team", sub: !(s.blocked[s.settings.lead] ?? "").isEmpty ? "\(names[s.settings.lead] ?? "") leads, but is not available now" : "\(names[s.settings.lead] ?? "") leads. Ready: " + team.map { names[$0]! }.joined(separator: ", "), open: open) {} content: {
                Picker("Leads and plans", selection: Binding(get: { s.settings.lead }, set: { hub.set("lead", $0) })) { ForEach(cloud, id: \.self) { Text(names[$0]!).tag($0) } }
                Picker("Reviews", selection: Binding(get: { s.settings.reviewer }, set: { hub.set("reviewer", $0) })) { Text("Automatic (not the lead)").tag(""); ForEach(cloud, id: \.self) { Text(names[$0]!).tag($0) } }
                if let b = s.blocked[s.settings.lead], !b.isEmpty { Note("The lead cannot work now: \(b).", .orange) }
                Note("Pick \"team\" in Hermes. The lead plans, the others do the tasks that suit them, and somebody else reviews.")
            }
        }.task { hub.post("/hub/refresh", [:]) }
    }
}
struct AgentCard: View {
    let hub: Hub; let s: HubState; let agent: String; let open: Held<String?>; @ObservedObject var use: Held<String>
    var info: AgentInfo? { s.agents[agent] }
    var local: Bool { agent == "local" }
    var u: String { local && use.v == "solo" ? "team" : use.v }
    var p: Pick { s.settings.picks[agent]?[u] ?? Pick() }
    var on: Bool { local || s.settings.on(agent) }
    var signedOut: Bool { info?.problem.contains("signed in") == true }
    var sub: String {
        if local { return "Joins: " + ([("team", "Team"), ("compare", "Compare")].filter { s.settings.picks[agent]?[$0.0]?.use == true }.map(\.1).joined(separator: ", ").ifEmpty("nothing")) }
        if info?.installed == false { return "Not installed on this Mac" }; if signedOut { return "Not signed in" }
        let q = s.settings.picks[agent]?["solo"] ?? Pick(); return modelName(s, agent, q.model) + (q.effort.isEmpty ? "" : ", \((effortNames[q.effort] ?? q.effort).lowercased()) effort") + (q.advisor_on ? ", with advisor" : "")
    }
    func bind(_ v: String, _ k: String) -> Binding<String> { Binding(get: { v }, set: { hub.pick(agent, u, k, $0) }) }
    var body: some View {
        Fold(id: agent, title: local ? "Local model (\(names[agent]!))" : names[agent]!, sub: sub, dot: hues[agent], subColor: signedOut ? .orange : .secondary, open: open) {
            if !local, info?.installed != false { Toggle(names[agent]!, isOn: Binding(get: { s.settings.on(agent) }, set: { hub.set(agent + "_on", $0) })).toggleStyle(.switch).controlSize(.small).labelsHidden() }
        } content: {
            Note(info?.good_at ?? "")
            if info?.installed == false { Label("Install its command line program first.", systemImage: "arrow.down.circle").font(.callout) }
            else if signedOut { SignIn(hub: hub, name: names[agent]!, command: info!.login) }
            else {
                Picker("Settings for", selection: Binding(get: { u }, set: { use.v = $0 })) { if !local { Text("Single jobs").tag("solo") }; Text("Team").tag("team"); Text("Compare").tag("compare") }.pickerStyle(.segmented).labelsHidden()
                if u != "solo" { Toggle(u == "team" ? "Takes part in Team" : "Answers in Compare", isOn: Binding(get: { p.use }, set: { hub.pick(agent, u, "use", $0) })) .toggleStyle(.checkbox) }
                if u != "solo", p.use, !on { Note("\(names[agent]!) is switched off, so it sits out for now.", .orange) }
                if !local { choices }
                Note(u == "solo" ? "For jobs Hermes hands off. In your own chats you pick the model in Hermes." : u == "team" ? "Used when you pick \"team\" in Hermes." : "Pick \"compare\" in Hermes and ask one question. They answer side by side and only read. Reply \"judge\" to have the answers weighed.")
                if !local { Divider(); Line(t: "May do in new chats") { Picker("In new chats", selection: Binding(get: { s.settings.mode(agent) }, set: { hub.set(agent + "_mode", $0) })) { ForEach(modeNames, id: \.0) { Text($0.1).tag($0.0) } }.labelsHidden().fixedSize() } }
            }
        }
    }
    @ViewBuilder var choices: some View {
        Line(t: "Model") { Picker("Model", selection: bind(p.model, "model")) {
            Text("Automatic (\(modelName(s, agent, "")))").tag("")
            ForEach((info?.models ?? []).filter { !$0.older }) { Text($0.name).tag($0.id) }
            let old = (info?.models ?? []).filter(\.older)
            if !old.isEmpty { Section("Older") { ForEach(old) { Text($0.name).tag($0.id) } } }
            if !p.model.isEmpty, info?.models.contains(where: { $0.id == p.model }) != true { Text(p.model).tag(p.model) }
        }.labelsHidden().fixedSize().help(info?.models.first { $0.id == p.model }?.about ?? "") }
        EffortLine(title: "Effort", levels: effortsOf(s, agent, p.model), value: bind(p.effort, "effort"))
        if u != "compare" {
            Toggle("May ask another model for advice", isOn: Binding(get: { p.advisor_on }, set: { hub.pick(agent, u, "advisor_on", $0) })).toggleStyle(.checkbox)
            if p.advisor_on { VStack(alignment: .leading, spacing: 8) {
                Line(t: "Advisor") { Picker("Advisor", selection: bind(p.advisor, "advisor")) {
                    ForEach(cloud.filter { s.agents[$0]?.installed == true }, id: \.self) { a in Section(names[a]!) { Text("\(names[a]!): automatic").tag(a + ":"); ForEach((s.agents[a]?.models ?? []).filter { !$0.older }) { Text($0.name).tag(a + ":" + $0.id) } } }
                }.labelsHidden().fixedSize() }
                let q = p.advisor.split(separator: ":", maxSplits: 1, omittingEmptySubsequences: false).map(String.init)
                if q.count == 2 { EffortLine(title: "Its effort", levels: effortsOf(s, q[0], q[1]), value: bind(p.advisor_effort, "advisor_effort")) }
                if q == [agent, p.model] { Note("Same model as above: a second look, not a stronger one.", .orange) }
                if q.count == 2, let b = s.blocked[q[0]], !b.isEmpty { Note("Not available now: \(b).", .orange) }
            }.padding(.leading, 18) }
        }
    }
}
extension String { func ifEmpty(_ o: String) -> String { isEmpty ? o : self } }
struct EffortLine: View {
    let title: String; let levels: [String]; let value: Binding<String>
    var body: some View { if !levels.isEmpty { Line(t: title) { EffortPicker(title: title, levels: levels, value: value).labelsHidden().fixedSize() } } }
}

// ---- activity
struct ActivityView: View {
    let hub: Hub; let s: HubState
    @StateObject private var show: Held<String>
    init(hub: Hub, s: HubState, show: String) { self.hub = hub; self.s = s; _show = .init(wrappedValue: Held(show)) }
    var body: some View {
        Picker("Show", selection: $show.v) { Text("Tokens used").tag("usage"); Text("Finished jobs").tag("history") }.pickerStyle(.segmented).labelsHidden()
        if show.v == "history" { HistoryView(hub: hub) } else { UsageView(hub: hub, s: s) }
    }
}

// ---- settings
struct SettingsView: View {
    @ObservedObject var hub: Hub; let s: HubState
    @StateObject private var open: Held<String?>
    @StateObject private var login = Held<Bool>(SMAppService.mainApp.status == .enabled)
    init(hub: Hub, s: HubState, open: String?) { self.hub = hub; self.s = s; _open = .init(wrappedValue: Held(open)) }
    func bind<T>(_ k: KeyPath<HubSettings, T>, _ name: String) -> Binding<T> { Binding(get: { s.settings[keyPath: k] }, set: { hub.set(name, $0) }) }
    var chats: [Session] { Array(s.sessions.filter { !["team", "compare"].contains($0.agent) }.prefix(6)) }
    var body: some View {
        VStack(spacing: 10) {
            Fold(id: "ask", title: "Permissions", sub: "What may happen without asking you", open: open) {} content: {
                Line(t: "Handoffs") { Picker("Handoffs", selection: bind(\.handoff_mode, "handoff_mode")) { ForEach(modeNames, id: \.0) { Text($0.1).tag($0.0) } }.labelsHidden().fixedSize() }
                Toggle("When I'm away, ask in the chat too", isOn: bind(\.chat_ok, "chat_ok"))
                Note("After about 2 minutes the question appears in the Hermes chat. Reply yes or no there, also from your phone.")
                Note("Reading files in the project never asks. Deleting, pushing and publishing always ask. What each provider may do in new chats is on its card under Agents.")
            }
            if !chats.isEmpty { Fold(id: "chats", title: "Open chats", sub: "Change what a chat may do", open: open) {} content: {
                ForEach(chats) { x in HStack {
                    VStack(alignment: .leading) { Text(x.title ?? "").lineLimit(1); Text("\(names[x.agent] ?? "") in \((x.cwd as NSString).lastPathComponent)").font(.caption).foregroundStyle(.secondary).lineLimit(1) }.frame(maxWidth: .infinity, alignment: .leading)
                    Picker("", selection: Binding(get: { x.mode }, set: { hub.post("/hub/mode", ["key": x.key, "mode": $0]) })) { Text("Plan only").tag("plan"); Text("Ask me").tag("ask"); Text("Edit freely").tag("edits") }.labelsHidden().frame(width: 120)
                } }
            } }
            Fold(id: "limits", title: "Limits", sub: "Warn at \(s.settings.warn)%, stop handoffs at \(s.settings.cutoff)%", open: open) {} content: {
                Line(t: "Warn me at") { Stepper("\(s.settings.warn)%", value: bind(\.warn, "warn"), in: 10...100, step: 5) }
                Line(t: "Stop handoffs and teamwork at") { Stepper("\(s.settings.cutoff)%", value: bind(\.cutoff, "cutoff"), in: 10...100, step: 5) }
                Line(t: "Handoffs think") { Picker("Handoffs think", selection: bind(\.handoff_effort, "handoff_effort")) { Text("Quickly").tag("low"); Text("Normally").tag("medium"); Text("Hard").tag("high") }.labelsHidden().fixedSize() }
                Note("Chats you open with Claude or Codex yourself are never cut off.")
            }
            Fold(id: "notes", title: s.notes.vault.isEmpty ? "Chrome" : "Notes and Chrome", sub: s.notes.vault.isEmpty ? (s.settings.claude_chrome ? "Claude may use your Chrome" : "Not used") : ["off": "No notes shared", "projects": "They may read your project notes", "all": "They may read all notes"][s.settings.notes] ?? "", open: open) {} content: {
                if !s.notes.vault.isEmpty {
                Line(t: "Notes they may read") { Picker("Notes they may read", selection: bind(\.notes, "notes")) { Text("None").tag("off"); Text("Project notes").tag("projects"); Text("All notes").tag("all") }.labelsHidden().fixedSize() }
                if s.settings.notes != "off" { HStack { Text("Shared with"); Spacer(); ForEach(cloud, id: \.self) { a in Toggle(names[a]!, isOn: Binding(get: { s.settings.notes_for.contains(a) }, set: { on in hub.set("notes_for", on ? s.settings.notes_for + [a] : s.settings.notes_for.filter { $0 != a }) })).toggleStyle(.checkbox) } } }
                Toggle("Keep a log note per project", isOn: bind(\.project_log, "project_log"))
                Note("They write only in \(s.notes.folder)/Projects. What they read goes to that company.")
                Toggle("Write my Claude Code, Codex and Hermes chats into my notes", isOn: bind(\.journal, "journal"))
                Note("One note per chat and one per day, in \(s.notes.folder)/logs. Made on this Mac, without tokens. Keys and passwords are taken out where they are recognised.")
                }
                Toggle("Claude may use your Chrome (needs the Claude extension)", isOn: bind(\.claude_chrome, "claude_chrome"))
            }
            Fold(id: "mac", title: "This Mac", sub: hub.muted ? "Notifications are off for Agent Hub" : "Agent Hub \(s.version ?? "")", subColor: hub.muted ? .orange : .secondary, open: open) {} content: {
                if hub.muted { Line(t: "Notifications are off") { Button("Turn on...") { NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=\(Bundle.main.bundleIdentifier ?? "")")!) } } }
                if !s.models.isEmpty { Line(t: "Unload a model after") { Stepper("\(s.settings.idle_min) min", value: bind(\.idle_min, "idle_min"), in: 5...120, step: 5) } }
                Toggle("Open this menu at login", isOn: $login.v).onChange(of: login.v) { _, on in
                    do { if on { try SMAppService.mainApp.register() } else { try SMAppService.mainApp.unregister() } } catch { hub.message = "macOS did not allow it: \(error.localizedDescription)"; login.v = SMAppService.mainApp.status == .enabled } }
            }
        }.task { hub.checkMuted() }
    }
}

// ---- pictures
struct MediaView: View {
    @ObservedObject var hub: Hub; let s: HubState
    var list: [(String, String)] { makers.filter { $0.0 != "local" || s.pictures } }
    /// The one chosen last, else the first that is ready.
    var by: String { list.contains { $0.0 == hub.draft.by } ? hub.draft.by : list.first { s.agents[$0.0]?.installed == true }?.0 ?? list[0].0 }
    var jobs: [JobInfo] { s.jobs.filter { $0.kind == "image" } }
    var trouble: String { guard by != "local", let i = s.agents[by] else { return "" }; return !i.installed ? "\(i.name) is not installed on this Mac." : i.problem }
    var about: String {
        switch by {
        case "gemini": "Free with your Google sign-in, with a limit. About half a minute. Your text and picture go to Google."
        case "codex": "Part of your ChatGPT plan. One picture uses about as much as 3 to 5 messages. About half a minute. Your text and picture go to OpenAI."
        default: "Made by your own picture program: nothing leaves this Mac. A local model rests meanwhile."
        }
    }
    func choose() {
        let p = NSOpenPanel(); p.allowedContentTypes = [.image]; p.allowsMultipleSelection = false; p.message = "Choose the picture to change"; p.level = .floating
        NSApp.activate(ignoringOtherApps: true); if p.runModal() == .OK, let u = p.url { hub.draft.file = u.path }
    }
    func create() {
        var b: [String: Any] = ["prompt": hub.draft.text, "aspect": hub.draft.shape, "by": by]; if let f = hub.draft.file { b["image"] = f }
        hub.post("/hub/picture", b)
    }
    var hermesMaker: String { s.settings.picture_by == "local" && !s.pictures ? "" : s.settings.picture_by }
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Card {
                Text(hub.draft.file == nil ? "Make a picture" : "Change a picture").font(.headline)
                Picker("Made by", selection: Binding(get: { by }, set: { hub.draft.by = $0; UserDefaults.standard.set($0, forKey: "maker") })) { ForEach(list, id: \.0) { Text($0.1).tag($0.0) } }.pickerStyle(.segmented).labelsHidden()
                Note(trouble.isEmpty ? about : trouble, trouble.isEmpty ? .secondary : .orange)
                TextField(hub.draft.file == nil ? "Describe the picture" : "Describe what should change", text: $hub.draft.text, axis: .vertical).lineLimit(3...6).textFieldStyle(.roundedBorder)
                if let f = hub.draft.file {
                    HStack { Image(systemName: "photo"); Text((f as NSString).lastPathComponent).lineLimit(1).truncationMode(.middle); Spacer(); Button("Remove") { hub.draft.file = nil }.controlSize(.small) }
                } else {
                    Picker("Shape", selection: $hub.draft.shape) { Text("Square").tag("square"); Text("Landscape").tag("landscape"); Text("Portrait").tag("portrait"); Text("Wide").tag("wide"); Text("Tall").tag("tall") }.fixedSize()
                }
                HStack {
                    Button("Create") { create() }.buttonStyle(.borderedProminent).disabled(hub.draft.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !jobs.isEmpty || !trouble.isEmpty)
                    if hub.draft.file == nil { Button("Change a picture...") { choose() } }
                    Spacer()
                }
            }
            if !jobs.isEmpty { Card { ForEach(jobs) { JobRow(hub: hub, j: $0) } } }
            if let r = s.recent.first(where: { $0.kind == "image" }) {
                Card { HStack {
                    VStack(alignment: .leading, spacing: 2) { Text(r.status == "done" ? "Last picture" : r.status == "stopped" ? "Last picture: stopped" : "Last picture: not made"); Note(r.status == "failed" ? r.note ?? "" : "\(makers.first { $0.0 == r.agent }?.1 ?? "This Mac"), \(when(r.ended))") }
                    Spacer(); if r.status == "done", let f = r.note { Button("Show it") { hub.open(f) } }
                } }
            }
            Fold(id: "hermes", title: "In Hermes", sub: hermesMaker == "" ? "Nobody is chosen yet" : "Made by " + (makers.first { $0.0 == hermesMaker }?.1 ?? ""), open: fold) {} content: {
                Picker("Who makes them", selection: Binding(get: { hermesMaker }, set: { hub.set("picture_by", $0 == "" ? "local" : $0) })) { if !s.pictures { Text("Nobody").tag("") }; ForEach(list, id: \.0) { Text($0.1).tag($0.0) } }
                Note("Just ask: \"make a picture of ...\". To change a picture, give its file path. The agents use the same one. For this, choose \"Agent Hub pictures\" once in `hermes tools`.")
                if s.settings.picture_by != "local" { Note("Pictures you ask Hermes to change are then sent to \(s.settings.picture_by == "gemini" ? "Google" : "OpenAI").", .orange) }
            }
            Fold(id: "files", title: "Files", sub: "Where pictures are kept", open: fold) {} content: {
                if s.pictures { Picker("Quality of your own program", selection: Binding(get: { s.settings.image_bits }, set: { hub.set("image_bits", $0) })) { Text("Choose by free memory").tag("auto"); Text("Best (8-bit)").tag("8"); Text("Less memory (4-bit)").tag("4") } }
                Note("Nano Banana and ChatGPT pictures: " + s.picture_folder.replacingOccurrences(of: Config.home, with: "~"))
                Button("Open the folder") { try? FileManager.default.createDirectory(atPath: s.picture_folder, withIntermediateDirectories: true); hub.open(s.picture_folder) }.controlSize(.small)
            }
        }
    }
    @StateObject private var fold: Held<String?>
    init(hub: Hub, s: HubState, open: String? = nil) { self.hub = hub; self.s = s; _fold = .init(wrappedValue: Held(open)) }
}
