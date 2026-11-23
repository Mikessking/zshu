"""核心通用错误类型。"""


class PayloadTooLarge(ValueError):
    """请求体超过服务端允许大小；HTTP 层返回 413。"""


class ApiError(Exception):
    """带 HTTP 状态码的业务错误，供 HTTP 层直接返回 JSON。

    code 是可选的机器可读错误码；未填写时由 HTTP 层按状态码补齐默认值。
    """

    def __init__(self, message: str, status: int = 400, code: str = ""):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
