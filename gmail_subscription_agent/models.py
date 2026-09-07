"""Estructuras de datos compartidas por todo el agente."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class Action(str, Enum):
    """Acción recomendada para un remitente."""

    KEEP = "keep"                    # La lees: no tocar
    ARCHIVE = "archive"              # La lees a veces: filtro que salta la bandeja y etiqueta
    UNSUBSCRIBE = "unsubscribe"      # Casi nunca la abres: darse de baja
    UNSUBSCRIBE_AND_BLOCK = "unsubscribe_and_block"  # La borras/marcas spam: baja + filtro a papelera
    REVIEW = "review"                # Pocos datos: decidir a mano


@dataclass
class Message:
    """Un mensaje de Gmail reducido a lo que el análisis necesita."""

    id: str
    thread_id: str
    sender_email: str
    sender_name: str
    subject: str
    date: datetime
    labels: set[str] = field(default_factory=set)
    list_id: str | None = None
    list_unsubscribe: str | None = None
    list_unsubscribe_post: str | None = None
    precedence: str | None = None
    snippet: str = ""

    # --- Estado derivado de las etiquetas de Gmail -------------------------
    @property
    def is_unread(self) -> bool:
        return "UNREAD" in self.labels

    @property
    def is_opened(self) -> bool:
        return not self.is_unread

    @property
    def in_trash(self) -> bool:
        return "TRASH" in self.labels

    @property
    def in_spam(self) -> bool:
        return "SPAM" in self.labels

    @property
    def in_inbox(self) -> bool:
        return "INBOX" in self.labels

    @property
    def is_archived(self) -> bool:
        return not (self.in_inbox or self.in_trash or self.in_spam)


@dataclass
class SenderStats:
    """Estadísticas agregadas de un remitente de newsletter."""

    key: str
    sender_email: str
    sender_name: str
    domain: str
    total: int = 0
    opened: int = 0
    unread: int = 0
    trashed: int = 0
    trashed_unread: int = 0
    spam: int = 0
    archived_unread: int = 0
    inbox_unread: int = 0
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    subjects: list[str] = field(default_factory=list)
    list_unsubscribe: str | None = None
    list_unsubscribe_post: str | None = None
    message_ids: list[str] = field(default_factory=list)
    thread_ids: list[str] = field(default_factory=list)

    @property
    def open_rate(self) -> float:
        return self.opened / self.total if self.total else 0.0

    @property
    def delete_unread_rate(self) -> float:
        return self.trashed_unread / self.total if self.total else 0.0

    @property
    def ignore_rate(self) -> float:
        """Fracción de mensajes que nunca abriste (borrados, archivados o aún sin leer)."""
        return self.unread / self.total if self.total else 0.0

    @property
    def per_week(self) -> float:
        if not (self.first_seen and self.last_seen) or self.total < 2:
            return float(self.total)
        days = max((self.last_seen - self.first_seen).days, 1)
        return round(self.total / days * 7, 2)

    @property
    def has_unsubscribe(self) -> bool:
        return bool(self.list_unsubscribe)


@dataclass
class Recommendation:
    """Recomendación del agente para un remitente."""

    stats: SenderStats
    action: Action
    reason: str
    confidence: float = 0.0
    category: str = "newsletter"
    ai_note: str | None = None


@dataclass
class PlannedAction:
    """Acción concreta pendiente de ejecución."""

    sender_email: str
    sender_name: str
    action: Action
    reason: str
    steps: list[str]
    list_unsubscribe: str | None
    list_unsubscribe_post: str | None
    message_ids: list[str]
    thread_ids: list[str]
    approved: bool = False
