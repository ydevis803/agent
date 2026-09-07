"""Acceso a la API de Gmail: autenticación OAuth, lectura y acciones."""

from __future__ import annotations

import base64
import os
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import parsedate_to_datetime
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

from .detector import parse_sender
from .models import Message

SCOPES_READ = ["https://www.googleapis.com/auth/gmail.readonly"]
SCOPES_WRITE = [
    "https://www.googleapis.com/auth/gmail.modify",
    "https://www.googleapis.com/auth/gmail.settings.basic",
    "https://www.googleapis.com/auth/gmail.send",
]
_HEADERS = [
    "From", "Subject", "Date", "List-Id", "List-Unsubscribe",
    "List-Unsubscribe-Post", "Precedence",
]
_BATCH_SIZE = 50  # límite recomendado por Google para batch de messages.get


def _load_credentials(scopes: list[str], credentials_file: str, token_file: str) -> Credentials:
    creds: Credentials | None = None
    if Path(token_file).exists():
        creds = Credentials.from_authorized_user_file(token_file, scopes)
    if creds and creds.valid:
        return creds
    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())
    else:
        if not Path(credentials_file).exists():
            raise FileNotFoundError(
                f"No encuentro {credentials_file}. Descarga el OAuth client (tipo Desktop) "
                "desde Google Cloud Console y guárdalo con ese nombre, o define "
                "GMAIL_CREDENTIALS_FILE.")
        flow = InstalledAppFlow.from_client_secrets_file(credentials_file, scopes)
        creds = flow.run_local_server(port=0)
    Path(token_file).write_text(creds.to_json())
    return creds


def _parse_date(value: str | None, internal_ms: str | None) -> datetime:
    if value:
        try:
            dt = parsedate_to_datetime(value)
            return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            pass
    return datetime.fromtimestamp(int(internal_ms or 0) / 1000, tz=timezone.utc)


def message_from_api(payload: dict) -> Message:
    """Convierte la respuesta de messages.get(format=metadata) en un Message."""
    headers = {h["name"].lower(): h["value"] for h in payload.get("payload", {}).get("headers", [])}
    email, name = parse_sender(headers.get("from", ""))
    return Message(
        id=payload["id"],
        thread_id=payload.get("threadId", payload["id"]),
        sender_email=email,
        sender_name=name,
        subject=headers.get("subject", ""),
        date=_parse_date(headers.get("date"), payload.get("internalDate")),
        labels=set(payload.get("labelIds", [])),
        list_id=headers.get("list-id"),
        list_unsubscribe=headers.get("list-unsubscribe"),
        list_unsubscribe_post=headers.get("list-unsubscribe-post"),
        precedence=headers.get("precedence"),
        snippet=payload.get("snippet", ""),
    )


class GmailClient:
    """Envoltorio mínimo sobre la API de Gmail."""

    def __init__(self, write: bool = False, credentials_file: str | None = None,
                 token_dir: str = "."):
        credentials_file = credentials_file or os.environ.get(
            "GMAIL_CREDENTIALS_FILE", "credentials.json")
        scopes = SCOPES_WRITE if write else SCOPES_READ
        token_file = str(Path(token_dir) / ("token_write.json" if write else "token_read.json"))
        self.creds = _load_credentials(scopes, credentials_file, token_file)
        self.service = build("gmail", "v1", credentials=self.creds, cache_discovery=False)
        self.users = self.service.users()

    # ------------------------------------------------------------------ lectura
    def list_message_ids(self, query: str, max_results: int | None = None) -> list[str]:
        ids: list[str] = []
        token = None
        while True:
            resp = self.users.messages().list(
                userId="me", q=query, includeSpamTrash=True, maxResults=500,
                pageToken=token).execute()
            ids.extend(m["id"] for m in resp.get("messages", []))
            token = resp.get("nextPageToken")
            if not token or (max_results and len(ids) >= max_results):
                break
        return ids[:max_results] if max_results else ids

    def fetch_messages(self, ids: list[str], progress=None) -> list[Message]:
        """Descarga metadatos (cabeceras + etiquetas) en lotes."""
        out: list[Message] = []

        def _cb(_rid, resp, err):
            if err is None and resp:
                out.append(message_from_api(resp))

        for i in range(0, len(ids), _BATCH_SIZE):
            batch = self.service.new_batch_http_request(callback=_cb)
            for mid in ids[i:i + _BATCH_SIZE]:
                batch.add(self.users.messages().get(
                    userId="me", id=mid, format="metadata", metadataHeaders=_HEADERS))
            batch.execute()
            if progress:
                progress(min(i + _BATCH_SIZE, len(ids)), len(ids))
        return out

    def scan(self, days: int = 90, max_results: int | None = None, progress=None) -> list[Message]:
        """Lista y descarga todo lo que parezca suscripción en los últimos `days` días."""
        query = (f"newer_than:{days}d "
                 "(unsubscribe OR \"darse de baja\" OR \"cancelar suscripción\" OR "
                 "\"dejar de recibir\" OR list:* OR category:promotions OR category:updates)")
        ids = self.list_message_ids(query, max_results)
        return self.fetch_messages(ids, progress)

    def profile_email(self) -> str:
        return self.users.getProfile(userId="me").execute()["emailAddress"]

    # ------------------------------------------------------------------ acciones
    def get_or_create_label(self, name: str) -> str:
        labels = self.users.labels().list(userId="me").execute().get("labels", [])
        for lab in labels:
            if lab["name"].lower() == name.lower():
                return lab["id"]
        created = self.users.labels().create(userId="me", body={
            "name": name, "labelListVisibility": "labelShow",
            "messageListVisibility": "show"}).execute()
        return created["id"]

    def create_filter(self, from_email: str, add_labels: list[str] | None = None,
                      remove_labels: list[str] | None = None) -> str:
        body = {"criteria": {"from": from_email}, "action": {}}
        if add_labels:
            body["action"]["addLabelIds"] = add_labels
        if remove_labels:
            body["action"]["removeLabelIds"] = remove_labels
        created = self.users.settings().filters().create(userId="me", body=body).execute()
        return created["id"]

    def batch_modify(self, message_ids: list[str], add: list[str] | None = None,
                     remove: list[str] | None = None) -> None:
        for i in range(0, len(message_ids), 1000):
            body = {"ids": message_ids[i:i + 1000]}
            if add:
                body["addLabelIds"] = add
            if remove:
                body["removeLabelIds"] = remove
            self.users.messages().batchModify(userId="me", body=body).execute()

    def trash_messages(self, message_ids: list[str]) -> None:
        self.batch_modify(message_ids, add=["TRASH"], remove=["INBOX"])

    def spam_messages(self, message_ids: list[str]) -> None:
        self.batch_modify(message_ids, add=["SPAM"], remove=["INBOX"])

    def send_plain(self, to: str, subject: str, body: str) -> str:
        msg = EmailMessage()
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body or subject)
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
        sent = self.users.messages().send(userId="me", body={"raw": raw}).execute()
        return sent["id"]
