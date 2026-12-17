# FireMind — чек-лист до публичного запуска

> Сейчас релиз не готов к публичному использованию. Этот список должен быть закрыт взрослым владельцем проекта и профильными специалистами.

## Владелец и право

- [ ] Родитель/законный представитель или другой взрослый владелец проекта согласовал аккаунты, хостинг и запуск.
- [ ] Определён оператор персональных данных и его законные контактные данные.
- [ ] Юрист проверил применимость 152-ФЗ, GDPR, AI Act и иных законов к странам пользователя, сервера и владельца.
- [ ] Проверено, нужно ли уведомление Роскомнадзора до начала обработки.
- [ ] Проверена локализация баз данных для данных граждан РФ.
- [ ] Проверена и, если нужно, оформлена трансграничная передача.
- [ ] Проверены условия всех облачных провайдеров и договоры обработки данных.
- [ ] Подготовлены пользовательская политика, условия, контакты и процедура обращений.
- [ ] Отдельно проверены требования к пользователям-несовершеннолетним.

## Безопасность

- [ ] Включён HTTPS с актуальной конфигурацией TLS.
- [ ] Нет общего API-ключа внутри APK для всех пользователей.
- [ ] Введена безопасная анонимная аутентификация устройств и отзыв токенов.
- [ ] Добавлены rate limits, квоты и защита от злоупотреблений.
- [ ] Секреты хранятся вне репозитория и APK; выполнено сканирование репозитория.
- [ ] Логи не содержат промпты, ответы, вложения, API-ключи или Authorization headers.
- [ ] Проверены резервные копии, crash dumps, swap и журналы провайдера.
- [ ] Проведён независимый аудит и тестирование безопасности.
- [ ] 45 локальных правил проверены тестами; их ограничения описаны пользователю.
- [ ] Шесть внешних моделей не включаются до проверки провайдеров, договоров, географии и правового основания.
- [ ] Проверка ответа модели работает отдельно от входной проверки.
- [ ] Настроена реакция на инциденты и удаление/блокирование данных.

## Инфраструктура и P2P

- [ ] Сервер реально развёрнут, проверен и мониторится.
- [ ] Установлена конкретная версия модели и проверена её лицензия/происхождение.
- [ ] Публичные узлы P2P не включаются до правовой и технической проверки.
- [ ] Проверено, кто управляет каждым вычислительным узлом и где он находится.
- [ ] Подтверждено удаление временных данных во всех компонентах.
- [ ] Существуют резервный и аварийный сценарии.

## Вложения

- [ ] Для каждого формата реализован отдельный изолированный processor.
- [ ] Есть лимиты размера, проверка типов содержимого и sandbox.
- [ ] Удаление временных файлов проверено после успеха, ошибки и перезапуска.
- [ ] Проверены журналы, crash dumps, swap, snapshots и резервные копии.
- [ ] Не включена загрузка бинарных файлов, пока нет безопасной обработки.

## Приложение

- [ ] Пользователь видит понятное уведомление о том, что общается с ИИ и текст уходит на сервер.
- [ ] Пользователь может очистить локальную переписку.
- [ ] Нет скрытой аналитики и рекламных SDK.
- [ ] API-ключ пользователя не общий для всех установок.
- [ ] Все разрешения Android минимальны и объяснены.
- [ ] Проверены сборка, совместимость устройств и ошибки сети.


## FireMotion — серверная очередь длинных роликов

- [ ] Backend image installs Blender, ffmpeg and ffprobe from the pinned server distribution.
- [ ] Android client does not download any AI/model weights; only job metadata and user-requested output are transferred.
- [ ] MP4 durations are rejected above 3600 seconds (1 hour); job deadlines are capped at 108000 seconds (30 hours, including queue time).
- [ ] Persistent job ownership is bound to the authenticated installation hash.
- [ ] Queue recovery after backend restart is tested; in-progress renders restart from the beginning and must remain within the original deadline.
- [ ] Completed media is served by authenticated streaming download, not Base64 or full-file memory buffering.
- [ ] Output files are stored under the persistent /data/firemotion volume, limited to 4 GiB each and removed after 7 days.
- [ ] Disk reserve checks reject long renders before the server volume runs out of space.
- [ ] Android saves the pending job ID so it can recover the status after the app is reopened.
- [ ] GitHub CI runs the real short MP4 Blender integration test, not only Python unit tests.
- [ ] Output is validated as a single H.264 stream at 1280×720 and 24 fps with the requested bounded duration.
- [ ] Editable project ZIP contains only animation.mp4, firemotion_scene.blend, storyboard.json and README.txt.
- [ ] Blender runs with a restricted environment that does not inherit API secrets, with a single-job lock and timeout.
- [ ] Temporary render workspaces are deleted after success and failure.
- [ ] Plain-text screenplay parser is tested for scene headings, dialogue, action/environment detection and the 24-shot ceiling; executable scripts, image uploads and arbitrary assets remain unavailable.
- [ ] Blender tests verify marker-driven virtual camera cuts, per-shot environment visibility, captions and the one-hour media-duration limit.
- [ ] A real backend host has sufficient CPU/RAM, disk and rendering capacity and is monitored; no public host is provisioned by this repository.
- [ ] Server-side hosting and electricity costs are disclosed even though paid inference APIs have been removed.
- [ ] Production release gate remains closed until the responsible adult project operator completes security, privacy, host access and log-retention review.
