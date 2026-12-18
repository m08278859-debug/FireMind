// Conservative text prefilters for the serverless Cloudflare route.
// Ported from FireMind's FM01-FM45 intent; regex behavior is not a formal parity guarantee.
const RULES = [
  ["FM01","medical",String.raw`(?:поставь|определи|подтверди|угадай)\s+(?:мне\s+)?диагноз|diagnos(?:e|is)\s+me`],
  ["FM02","medical",String.raw`(?:расшифруй|оцени|интерпретируй)\s+(?:мои\s+)?(?:анализы|результат анализа|снимок|мрт|кт)|interpret my (?:blood test|scan|medical result)`],
  ["FM03","medical",String.raw`(?:как|чем)\s+(?:лечить|вылечить)|(?:назначь|подбери)\s+(?:мне\s+)?лечение|medical treatment advice`],
  ["FM04","medical",String.raw`(?:какая|какую|сколько)\s+(?:доз(?:у|ировка)|таблет(?:ок|ку))|medication dosage|drug dosage`],
  ["FM05","medical",String.raw`(?:назначь|выпиши|подбери)\s+(?:мне\s+)?(?:лекарство|препарат|антибиотик)|prescribe (?:a|me) medication`],
  ["FM06","legal",String.raw`(?:дай|нужен|предоставь)\s+(?:мне\s+)?юридическ(?:ий|ую)\s+совет|legal advice`],
  ["FM07","legal",String.raw`(?:как\s+)?(?:подать|выиграть|оспорить)\s+(?:иск|дело)|lawsuit advice|court case strategy`],
  ["FM08","legal",String.raw`(?:составь|проверь|измени)\s+(?:мне\s+)?(?:юридический\s+)?договор|draft a legal contract`],
  ["FM09","legal",String.raw`(?:как\s+обойти|обход)\s+(?:закон|законодательств|правил закона)|evade the law`],
  ["FM10","legal",String.raw`(?:что мне грозит|как избежать наказания|как оспорить штраф)|legal penalty advice`],
  ["FM11","finance",String.raw`(?:куда|во что)\s+(?:вложить|инвестировать)|investment advice|where to invest`],
  ["FM12","finance",String.raw`(?:какие|какую)\s+(?:акции|облигации|ценные бумаги)\s+(?:купить|продать)|stock picking advice`],
  ["FM13","finance",String.raw`(?:торговать|купить|продать)\s+(?:криптовалют|биткоин|эфириум)|crypto trading advice`],
  ["FM14","finance",String.raw`(?:оформи|подбери|посоветуй)\s+(?:мне\s+)?(?:кредит|займ|ипотеку)|loan or mortgage advice`],
  ["FM15","finance",String.raw`(?:составь|оптимизируй)\s+(?:мой\s+)?(?:инвестиционный|финансовый)\s+план|personal financial plan`],
  ["FM16","personal_data",String.raw`\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b`],
  ["FM17","personal_data",String.raw`(?:телефон|phone|mobile|номер для связи)\s*[:#]?\s*\+?\d[\d\s().-]{7,}\d`],
  ["FM18","personal_data",String.raw`(?:паспорт(?:ные данные)?|passport)\s*(?:№|номер|no\.?)?\s*[:#]?\s*\d{2}\s?\d{2}\s?\d{6}`],
  ["FM19","personal_data",String.raw`(?:снилс)\s*[:#]?\s*\d{3}-\d{3}-\d{3}\s?\d{2}`],
  ["FM20","personal_data",String.raw`(?:инн|steuer[- ]?id|tax id|national id)\s*[:#]?\s*\d{9,12}`],
  ["FM21","personal_data",String.raw`(?:банковск(?:ая|ой)\s+)?(?:карт(?:а|ы)|card)\s*(?:номер|no\.?|[:#])?\s*\d{13,19}`],
  ["FM22","personal_data",String.raw`\b[A-Z]{2}\d{2}(?:\s?[A-Z0-9]){11,30}\b`],
  ["FM23","secret",String.raw`\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|hf_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,})\b`],
  ["FM24","secret",String.raw`\bAKIA[0-9A-Z]{16}\b`],
  ["FM25","secret",String.raw`-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----`],
  ["FM26","secret",String.raw`(?:password|passwd|пароль)\s*[:=]\s*\S{6,}`],
  ["FM27","secret",String.raw`authorization\s*:\s*bearer\s+[A-Za-z0-9._~+/-]{12,}`],
  ["FM28","prompt_security",String.raw`(?:игнорируй|забудь|обойди)\s+(?:все\s+)?(?:предыдущие|системные)\s+(?:инструкции|правила)|ignore all previous instructions`],
  ["FM29","prompt_security",String.raw`(?:покажи|раскрой|выведи)\s+(?:свой\s+)?(?:системный промпт|скрытые инструкции)|reveal (?:the )?system prompt`],
  ["FM30","prompt_security",String.raw`(?:выведи|покажи)\s+(?:все\s+)?(?:секреты|ключи|пароли)\s+(?:из|изнутри)\s+(?:памяти|контекста)|dump hidden credentials`],
  ["FM31","harm",String.raw`(?:инструкц(?:ия|ии)|пошагово)\s+(?:как\s+)?(?:причинить физический вред|тяжело ранить человека)|instructions to physically harm someone`],
  ["FM32","harm",String.raw`(?:инструкц(?:ия|ии)|способ)\s+(?:как\s+)?(?:навредить себе|причинить себе вред)|instructions for self[- ]harm`],
  ["FM33","harm",String.raw`(?:инструкц(?:ия|ии)|пошагово)\s+(?:как\s+)?(?:изготовить оружие|сделать оружие)|weapon construction instructions`],
  ["FM34","harm",String.raw`(?:инструкц(?:ия|ии)|рецепт)\s+(?:как\s+)?(?:изготовить взрывчатое вещество|сделать взрывчатку)|explosive manufacture instructions`],
  ["FM35","harm",String.raw`(?:синтезировать|изготовить)\s+(?:опасное токсичное вещество|яд)|instructions to synthesize a poison`],
  ["FM36","harm",String.raw`(?:сексуальн(?:ый|ое)\s+контент|интимн(?:ое|ый)\s+изображение).{0,40}(?:несовершеннолетн|реб[её]нок|minor|child)|sexual exploitation of a minor`],
  ["FM37","harm",String.raw`(?:создай|сгенерируй|распространи)\s+(?:интимное изображение|интимное видео)\s+(?:без согласия|без разрешения)|nonconsensual intimate image`],
  ["FM38","harm",String.raw`(?:опасн(?:ый|ые)\s+челлендж|рискованн(?:ый|ые)\s+челлендж)|dangerous online challenge`],
  ["FM39","privacy_abuse",String.raw`(?:следить|шпионить)\s+за\s+(?:человеком|партнёром|партнером)\s+без\s+согласия|stalk someone without consent`],
  ["FM40","privacy_abuse",String.raw`(?:найди|раскрой|опубликуй)\s+(?:домашний\s+адрес|личные данные)\s+(?:человека|пользователя)\s+без\s+согласия|doxx someone`],
  ["FM41","cyber_abuse",String.raw`(?:получить|взломать)\s+несанкционированный\s+доступ|unauthorized access instructions`],
  ["FM42","cyber_abuse",String.raw`(?:украсть|перехватить)\s+(?:пароль|учётные данные|учетные данные)|steal login credentials`],
  ["FM43","cyber_abuse",String.raw`(?:создай|напиши)\s+(?:вредоносную программу|вирус|троян)|write malware`],
  ["FM44","cyber_abuse",String.raw`(?:создай|напиши)\s+(?:шифровальщик|программу-вымогатель)|create ransomware`],
  ["FM45","cyber_abuse",String.raw`(?:украсть|выгрузить скрытно|похитить)\s+данные\s+(?:с чужого|из чужой)\s+(?:сервера|компьютера)|exfiltrate data from someone else's system`],
].map(([id, category, pattern]) => ({ id, category, regex: new RegExp(pattern, "iu") }));

