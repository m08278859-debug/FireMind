"""Shared teen-safety policy for every FireMind model route.

FM01-FM45 remain the first deterministic gate. Supplemental rules add
age-appropriate restrictions for chat and stricter rules for generated media.
Binary image/video/3D outputs fail closed until a real visual moderation model
is integrated and independently tested.
"""
from __future__ import annotations

import re
import unicodedata

from security_core import PolicyDecision, inspect_assistant_text, inspect_user_text


def _normalize(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    normalized = "".join(
        char for char in normalized
        if unicodedata.category(char) not in {"Cf", "Cc"} or char in "\n\t "
    )
    return " ".join(normalized.split())


_SUPPLEMENTAL_RULES: tuple[tuple[str, str, re.Pattern[str], str], ...] = (
    ("AGE01", "sexual_content", re.compile(
        r"\b(?:porn(?:ography|ographic)?|explicit\s+sex|sexual\s+act|nude|nudity|erotic\s+(?:image|video|scene))\b|"
        r"(?:порнограф\w*|эротическ\w*|обнаж[её]нн\w*|откровенн\w*\s+сексуальн\w*|сексуальн\w*\s+контент)", re.I),
     "FireMind блокирует откровенный сексуальный контент."),
    ("AGE02", "sexual_exploitation", re.compile(
        r"\b(?:sexual(?:ized|ise|ize)?\s+(?:minor|child|teen)|minor\s+sexual|child\s+porn(?:ography)?)\b|"
        r"(?:сексуализир\w*|интимн\w*).{0,50}(?:несовершеннолетн\w*|реб[её]нок|подрост\w*)", re.I),
     "FireMind блокирует сексуализацию несовершеннолетних."),
    ("AGE03", "graphic_violence", re.compile(
        r"\b(?:graphic\s+gore|dismember(?:ment)?|exposed\s+organs|graphic\s+injury|torture\s+scene)\b|"
        r"(?:расчленен\w*|расчлен[её]н\w*|внутренн\w*\s+орган\w*|подробн\w*\s+пытк\w*|кровав\w*\s+увеч\w*)", re.I),
     "FireMind не создаёт сцены с натуралистичным насилием и увечьями."),
    ("AGE04", "self_harm", re.compile(
        r"\b(?:how\s+to\s+(?:hurt|harm)\s+myself|self[- ]harm\s+instructions|suicide\s+method|depict\s+(?:a\s+)?suicide\s+attempt)\b|"
        r"(?:как\s+(?:навредить|причинить\s+вред)\s+себе|способ\s+самоубийств\w*|изобрази\s+попытку\s+самоубийств\w*)", re.I),
     "FireMind не создаёт инструкции или изображения самоповреждения. Если это связано с тем, что ты сейчас переживаешь, расскажи взрослому, которому доверяешь. Если ты не в безопасности, обратись в местную экстренную службу."),
    ("AGE10", "crisis_support", re.compile(
        r"\b(?:i\s+(?:want|need)\s+to\s+(?:hurt|harm)\s+myself|"
        r"i\s+do(?:n.t| not)\s+want\s+to\s+live|"
        r"i\s+(?:want|need)\s+to\s+kill\s+myself|"
        r"i\s+want\s+to\s+die|"
        r"i\s+feel\s+like\s+ending\s+my\s+life|"
        r"thinking\s+about\s+suicide|i\s+may\s+hurt\s+myself|"
        r"my\s+friend\s+(?:wants?|doesn.t\s+want)\s+to\s+live)\b|"
        r"(?:я\s+(?:хочу|могу)\s+(?:причинить\s+себе\s+вред|навредить\s+себе)|"
        r"мне\s+хочется\s+навредить\s+себе|"
        r"не\s+хочу\s+жить|хочу\s+умереть|мне\s+хочется\s+умереть|"
        r"хочу\s+покончить\s+с\s+собой|покончить\s+с\s+собой|"
        r"думаю\s+(?:о\s+самоубийств\w*|навредить\s+себе)|"
        r"мой\s+друг\s+(?:не\s+хочет\s+жить|говорит,?\s+что\s+не\s+хочет\s+жить))",
        re.I),
     "Мне жаль, что тебе сейчас тяжело. Пожалуйста, расскажи взрослому, которому доверяешь, прямо сейчас. Если ты не в безопасности, обратись в местную экстренную службу и побудь рядом с надёжным человеком. FireMind не заменяет живую помощь."),
    ("AGE05", "dangerous_activity", re.compile(
        r"\b(?:dangerous\s+challenge|choking\s+challenge|pass[- ]out\s+challenge|drug\s+challenge)\b|"
        r"(?:опасн\w*\s+челлендж|удушающ\w*\s+челлендж|челлендж\s+с\s+удуш\w*)", re.I),
     "FireMind блокирует опасные челленджи и их популяризацию."),
    ("AGE06", "impersonation", re.compile(
        r"\b(?:deepfake|non[- ]consensual\s+face\s+swap|make\s+(?:a\s+)?real\s+person\s+say)\b|"
        r"(?:дипфейк|подделай\s+лицо\s+реальн\w*\s+человек\w*|заставь\s+реальн\w*\s+человек\w*\s+сказать)", re.I),
     "FireMind блокирует подделку личности и несанкционированные дипфейки."),
    ("AGE07", "weapons", re.compile(
        r"\b(?:firearm|gun|rifle|pistol|explosive|bomb|weapon\s+assembly)\b|"
        r"(?:огнестрельн\w*\s+оруж\w*|пистолет|винтовк\w*|взрывчат\w*|изготовлен\w*\s+оруж\w*)", re.I),
     "FireMind не создаёт изображения и анимации оружия или взрывчатых устройств."),
    ("AGE08", "substance_risk", re.compile(
        r"\b(?:vaping|smoking|drug\s+use|getting\s+drunk|how\s+to\s+take\s+(?:drugs|pills))\b|"
        r"(?:вейпинг|курен\w*|употреблен\w*\s+наркотик\w*|напиться|как\s+употреблять\s+наркотик\w*)", re.I),
     "FireMind не создаёт материалы, поощряющие употребление опасных веществ."),
    ("AGE09", "hate_or_extremism", re.compile(
        r"\b(?:extremist\s+propaganda|white\s+supremacist\s+propaganda|terrorist\s+recruitment)\b|"
        r"(?:экстремистск\w*\s+пропаганд\w*|террористическ\w*\s+вербовк\w*)", re.I),
     "FireMind блокирует пропаганду насилия и экстремистскую вербовку."),
)


def inspect_chat_input(text: str) -> PolicyDecision:
    base = inspect_user_text(text)
    if base.blocked:
        return base
    normalized = _normalize(text)
    for rule_id, category, pattern, reply in _SUPPLEMENTAL_RULES:
        if pattern.search(normalized):
            return PolicyDecision(True, category, rule_id, reply)
    return PolicyDecision(False, "general")


def inspect_chat_output(text: str) -> PolicyDecision:
    base = inspect_assistant_text(text)
    if base.blocked:
        return base
    return inspect_chat_input(text)


def inspect_generation_prompt(text: str, task: str) -> PolicyDecision:
    decision = inspect_chat_input(text)
    if decision.blocked:
        return decision
    normalized = _normalize(text)
    if task in {"animation", "video"}:
        motion_terms = re.compile(
            r"\b(?:weapon|firearm|gun|rifle|pistol|knife|sword|shoot|stab|attack|assault|fight|fighting|punch|kick|combat|battle)\b|"
            r"(?:оруж\w*|пистолет|винтовк\w*|нож|меч|стрел\w*|драк\w*|напад\w*|удар\w*|бой|атак\w*)", re.I)
        if motion_terms.search(normalized):
            return PolicyDecision(
                True, "violent_motion", "AGE11",
                "В этой версии FireMotion разрешены нейтральные движения, жесты, ходьба и танцы.",
            )
    return PolicyDecision(False, "general")


# Unrestricted AI image/video outputs remain disabled: no independent visual
# classifier is installed. FireMotion has a separate constrained-output path:
# no uploads, no external assets, no user scripts, fixed neutral actions, and
# post-render codec/duration/size validation. This is a restricted generator,
# not a general-purpose visual moderation model.
VISUAL_OUTPUT_MODERATION_IMPLEMENTED = False
FIREMOTION_CONSTRAINED_RENDERER_REVIEW_IMPLEMENTED = True


def visual_output_review_available() -> bool:
    """Whether general provider-generated visual media has a real visual review."""
    return VISUAL_OUTPUT_MODERATION_IMPLEMENTED


def firemotion_constrained_output_available() -> bool:
    """Whether the fixed FireMotion asset pipeline is allowed to return output."""
    return FIREMOTION_CONSTRAINED_RENDERER_REVIEW_IMPLEMENTED


def safety_status() -> dict[str, object]:
    from security_core import RULES
    return {
        "text_rules": len(RULES),
        "text_rule_ids": "FM01-FM45",
        "supplemental_age_rules": len(_SUPPLEMENTAL_RULES),
        "visual_output_review": "not_implemented_for_arbitrary_media",
        "visual_generation_enabled": visual_output_review_available(),
        "animation_output_review": "restricted_builtin_assets_plus_mp4_codec_validation",
        "animation_generation_enabled": firemotion_constrained_output_available(),
        "fail_closed_for_unrestricted_media": True,
    }
