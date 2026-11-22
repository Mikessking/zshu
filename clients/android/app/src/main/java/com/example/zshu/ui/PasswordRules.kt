package com.example.zshu.ui

/** 与服务端 users.validate_password 保持一致的客户端预校验。 */
object PasswordRules {
    fun problem(password: String): String? = when {
        password.length < 8 || password.length > 32 -> "密码需为 8–32 个字符"
        password.any { it.code < 33 || it.code > 126 } ->
            "只能包含英文字母、数字和符号，不能有空格"
        !password.any(Char::isUpperCase) -> "需包含至少一个大写字母"
        !password.any(Char::isLowerCase) -> "需包含至少一个小写字母"
        !password.any(Char::isDigit) -> "需包含至少一个数字"
        else -> null
    }
}