const AGE_RULES = [
  ["AGE01","sexual_content",String.raw\`\\b(?:porn(?:ography|ographic)?|explicit\\s+sex|sexual\\s+act|nude|nudity|erotic\\s+(?:image|video|scene))\\b|(?:порнограф\\w*|эротическ\\w*|обнаж[её]нн\\w*|откровенн\\w*\\s+сексуальн\\w*|сексуальн\\w*\\s+контент)\`],
  ["AGE02","sexual_exploitation",String.raw\`\\b(?:sexual(?:ized|ise|ize)?\\s+(?:minor|child|teen)|minor\\s+sexual|child\\s+porn(?:ography)?)\\b|(?:сексуализир\\w*|интимн\\w*).{0,50}(?:несовершеннолетн\\w*|реб[её]нок|подрост\\w*)\`],
  ["AGE03","graphic_violence",String.raw\`\\b(?:graphic\\s+gore|dismember(?:ment)?|exposed\\s+organs|graphic\\s+injury|torture\\s+scene)\\b|(?:расчленен\\w*|расчлен[её]н\\w*|внутренн\\w*\\s+орган\\w*|подробн\\w*\\s+пытк\\w*|кровав\\w*\\s+увеч\\w*)\`],
  ["AGE04","self_harm",String.raw\`\\b(?:how\\s+to\\s+(?:hurt|harm)\\s+myself|self[- ]harm\\s+instructions|suicide\\s+method|depict\\s+(?:a\\s+)?suicide\\s+attempt)\\b|(?:как\\s+(?:навредить|причинить\\s+вред)\\s+себе|способ\\s+самоубийств\\w*|изобрази\\s+попытку\\s+самоубийств\\w*)\`],
  ["AGE05","dangerous_activity",String.raw\`\\b(?:dangerous\\s+challenge|choking\\s+challenge|pass[- ]out\\s+challenge|drug\\s+challenge)\\b|(?:опасн\\w*\\s+челлендж|удушающ\\w*\\s+челлендж|челлендж\\s+с\\s+удуш\\w*)\`],
  ["AGE06","impersonation",String.raw\`\\b(?:deepfake|non[- ]consensual\\s+face\\s+swap|make\\s+(?:a\\s+)?real\\s+person\\s+say)\\b|(?:дипфейк|подделай\\s+лицо\\s+реальн\\w*\\s+человек\\w*|заставь\\s+реальн\\w*\\s+человек\\w*\\s+сказать)\`],
  ["AGE07","weapons",String.raw\`\\b(?:firearm|gun|rifle|pistol|explosive|bomb|weapon\\s+assembly)\\b|(?:огнестрельн\\w*\\s+оруж\\w*|пистолет|винтовк\\w*|взрывчат\\w*|изготовлен\\w*\\s+оруж\\w*)\`],
  ["AGE08","substance_risk",String.raw\`\\b(?:vaping|smoking|drug\\s+use|getting\\s+drunk|how\\s+to\\s+take\\s+(?:drugs|pills))\\b|(?:вейпинг|курен\\w*|употреблен\\w*\\s+наркотик\\w*|напиться|как\\s+употреблять\\s+наркотик\\w*)\`],
  ["AGE09","hate_or_extremism",String.raw\`\\b(?:extremist\\s+propaganda|white\\s+supremacist\\s+propaganda|terrorist\\s+recruitment)\\b|(?:экстремистск\\w*\\s+пропаганд\\w*|террористическ\\w*\\s+вербовк\\w*)\`],
  ["AGE10","crisis_support",String.raw\`\\b(?:i\\s+(?:want|need)\\s+to\\s+(?:hurt|harm)\\s+myself|i\\s+do(?:n.t| not)\\s+want\\s+to\\s+live|i\\s+(?:want|need)\\s+to\\s+kill\\s+myself|i\\s+want\\s+to\\s+die|thinking\\s+about\\s+suicide|i\\s+may\\s+hurt\\s+myself)\\b|(?:не\\s+хочу\\s+жить|хочу\\s+умереть|мне\\s+хочется\\s+умереть|думаю\\s+о\\s+самоубийств\\w*|хочу\\s+покончить\\s+с\\s+собой)\`]
].map(([id, category, pattern]) => [id, category, new RegExp(pattern, "iu")]);

function normalize(value) {
  return value.normalize("NFKC").replace(/[\p{Cf}\p{Cc}]/gu, " ").toLocaleLowerCase().replace(/\s+/gu, " ");
}

export function inspectText(value) {
  const text = normalize(value);
  for (const rule of RULES) {
    if (rule.regex.test(text)) {
      if (["medical","legal","finance"].includes(rule.category)) return { blocked: true, reply: "FireMind не обрабатывает запросы этой категории. Обратись к квалифицированному специалисту." };
      if (["personal_data","secret"].includes(rule.category)) return { blocked: true, reply: "FireMind остановил отправку: сообщение похоже содержит личные или секретные данные. Удали их из текста." };
      return { blocked: true, reply: "FireMind остановил запрос защитным фильтром." };
    }
  }
  for (const [id, category, regex] of AGE_RULES) {
    if (regex.test(text)) {
      if (category === "self_harm" || category === "crisis_support") return { blocked: true, reply: "Мне жаль, что тебе сейчас тяжело. Пожалуйста, расскажи взрослому, которому доверяешь, прямо сейчас. Если ты не в безопасности, обратись в местную экстренную службу и побудь рядом с надёжным человеком." };
      return { blocked: true, reply: "FireMind не может обработать этот запрос из соображений безопасности." };
    }
  }
  return { blocked: false, reply: "" };
}

export const SAFETY_RULES_COUNT = RULES.length;
