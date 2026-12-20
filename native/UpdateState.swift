import Foundation

struct UpdateState: Codable {
    var current: String
    var phase = "idle"
    var target: String?
    var checked: TimeInterval = 0

    static func read(_ directory: URL, version: String) -> UpdateState {
        if let data = try? Data(contentsOf: directory.appendingPathComponent("update-state.json")),
           let record = try? JSONDecoder().decode(Self.self, from: data), record.current == version {
            return record
        }
        return UpdateState(current: version)
    }

    func due(at time: TimeInterval) -> Bool {
        let interval: TimeInterval = ["failed", "checking", "applying"].contains(phase) ? 3600 : 86400
        return checked <= 0 || time < checked || time - checked >= interval
    }

    func label(english: Bool, enabled: Bool) -> String {
        guard enabled || ["available","checking","current","failed"].contains(phase) else { return "" }
        switch phase {
        case "checking": return english ? "Checking…" : "正在检查…"
        case "current": return english ? "Up to date" : "已是最新版"
        case "available": return english ? "Update available" : "发现新版"
        case "pending": return english ? "Ready when Codex is in the background" : "切出 Codex 后更新"
        case "applying": return english ? "Updating…" : "正在更新…"
        case "failed": return english ? "Update failed" : "更新失败"
        case "updated": return english ? "Updated" : "已更新"
        default: return ""
        }
    }
}
