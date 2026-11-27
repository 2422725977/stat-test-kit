"""Passwordless email OTP sender with SMTP support, console dev mode, and safety fuses."""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import smtplib
import time
from email.message import EmailMessage

from server.config import Settings
from server.db import Database, today_cn

logger = logging.getLogger("stat_test_kit.mailer")


class MailRateLimitError(RuntimeError):
    """Raised when per-email cooldown, hourly limits, or global daily fuse triggers."""


def hash_otp(code: str, salt: str, secret_key: str) -> str:
    digest = hmac.new(
        secret_key.encode("utf-8"),
        f"{salt}:{code}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{salt}${digest}"


def verify_otp_hash(code: str, stored: str, secret_key: str) -> bool:
    if "$" not in stored:
        return False
    salt, _ = stored.split("$", 1)
    expected = hash_otp(code, salt, secret_key)
    return hmac.compare_digest(expected, stored)


class Mailer:
    def __init__(self, settings: Settings, db: Database) -> None:
        self.settings = settings
        self.db = db
        self._console_codes: dict[str, str] = {}

    def last_console_code(self, email: str) -> str | None:
        if self.settings.mail_mode != "console":
            return None
        return self._console_codes.get(email.strip().lower())

    def send_otp(self, email: str, client_ip: str) -> str:
        norm = email.strip().lower()
        day = today_cn()
        now = int(time.time())
        counts = self.db.mail_rate_counts(norm, client_ip, day)

        if counts["daily_total"] >= self.settings.max_daily_emails:
            raise MailRateLimitError("今日全站验证码发信总量已达安全上限 (daily limit)，请明日再试")
        if counts["email_hour"] >= self.settings.otp_max_per_email_hour:
            raise MailRateLimitError("该邮箱本小时获取验证码次数过多，请稍后再试")
        if counts["ip_hour"] >= self.settings.otp_max_per_ip_hour:
            raise MailRateLimitError("当前网络本小时获取验证码次数已达上限，请稍后再试")
        elapsed = now - counts["last_sent_at"]
        if counts["last_sent_at"] > 0 and elapsed < self.settings.otp_email_cooldown_seconds:
            wait = self.settings.otp_email_cooldown_seconds - elapsed
            raise MailRateLimitError(f"发送过于频繁，请在 {wait} 秒后重试")

        code = f"{secrets.randbelow(1_000_000):06d}"
        salt = secrets.token_hex(8)
        code_hash = hash_otp(code, salt, self.settings.secret_key)

        if self.settings.mail_mode == "smtp":
            self._deliver_smtp(norm, code)
        else:
            self._console_codes[norm] = code
            logger.warning("[stat-test-kit CONSOLE MAIL] OTP for %s: %s (10 min TTL)", norm, code)

        self.db.create_otp(norm, code_hash, ttl_seconds=600)
        self.db.record_mail_sent(norm, client_ip, day)
        return code if self.settings.mail_mode == "console" else ""

    def _deliver_smtp(self, to_email: str, code: str) -> None:
        msg = EmailMessage()
        msg["Subject"] = f"[stat-test-kit] 您的登录验证码：{code}"
        msg["From"] = self.settings.smtp_from
        msg["To"] = to_email
        msg.set_content(
            f"您好，\n\n您正在登录 stat-test-kit 统计检验实验室。\n"
            f"本次 6 位验证码为：{code}\n"
            f"有效期 10 分钟，请勿转发他人。\n\n"
            f"注：本站仅在内存计算您的统计数据，不存储原始数据。"
        )
        if self.settings.smtp_use_ssl:
            with smtplib.SMTP_SSL(self.settings.smtp_host, self.settings.smtp_port, timeout=10) as smtp:
                smtp.login(self.settings.smtp_username, self.settings.smtp_password)
                smtp.send_message(msg)
        else:
            with smtplib.SMTP(self.settings.smtp_host, self.settings.smtp_port, timeout=10) as smtp:
                smtp.starttls()
                smtp.login(self.settings.smtp_username, self.settings.smtp_password)
                smtp.send_message(msg)
