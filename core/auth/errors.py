"""认证与账户操作的统一错误类型。"""


class AuthError(Exception):
    """带 HTTP 状态码的业务错误；code 为可选的机器可读错误码。"""

    def __init__(self, message: str, status: int = 400, code: str = ""):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code
