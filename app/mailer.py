"""Lightweight background SMTP mailer for AvitCseExamHub (zero external dependencies)."""

from __future__ import annotations

import html
import os
import smtplib
import logging, ssl
from concurrent.futures import ThreadPoolExecutor

_executor = ThreadPoolExecutor(max_workers=4)
from email.message import EmailMessage


def _send_async(to_email: str, subject: str, html_body: str, text_body: str) -> None:
    host = os.environ.get("SMTP_HOST", "").strip()
    user = os.environ.get("SMTP_USER", "").strip()
    pw = os.environ.get("SMTP_PASS", "").strip()
    port = int(os.environ.get("SMTP_PORT", "587") or 587)
    sender = (
        os.environ.get("SMTP_FROM", "").strip()
        or user
        or "noreply@avitcseexamhub.local"
    )

    if not host or not user or not pw:
        logging.info("SMTP disabled")
        return

    def _worker():
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = f"AvitCseExamHub <{sender}>"
            msg["To"] = to_email
            msg.set_content(text_body)
            msg.add_alternative(html_body, subtype="html")
            with smtplib.SMTP(host, port, timeout=12) as srv:
                srv.ehlo()
                srv.starttls(context=ssl.create_default_context())
                srv.ehlo()
                srv.login(user, pw)
                srv.send_message(msg)
        except Exception as exc:
            logging.error("Mail delivery failed (%s)", type(exc).__name__)

    _executor.submit(_worker)


def send_welcome_email(to_email: str, name: str, role: str, unique_id: str) -> None:
    safe_name = html.escape(str(name or ""), quote=True)
    safe_id = html.escape(str(unique_id or ""), quote=True)
    role_label = "Faculty / Staff" if role == "FACULTY" else "Student"
    approver = "Master Administrator" if role == "FACULTY" else "Faculty"
    subject = f"Welcome to AvitCseExamHub — Registration Received ({unique_id})"
    text_body = (
        f"Hello {name},\n\n"
        f"Welcome to AvitCseExamHub!\n"
        f"Your {role_label} account has been created with ID: {unique_id}.\n"
        f"Status: Pending approval by {approver}. You will receive another email once approved.\n\n"
        f"Regards,\nAvitCseExamHub Team"
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;padding:24px;border:1px solid #e2e8f0;border-radius:12px;">
      <h2 style="color:#1d4ed8;margin-top:0;">Welcome to <span style="color:#2563eb;">AvitCse</span><span style="color:#991b1b;">ExamHub</span></h2>
      <p>Hello <strong>{safe_name}</strong>,</p>
      <p>Your <strong>{role_label}</strong> registration has been received.</p>
      <p style="background:#f8fafc;padding:12px;border-radius:8px;font-family:monospace;"><strong>Unique ID:</strong> {safe_id}</p>
      <p>Your account is currently <strong>pending approval</strong> by the {approver}. We will send you an email as soon as your account is activated.</p>
      <p style="color:#64748b;font-size:12px;">— AvitCseExamHub · AVIT CSE Coding &amp; Assessment Platform</p>
    </div>
    """
    _send_async(to_email, subject, html_body, text_body)


def send_approval_email(to_email: str, name: str, role: str, unique_id: str) -> None:
    safe_name = html.escape(str(name or ""), quote=True)
    safe_id = html.escape(str(unique_id or ""), quote=True)
    role_label = "Faculty / Staff" if role == "FACULTY" else "Student"
    subject = f"AvitCseExamHub Account Approved — You Can Sign In Now ({unique_id})"
    text_body = (
        f"Hello {name},\n\n"
        f"Great news! Your {role_label} account ({unique_id}) on AvitCseExamHub has been APPROVED.\n"
        f"You can now sign in using your registered email and password.\n\n"
        f"Regards,\nAvitCseExamHub Team"
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;padding:24px;border:1px solid #e2e8f0;border-radius:12px;">
      <h2 style="color:#059669;margin-top:0;">Account Approved!</h2>
      <p>Hello <strong>{safe_name}</strong>,</p>
      <p>Your <strong>{role_label}</strong> account (<code>{safe_id}</code>) on <strong>AvitCseExamHub</strong> has been approved.</p>
      <p>You can now sign in with your registered email and password.</p>
      <p style="color:#64748b;font-size:12px;">— AvitCseExamHub · AVIT CSE Coding &amp; Assessment Platform</p>
    </div>
    """
    _send_async(to_email, subject, html_body, text_body)


def send_password_reset_otp(to_email: str, name: str, otp_code: str) -> None:
    safe_name = html.escape(str(name or ""), quote=True)
    safe_otp = html.escape(str(otp_code or ""), quote=True)
    subject = "AvitCseExamHub — Password Reset OTP"
    text_body = (
        f"Hello {name},\n\n"
        f"Your password reset OTP is: {otp_code}\n"
        f"This code expires in 15 minutes. If you did not request a reset, please ignore this email.\n\n"
        f"Regards,\nAvitCseExamHub Team"
    )
    html_body = f"""
    <div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;padding:24px;border:1px solid #e2e8f0;border-radius:12px;">
      <h2 style="color:#1d4ed8;margin-top:0;">Password Reset Request</h2>
      <p>Hello <strong>{safe_name}</strong>,</p>
      <p>Use the 6-digit OTP below to reset your <strong>AvitCseExamHub</strong> password (valid for 15 minutes):</p>
      <div style="font-size:28px;font-weight:800;letter-spacing:6px;background:#eff6ff;color:#1d4ed8;padding:14px;text-align:center;border-radius:8px;margin:14px 0;">{safe_otp}</div>
      <p style="color:#64748b;font-size:12px;">If you did not request this, you can safely ignore this email.</p>
    </div>
    """
    _send_async(to_email, subject, html_body, text_body)
