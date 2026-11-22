import SwiftUI
import UIKit

struct LoginView: View {
    @EnvironmentObject private var auth: AuthStore
    @State private var username = ""
    @State private var password = ""
    @State private var busy = false
    @State private var error = ""

    var body: some View {
        VStack(spacing: 18) {
            Spacer()
            Text("天枢")
                .font(.system(size: 34, weight: .bold))
            Text("登录后查看你的问卦记录")
                .font(.subheadline)
                .foregroundStyle(.secondary)
            TextField("用户名", text: $username)
                .textContentType(.username)
                .textInputAutocapitalization(.never)
                .autocorrectionDisabled()
                .textFieldStyle(.roundedBorder)
            SecureField("密码", text: $password)
                .textContentType(.password)
                .textFieldStyle(.roundedBorder)
            if !error.isEmpty {
                Text(error)
                    .font(.footnote)
                    .foregroundStyle(.red)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
            Button {
                Task { await submit() }
            } label: {
                Text(busy ? "登录中…" : "登录")
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.borderedProminent)
            .disabled(busy || username.isEmpty || password.isEmpty)
            Spacer()
        }
        .padding(28)
    }

    private func submit() async {
        busy = true
        error = ""
        defer { busy = false }
        let deviceId = UIDevice.current.identifierForVendor?.uuidString ?? UUID().uuidString
        do {
            try await auth.login(username: username, password: password, deviceId: deviceId)
            await PushManager.shared.requestAuthorization()
        } catch {
            self.error = error.localizedDescription
        }
    }
}
