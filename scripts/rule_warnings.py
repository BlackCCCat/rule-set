"""Annotate the Action and optionally mail one digest for this run."""
from email.message import EmailMessage
import os
from pathlib import Path
import smtplib
import ssl
import sys


def warn(message):
    message = " ".join(str(message).splitlines())
    print("::warning::" + message.replace("%", "%25"), file=sys.stderr)
    if log := os.getenv("RULE_WARNINGS"):
        with open(log, "a", encoding="utf-8") as output:
            print(message, file=output)


def notify():
    env = os.environ
    log = Path(env["RULE_WARNINGS"])
    if not log.is_file():
        print("No rule warnings.")
        return
    warnings = list(dict.fromkeys(log.read_text().splitlines()))
    if not warnings:
        return
    if not all(env.get(key) for key in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL")):
        print("Warning email disabled: SMTP settings incomplete.")
        return
    message = EmailMessage()
    message["From"] = env["SMTP_USER"]
    message["To"] = env["ALERT_EMAIL"]
    message["Subject"] = f"[{env['GITHUB_REPOSITORY']}] 规则构建警告 ({len(warnings)})"
    url = f"{env['GITHUB_SERVER_URL']}/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
    message.set_content(url + "\n\n" + "\n".join(warnings))
    context = ssl.create_default_context()
    port = int(env.get("SMTP_PORT") or "465")
    if port == 465:
        client = smtplib.SMTP_SSL(env["SMTP_HOST"], port, timeout=20, context=context)
    else:
        client = smtplib.SMTP(env["SMTP_HOST"], port, timeout=20)
    with client:
        if port != 465:
            client.starttls(context=context)
        client.login(env["SMTP_USER"], env["SMTP_PASSWORD"])
        client.send_message(message)
    print("Sent warning digest.")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        warn(sys.argv[1])
    else:
        try:
            notify()
        except (OSError, smtplib.SMTPException, ValueError) as error:
            # Server responses may expose addresses or authentication details.
            print(f"::warning::Warning email failed ({type(error).__name__}). Check SMTP settings.")
