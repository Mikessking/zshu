import SwiftUI

struct ProfileView: View {
    @EnvironmentObject private var auth: AuthStore
    @EnvironmentObject private var push: PushManager

    var body: some View {
        NavigationStack {
            List {
                Section("账号") {
                    LabeledContent("用户名", value: auth.user?.username ?? "—")
                    LabeledContent("推送", value: push.authorized ? "已开启" : "未开启")
                }
                Section {
                    Button("开启推送") {
                        Task { await push.requestAuthorization() }
                    }
                    Button("退出登录", role: .destructive) {
                        Task { await auth.logout() }
                    }
                }
                Section("关于") {
                    Text("数据保存在部署服务器；断网时读取本机离线缓存。")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }
            .navigationTitle("我的")
            .alert("操作失败", isPresented: Binding(
                get: { auth.errorMessage != nil },
                set: { if !$0 { auth.errorMessage = nil } }
            )) {
                Button("好", role: .cancel) {}
            } message: {
                Text(auth.errorMessage ?? "")
            }
        }
    }
}
