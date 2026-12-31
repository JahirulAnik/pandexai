"""Tells somebody something outside of the app's window: as a message of the system, by mail, or in a
chat such as Slack or Teams."""
import json
import os
import re
import smtplib
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from email.message import EmailMessage
from html import escape
from urllib.parse import urlsplit

PATIENCE = 20
# Windows shows messages only for programs it knows. PowerShell is one of them.
TOAST = """
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null
$notifier = [Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe')
if ("$($notifier.Setting)" -like 'Disabled*') { exit 3 }
if (-not $env:PANDEXAI_MESSAGE) { exit 0 }
[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom, ContentType = WindowsRuntime] > $null
$xml = New-Object Windows.Data.Xml.Dom.XmlDocument
$xml.LoadXml($env:PANDEXAI_MESSAGE)
$notifier.Show((New-Object Windows.UI.Notifications.ToastNotification $xml))
"""
TURNED_OFF = 3
OFFICE = "application/vnd.openxmlformats-officedocument."
KINDS_OF_FILES = {".pdf": "application/pdf", ".pptx": f"{OFFICE}presentationml.presentation", ".docx": f"{OFFICE}wordprocessingml.document", ".xlsx": f"{OFFICE}spreadsheetml.sheet"}


def on_this_computer(title, text, address=None):
    """A message in the corner of the screen. The words travel in a variable of the system and never as a
    part of a command, so nothing in them can be carried out."""
    if os.name == "nt":
        opens = f' activationType="protocol" launch="{escape(address)}"' if address else ""
        message = f'<toast{opens}><visual><binding template="ToastGeneric"><text>{escape(_plain(title))}</text><text>{escape(_plain(text))}</text></binding></visual></toast>'
        line, extra = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", TOAST], {"PANDEXAI_MESSAGE": message}
    elif sys.platform == "darwin":
        line, extra = ["osascript", "-e", 'display notification (system attribute "PANDEXAI_TEXT") with title (system attribute "PANDEXAI_TITLE")'], {"PANDEXAI_TEXT": _plain(text), "PANDEXAI_TITLE": _plain(title)}
    else:
        line, extra = ["notify-send", "--app-name=PandexAI", "--", _plain(title), _plain(text)], {}
    _run(line, extra)


def look_at_this_computer():
    """Whether it shows messages at all, without showing one. Many people have turned them off in Windows."""
    if os.name == "nt":
        _run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", TOAST], {"PANDEXAI_MESSAGE": ""})


def _run(line, extra):
    settings = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    try:
        done = subprocess.run(line, env={**os.environ, **extra}, stdin=subprocess.DEVNULL, capture_output=True, timeout=PATIENCE, **settings)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ValueError("This computer can't show messages.") from e
    if done.returncode == TURNED_OFF and os.name == "nt":
        raise ValueError("Messages are turned off in Windows. Turn them on under Settings, System, Notifications, there also for “Windows PowerShell”.")
    if done.returncode:
        raise ValueError("This computer can't show messages. Look at its settings for notifications.")


def _plain(text):
    return re.sub(r"[\x00-\x08\x0b-\x1f]", " ", str(text))[:400]


def by_mail(settings, secret, title, text, files=()):
    """settings: {"host", "port", "user", "from", "to": [...]}. files are (name, content). The connection is
    always encrypted, except to this computer itself."""
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = _one_line(title), settings["from"], ", ".join(settings["to"])
    message.set_content(text)
    for name, content in files:
        kind = KINDS_OF_FILES.get(os.path.splitext(name)[1].lower(), "application/octet-stream")
        message.add_attachment(content, maintype=kind.split("/")[0], subtype=kind.split("/")[1], filename=name)
    host, port = settings["host"], int(settings.get("port") or 587)
    is_here = host in ("localhost", "127.0.0.1")
    try:
        server = smtplib.SMTP_SSL(host, port, timeout=PATIENCE, context=ssl.create_default_context()) if port == 465 else smtplib.SMTP(host, port, timeout=PATIENCE)
        with server:
            if port != 465 and not is_here:
                server.starttls(context=ssl.create_default_context())
            if settings.get("user"):
                server.login(settings["user"], secret or "")
            server.send_message(message)
    except smtplib.SMTPAuthenticationError as e:
        raise ValueError(f"{host} doesn't accept this user and password. Many providers want a password that is made only for programs, often called app password.") from e
    except smtplib.SMTPNotSupportedError as e:
        raise ValueError(f"{host} doesn't offer an encrypted connection on port {port}. Try 465 or 587.") from e
    except smtplib.SMTPRecipientsRefused as e:
        raise ValueError(f"{host} doesn't know the address {', '.join(e.recipients)}.") from e
    except smtplib.SMTPResponseException as e:
        too_big = e.smtp_code == 552
        raise ValueError(f"{host} doesn't take mails of this size." if too_big else f"The mail couldn't be sent. {host} said: {' '.join(str(e.smtp_error).split())[:200]}") from e
    except (smtplib.SMTPException, OSError) as e:
        raise ValueError(f"The mail couldn't be sent. {host} said: {' '.join(str(e).split())[:200] or 'nothing'}") from e


def _one_line(text):
    return re.sub(r"\s+", " ", str(text)).strip()[:200]


def to_a_chat(address, title, text):
    """Slack, Teams, Discord, Google Chat and many others give out an address that takes messages."""
    parts = urlsplit(address)
    if parts.scheme != "https" and parts.hostname not in ("localhost", "127.0.0.1"):
        raise ValueError("The address has to begin with https://")
    host = parts.hostname or ""
    if host.endswith(("logic.azure.com", "powerplatform.com", "powerautomate.com")):
        lines = [{"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "wrap": True}, {"type": "TextBlock", "text": text, "wrap": True}]
        card = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4", "body": lines}
        body = {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}
    elif host.endswith(("discord.com", "discordapp.com")):
        body = {"content": f"**{title}**\n{text}"[:1900]}
    else:
        body = {"text": f"{title}\n{text}"}
    request = urllib.request.Request(address, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0 (compatible; notifier)"})
    try:
        with urllib.request.urlopen(request, timeout=PATIENCE) as answer:
            answer.read(1000)
    except urllib.error.HTTPError as e:
        raise ValueError(f"{host} refused the message ({e.code}). Make a new address there and paste it again.") from e
    except (OSError, ValueError) as e:
        raise ValueError(f"{host} can't be reached at the moment.") from e
