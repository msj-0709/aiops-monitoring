"""새 경보를 밖으로 알림: Slack(또는 같은 형식의 웹훅)과 이메일."""
import smtplib
from email.mime.text import MIMEText

import requests


def alert_text(event, criteria, metric_label, app_url=""):
    """경보 한 건을 알리는 문장."""
    lines = [f"[경보] {event['service']}에서 이상을 탐지했습니다.",
             f"시각: {event['start']:%Y-%m-%d %H:%M} UTC",
             f"{metric_label} {event['peak_value'] * 100:.1f}% (평소 범위 상한 {event['peak_upper'] * 100:.1f}%)",
             f"탐지 기준: {criteria}"]
    if app_url:
        lines.append(f"대시보드: {app_url}")
    return "\n".join(lines)


def send_webhook(url, text):
    """웹훅으로 메시지 전송. (성공 여부, 설명) 반환."""
    body = {"content": text} if "discord.com/api/webhooks" in url else {"text": text}
    try:
        response = requests.post(url, json=body, timeout=10)
    except requests.RequestException as error:
        return False, f"전송 실패: {type(error).__name__}"
    if response.ok:
        return True, "전송됨"
    return False, f"전송 실패: HTTP {response.status_code}"


def send_email(config, subject, text):
    """SMTP로 메일 전송. config: host, port, user, password, to (쉼표로 여러 명)."""
    message = MIMEText(text, "plain", "utf-8")
    message["Subject"] = subject
    message["From"] = config["user"]
    message["To"] = config["to"]
    try:
        port = int(config.get("port") or 465)
        if port == 465:
            server = smtplib.SMTP_SSL(config["host"], port, timeout=15)
        else:
            server = smtplib.SMTP(config["host"], port, timeout=15)
            server.starttls()
        with server:
            server.login(config["user"], config["password"])
            server.sendmail(config["user"], [a.strip() for a in config["to"].split(",") if a.strip()], message.as_string())
    except Exception as error:
        return False, f"전송 실패: {type(error).__name__}"
    return True, "전송됨"


def send_alert(text, webhook_url=None, email_config=None, subject="[경보] 서비스 이상 탐지"):
    """설정된 채널 모두로 전송. [{'채널', '성공', '결과'}] 반환."""
    results = []
    if webhook_url:
        ok, detail = send_webhook(webhook_url, text)
        results.append({"채널": "웹훅", "성공": ok, "결과": detail})
    if email_config:
        ok, detail = send_email(email_config, subject, text)
        results.append({"채널": "이메일", "성공": ok, "결과": detail})
    return results
