import SwiftUI

struct CastView: View {
    @State private var first = ""
    @State private var second = ""
    @State private var question = ""
    @State private var result: CastInfo?
    @State private var error = ""
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                Section("数字起卦") {
                    TextField("第一个数（1-1000000000）", text: $first)
                        .keyboardType(.numberPad)
                    TextField("第二个数（1-1000000000）", text: $second)
                        .keyboardType(.numberPad)
                    TextField("想问的事（可选）", text: $question)
                }
                Section {
                    Button(busy ? "起卦中…" : "起卦") {
                        Task { await cast() }
                    }
                    .disabled(busy || Int(first) == nil || Int(second) == nil)
                }
                if let result {
                    Section("卦象") {
                        Text(result.ben.name ?? "未知卦象")
                            .font(.title3.bold())
                        if let detail = result.detail {
                            Text(detail)
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                        if let tiyong = result.tiyong {
                            Text(tiyong)
                        }
                    }
                }
                if !error.isEmpty {
                    Section {
                        Text(error).foregroundStyle(.red)
                    }
                }
            }
            .navigationTitle("问卦")
        }
    }

    private func cast() async {
        guard let a = Int(first), let b = Int(second) else { return }
        busy = true
        error = ""
        defer { busy = false }
        do {
            let response = try await APIClient.shared.cast(
                numbers: [a, b],
                question: question
            )
            result = response.cast
        } catch {
            self.error = error.localizedDescription
        }
    }
}
