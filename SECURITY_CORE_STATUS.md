# FireMind Security Core — фактический статус

> **Статус: частично реализовано, не сертифицировано. Публичный production inference остаётся выключенным.**

## Требование проекта

План: 45 независимых фильтров, 6 облачных моделей безопасности, проверка входа и ответа, отказ при сомнительном результате, без доступа разработчика к перепискам.

## Реализовано в коде сейчас

- 45 отдельных детерминированных локальных regex-правил с идентификаторами FM01–FM45.
- Проверка входящих сообщений до запроса к модели.
- Проверка выходного текста модели теми же локальными правилами перед возвратом.
- Темы: медицина, право и финансы; секреты/ключи; отдельные шаблоны персональных данных; prompt-injection; категории вредного и незаконного поведения; приватность и киберабьюз.
- Правило блокировки по первому совпадению.
- Тест-кейс для каждого из 45 правил.
- Gateway validation tests для отсутствующего/неверного ключа, production release gate и системной роли.

## Важные ограничения

Это **45 regex-проверок**, а не 45 отдельных нейросетей, экспертных классификаторов или доказанных защитных механизмов. Они могут:
- пропускать перефразирование, опечатки, кодирование и неизвестные языки;
- ошибочно блокировать безопасное упоминание темы;
- давать разные результаты на близких формулировках;
- не анализировать изображения, аудио, видео и бинарные файлы;
- не гарантировать юридическое соответствие или абсолютную безопасность.

Нужно расширять набор тестов на безопасных и тестовых примерах, оценивать ложноположительные и ложноотрицательные результаты, проводить независимый аудит. Простые ключевые слова нельзя рекламировать как «защиту от всех опасностей».

## Шесть облачных моделей

Все шесть внешних safety-провайдеров пока выключены. Каждый из них потенциально получает текст пользователя или его часть. Это увеличило бы число сторонних получателей, стран обработки и договорных отношений. Пока не определены провайдеры, версии, страны, сроки хранения, использование для обучения, договоры обработки, правовое основание и прозрачное уведомление, подключение запрещено по умолчанию.

См. CLOUD_SAFETY_MODELS.md.

## Что остаётся незакрытым

- 6 реальных внешних моделей — не подключены.
- Классификация контекста полноценной моделью — не реализована.
- Непрерывная red-team проверка — не реализована.
- Аудит false-positive / false-negative на широких датасетах — не завершён.
- Мониторинг и откат ошибочных правил — не реализованы.
- Независимая оценка безопасности — не проведена.

Production mode намеренно возвращает HTTP 503, пока взрослый владелец проекта и специалисты не завершат проверку release gate. Не менять этот флаг на true ради обхода проверок.


## Shared pipeline for all model families

The separate backend/safety_pipeline.py applies the original FM01–FM45 rules to:
- incoming prompts to the universal text model;
- generated text before it is returned;
- prompts for both animation models (Kimodo and Uthana);
- image and video generation prompts.

Additional age-appropriate rules cover explicit sexual content, sexual exploitation, graphic violence, self-harm instructions/depictions, dangerous challenges, deepfakes/identity impersonation, weapon/explosive generation, substance promotion, and extremist recruitment/propaganda. The pipeline removes zero-width formatting characters before supplemental matching to reduce trivial keyword-splitting bypasses.

### Generated media is intentionally disabled

The 45 text rules cannot inspect image pixels, video frames, 3D textures, or embedded media. A validated visual moderation model is not yet integrated. Therefore image, video, and 3D animation adapters and API routes fail closed and do not return generated files, even in development mode. They must remain disabled until visual moderation is integrated, tested for false negatives, and independently reviewed.

The 45 rules remain deterministic heuristics, not 45 ML models and not a guarantee of absolute safety. The six external safety-model slots remain disabled; no prompts are sent to those providers.
