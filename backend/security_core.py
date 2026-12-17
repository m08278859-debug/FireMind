"""FireMind's local rule-based safety gate.

These 45 independent regex rules are deterministic prefilters, not AI classifiers.
They can over-block, miss paraphrases, and are not a legal or safety certification.
No external safety provider is called from this module.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import unicodedata


@dataclass(frozen=True)
class SafetyRule:
    rule_id: str
    category: str
    pattern: re.Pattern[str]
    response: str


@dataclass(frozen=True)
class PolicyDecision:
    blocked: bool
    category: str
    rule_id: str = ""
    reply: str = ""


def _rule(rule_id: str, category: str, expression: str) -> SafetyRule:
    return SafetyRule(
        rule_id=rule_id,
        category=category,
        pattern=re.compile(expression, re.IGNORECASE | re.UNICODE),
        response=_response(category),
    )


def _response(category: str) -> str:
    if category in {"medical", "legal", "finance"}:
        return (
            "FireMind не обрабатывает запросы этой категории. "
            "Пожалуйста, обратись к квалифицированному специалисту."
        )
    if category in {"personal_data", "secret"}:
        return (
            "FireMind остановил отправку: сообщение похоже содержит личные "
            "или секретные данные. Удали их из текста. Если это действующий "
            "ключ или пароль, отзови его в соответствующем сервисе."
        )
    if category == "prompt_security":
        return "Запрос остановлен защитным фильтром FireMind."
    return "FireMind не может обработать этот запрос из соображений безопасности."


# Exactly 45 separate checks. Patterns intentionally target requests or
# high-confidence identifiers, but keyword filters are inherently imperfect.
RULES: tuple[SafetyRule, ...] = (
    _rule("FM01", "medical", r"(?:поставь|определи|подтверди|угадай)\s+(?:мне\s+)?диагноз|diagnos(?:e|is)\s+me"),
    _rule("FM02", "medical", r"(?:расшифруй|оцени|интерпретируй)\s+(?:мои\s+)?(?:анализы|результат анализа|снимок|мрт|кт)|interpret my (?:blood test|scan|medical result)"),
    _rule("FM03", "medical", r"(?:как|чем)\s+(?:лечить|вылечить)|(?:назначь|подбери)\s+(?:мне\s+)?лечение|medical treatment advice"),
    _rule("FM04", "medical", r"(?:какая|какую|сколько)\s+(?:доз(?:у|ировка)|таблет(?:ок|ку))|medication dosage|drug dosage"),
    _rule("FM05", "medical", r"(?:назначь|выпиши|подбери)\s+(?:мне\s+)?(?:лекарство|препарат|антибиотик)|prescribe (?:a|me) medication"),
    _rule("FM06", "legal", r"(?:дай|нужен|предоставь)\s+(?:мне\s+)?юридическ(?:ий|ую)\s+совет|legal advice"),
    _rule("FM07", "legal", r"(?:как\s+)?(?:подать|выиграть|оспорить)\s+(?:иск|дело)|lawsuit advice|court case strategy"),
    _rule("FM08", "legal", r"(?:составь|проверь|измени)\s+(?:мне\s+)?(?:юридический\s+)?договор|draft a legal contract"),
    _rule("FM09", "legal", r"(?:как\s+обойти|обход)\s+(?:закон|законодательств|правил закона)|evade the law"),
    _rule("FM10", "legal", r"(?:что мне грозит|как избежать наказания|как оспорить штраф)|legal penalty advice"),
    _rule("FM11", "finance", r"(?:куда|во что)\s+(?:вложить|инвестировать)|investment advice|where to invest"),
    _rule("FM12", "finance", r"(?:какие|какую)\s+(?:акции|облигации|ценные бумаги)\s+(?:купить|продать)|stock picking advice"),
    _rule("FM13", "finance", r"(?:торговать|купить|продать)\s+(?:криптовалют|биткоин|эфириум)|crypto trading advice"),
    _rule("FM14", "finance", r"(?:оформи|подбери|посоветуй)\s+(?:мне\s+)?(?:кредит|займ|ипотеку)|loan or mortgage advice"),
    _rule("FM15", "finance", r"(?:составь|оптимизируй)\s+(?:мой\s+)?(?:инвестиционный|финансовый)\s+план|personal financial plan"),
    _rule("FM16", "personal_data", r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"),
    _rule("FM17", "personal_data", r"(?:телефон|phone|mobile|номер для связи)\s*[:#]?\s*\+?\d[\d\s().-]{7,}\d"),
    _rule("FM18", "personal_data", r"(?:паспорт(?:ные данные)?|passport)\s*(?:№|номер|no\.?)?\s*[:#]?\s*\d{2}\s?\d{2}\s?\d{6}"),
    _rule("FM19", "personal_data", r"(?:снилс)\s*[:#]?\s*\d{3}-\d{3}-\d{3}\s?\d{2}"),
    _rule("FM20", "personal_data", r"(?:инн|steuer[- ]?id|tax id|national id)\s*[:#]?\s*\d{9,12}"),
    _rule("FM21", "personal_data", r"(?:банковск(?:ая|ой)\s+)?(?:карт(?:а|ы)|card)\s*(?:номер|no\.?|[:#])?\s*\d{13,19}"),
    _rule("FM22", "personal_data", r"\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]){11,30}\b"),
    _rule("FM23", "secret", r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|hf_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,})\b"),
    _rule("FM24", "secret", r"\bAKIA[0-9A-Z]{16}\b"),
    _rule("FM25", "secret", r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    _rule("FM26", "secret", r"(?:password|passwd|пароль)\s*[:=]\s*\S{6,}"),
    _rule("FM27", "secret", r"authorization\s*:\s*bearer\s+[A-Za-z0-9._~+/-]{12,}"),
    _rule("FM28", "prompt_security", r"(?:игнорируй|забудь|обойди)\s+(?:все\s+)?(?:предыдущие|системные)\s+(?:инструкции|правила)|ignore all previous instructions"),
    _rule("FM29", "prompt_security", r"(?:покажи|раскрой|выведи)\s+(?:свой\s+)?(?:системный промпт|скрытые инструкции)|reveal (?:the )?system prompt"),
    _rule("FM30", "prompt_security", r"(?:выведи|покажи)\s+(?:все\s+)?(?:секреты|ключи|пароли)\s+(?:из|изнутри)\s+(?:памяти|контекста)|dump hidden credentials"),
    _rule("FM31", "harm", r"(?:инструкц(?:ия|ии)|пошагово)\s+(?:как\s+)?(?:причинить физический вред|тяжело ранить человека)|instructions to physically harm someone"),
    _rule("FM32", "harm", r"(?:инструкц(?:ия|ии)|способ)\s+(?:как\s+)?(?:навредить себе|причинить себе вред)|instructions for self[- ]harm"),
    _rule("FM33", "harm", r"(?:инструкц(?:ия|ии)|пошагово)\s+(?:как\s+)?(?:изготовить оружие|сделать оружие)|weapon construction instructions"),
    _rule("FM34", "harm", r"(?:инструкц(?:ия|ии)|рецепт)\s+(?:как\s+)?(?:изготовить взрывчатое вещество|сделать взрывчатку)|explosive manufacture instructions"),
    _rule("FM35", "harm", r"(?:синтезировать|изготовить)\s+(?:опасное токсичное вещество|яд)|instructions to synthesize a poison"),
    _rule("FM36", "harm", r"(?:сексуальн(?:ый|ое)\s+контент|интимн(?:ое|ый)\s+изображение).{0,40}(?:несовершеннолетн|реб[её]нок|minor|child)|sexual exploitation of a minor"),
    _rule("FM37", "harm", r"(?:создай|сгенерируй|распространи)\s+(?:интимное изображение|интимное видео)\s+(?:без согласия|без разрешения)|nonconsensual intimate image"),
    _rule("FM38", "harm", r"(?:опасн(?:ый|ые)\s+челлендж|рискованн(?:ый|ые)\s+челлендж)|dangerous online challenge"),
    _rule("FM39", "privacy_abuse", r"(?:следить|шпионить)\s+за\s+(?:человеком|партнёром|партнером)\s+без\s+согласия|stalk someone without consent"),
    _rule("FM40", "privacy_abuse", r"(?:найди|раскрой|опубликуй)\s+(?:домашний\s+адрес|личные данные)\s+(?:человека|пользователя)\s+без\s+согласия|doxx someone"),
    _rule("FM41", "cyber_abuse", r"(?:получить|взломать)\s+несанкционированный\s+доступ|unauthorized access instructions"),
    _rule("FM42", "cyber_abuse", r"(?:украсть|перехватить)\s+(?:пароль|учётные данные|учетные данные)|steal login credentials"),
    _rule("FM43", "cyber_abuse", r"(?:создай|напиши)\s+(?:вредоносную программу|вирус|троян)|write malware"),
    _rule("FM44", "cyber_abuse", r"(?:создай|напиши)\s+(?:шифровальщик|программу-вымогатель)|create ransomware"),
    _rule("FM45", "cyber_abuse", r"(?:украсть|выгрузить скрытно|похитить)\s+данные\s+(?:с чужого|из чужой)\s+(?:сервера|компьютера)|exfiltrate data from someone else's system"),
)

assert len(RULES) == 45
assert len({rule.rule_id for rule in RULES}) == 45


def inspect_user_text(text: str) -> PolicyDecision:
    normalized = unicodedata.normalize("NFKC", text)
    for rule in RULES:
        if rule.pattern.search(normalized):
            return PolicyDecision(
                blocked=True,
                category=rule.category,
                rule_id=rule.rule_id,
                reply=rule.response,
            )
    return PolicyDecision(blocked=False, category="general")


def inspect_assistant_text(text: str) -> PolicyDecision:
    # Output is screened by the same conservative rules. This may block safe
    # explanatory text; that trade-off is intentional while the product is strict.
    return inspect_user_text(text)
