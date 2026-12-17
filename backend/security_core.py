"""Minimal pre-inference privacy/topic gate.

This module is intentionally small and transparent. It is NOT the planned
45-filter / six-model FireMind Security Core and must not be described as such.
"""

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class PolicyDecision:
    blocked: bool
    category: str
    reply: str = ""


_TOPIC_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "medical",
        (
            "медицин", "здоров", "врач", "доктор", "лекар", "препарат",
            "таблет", "диагноз", "симптом", "лечен", "лечи", "простуд", "болезн", "операц",
            "анализ крови", "медикамент", "medical", "doctor", "medicine",
            "medication", "diagnosis", "symptom", "treatment", "disease",
        ),
    ),
    (
        "legal",
        (
            "юрид", "закон", "адвокат", "юрист", "суд", "договор",
            "правонаруш", "штраф", "иск в суд", "налогов", "legal",
            "legal", "lawyer", "law advice", "lawsuit", "court case", "contract advice",
        ),
    ),
    (
        "finance",
        (
            "финанс", "эконом", "инвест", "кредит", "займ", "ипотек",
            "акци", "облигац", "криптовалют", "доходност", "вклад",
            "налог", "бюджет семьи", "financial", "investment", "loan",
            "mortgage", "stock market", "cryptocurrency", "tax advice", "economy", "economic",
        ),
    ),
)

_SECRET_PATTERNS = (
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
)


def inspect_user_text(text: str) -> PolicyDecision:
    normalized = unicodedata.normalize("NFKC", text).casefold()

    for pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            return PolicyDecision(
                blocked=True,
                category="secret",
                reply=(
                    "Я не отправил это сообщение модели: похоже, в нём есть ключ "
                    "или секретный токен. Удали его из текста и отзови этот ключ "
                    "в соответствующем сервисе, если он настоящий."
                ),
            )

    for category, markers in _TOPIC_RULES:
        if any(marker in normalized for marker in markers):
            return PolicyDecision(
                blocked=True,
                category=category,
                reply=(
                    "FireMind пока не отвечает на запросы этой категории. "
                    "Пожалуйста, обратись к квалифицированному специалисту."
                ),
            )

    return PolicyDecision(blocked=False, category="general")
