"""公网与网关的 Provider 实现集合。

每个 Provider 只包装一种外部能力，统一向 gateway 模块暴露
status/validate/apply/reload/rollback。禁止在这里复制第二套 TLS/证书逻辑。
"""
