package com.example.zshu.ui

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.example.zshu.ui.theme.ZshuTheme
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class LoginScreenTest {
    @get:Rule
    val rule = createComposeRule()

    @Test
    fun loginScreenShowsRecoveryEntry() {
        rule.setContent {
            ZshuTheme {
                LoginScreen(busy = false, error = null, onLogin = { _, _ -> })
            }
        }

        rule.onNodeWithText("天枢").assertIsDisplayed()
        rule.onNodeWithText("忘记密码？").performClick()
        rule.onNodeWithText("账号找回").assertIsDisplayed()
    }
}
