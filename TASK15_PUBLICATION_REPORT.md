# SmartRecruit AI — подготовка GitHub, задание №15

Дата: 9 декабря 2026 года. Репозиторий: https://github.com/13shamhan/SmartRecruit-AI. Это подготовка к согласованию; публикация и приёмка коллегой ещё не выполнены.

## Исходное состояние и сохранение истории

Рабочая папка не была Git checkout. В `.publication/task15/repository` создан **локальный клон существующего репозитория**, не новый GitHub-репозиторий. Получена вся доступная история и remote-tracking ветки. База — main, commit `d81dfd6741772c2da59dd02a49749b2bd69c8e0e`; подготовка ведётся в локальной ветке `feature/T15-final-handoff`.

В main первоначально 4 файла: README.md, CONTRIBUTING.md, docs/KANBAN_S9_RULES.md и docs/S10_ACCEPTANCE_AND_DECISIONS.md. CONTRIBUTING и оба документа сохранены побайтно. Старый README побайтно сохранён в docs/README_BEFORE_T15.md, актуальный README добавляет инструкции реализации. История, старые ветки и их материалы не переписывались. В частности, исходные материалы task5-charter, task6-site-report, task7-sprint-planning, 13shamhan-patch-1 и training/s10-* остаются в соответствующих ветках. **Полного комплекта заданий №1–14 в main нет**; эта подготовка не утверждает, что отсутствующие документы восстановлены или автоматически объединены.

Правила CONTRIBUTING требуют отдельную ветку, PR и проверку другим участником. Слияние в main без этой проверки не планируется. Issues, Projects, настройки репозитория и remote refs не изменялись.

## Что включается

FastAPI/Uvicorn оболочка, локальный вызов Ollama qwen3:4b-instruct, SQLite-схема и backup-механизм **без базы и конфигурации пароля**, frontend HTML/CSS/JS, рейтинг, ручное подтверждение AI, public/local PowerShell и Python supervisor, все существующие unittest и синтетический корпус. Предел public — 9 часов, срок cookie — прежние 4 часа. Сайт и бизнес-функции не изменялись.

Добавлены только средства передачи: корневой README, проверка Git index scripts/check_publication.py, безопасный локальный smoke scripts/verify_clean_install.py и данный отчёт. Исторические Markdown-отчёты сохраняются в публичных копиях: пути профиля Windows и старая временная HTTPS-ссылка обезличены, добавлена пометка об исключённых сырых доказательствах. Оригиналы остаются локально без изменений. Прежний backend README сохранён в docs/history/BACKEND_README_BEFORE_T15.md; его публичная текущая версия ссылается на новую инструкцию.

Точный список файлов будущего дерева приведён ниже после проверки index. Локальный JSON-манифест содержит также размер, SHA256 и Git blob каждого файла; он хранится только в `.publication/task15/evidence/index-audit.json` и не включается в коммит.

## Исключения и проверка приватности

Не копировались runtime, рабочая SQLite и её журналы, credentials.json, сессии/токены/cookie, backup-копии, .venv, кэши, tools/cloudflared.exe и сведения о локальном скачивании, старые сырые JSON/логи и папки результатов, личные документы и реальные резюме. Дополнен корневой и backend .gitignore: приватные пути, расширения SQLite и WAL/SHM/journal, конфигурации секретов, среды, бинарники/архивы, логи, результаты и вся .publication. Локальные исключённые файлы не удалялись.

Аудит проверяет **все байты Git index**, а не только .gitignore: запрещённые пути/типы, symlink/conflict entries, неизвестные бинарные данные, ключи известных форматов, private key, JWT/Bearer, строковые credentials, email и пути Windows. Значения потенциальных секретов не печатаются. Отдельно проверяется git check-ignore для вложенных и типовых приватных путей. Принудительное добавление приватного файла также должно отклоняться проверкой index.

Проверены исходники, тестовые тексты, HTML/JS/CSS, PowerShell, конфигурации зависимостей и все включаемые документы. Строки SYNTH_INVALID и SYNTHETIC-wrong — проверенные заведомо неверные входные значения для негативных тестов, реальные тестовые пароли создаются secrets.token_urlsafe и живут только во временных данных. Это не пароль проекта. Публичные имена авторов и ссылки на учебные GitHub Issues сохранены как уже опубликованный контекст проекта; реальных резюме в поставке нет.

Сканирование эвристическое и дополнено ручным просмотром находок; оно не доказывает отсутствие любых возможных секретов. Уже опубликованная история других веток не переписывалась и не считается полностью проаудированной этим этапом. Пакеты зависимостей устанавливались из lock, но полный CVE-аудит не входил в задачу.

## Проверки

| Проверка | Фактический результат |
| --- | --- |
| Полный unittest локального проекта | **58/58**, 34,675 с; журнал local-tests.txt |
| Полный unittest чистой копии в новом venv | **58/58**, 34,575 с; журнал clean-tests.txt |
| Установка зависимостей | Lock установлен успешно; до установки был только pip; include-system-site-packages=false; FastAPI/httpx/Pydantic/Uvicorn импортируются из нового venv |
| pip check | No broken requirements found |
| Настоящий HTTP smoke чистой установки | **17 групп проверок прошли**, 7,092 с: реальный setup.py с отдельным случайным паролем, пустая база, сайт/статика, закрытые API и приватные файлы, вход, создание/изменение вакансии и кандидата, CSRF, второй клиент, рейтинг 100, настоящий перезапуск с сохранением данных, backup/restore/integrity_check, выход, отсутствие чувствительных маркеров в журнале |
| Удаление тестовых данных | TemporaryDirectory удалена, свой Uvicorn остановлен; отдельная чистая копия не содержит SQLite, credentials или exe |
| Точный index | 56 файлов; 0 блокирующих находок; отдельно рассмотрены 3 вхождения заведомо неверных синтетических паролей |
| Проверки исключений Git | **28/28** приватных путей игнорируются, включая вложенные пути |
| Негативные проверки самого аудита | Принудительно отслеживаемая синтетическая .db и искусственный токеноподобный маркер отклонены; проверялся только отдельный временный index, основной index не изменился |
| Сохранение истории и документов | HEAD равен исходному main; CONTRIBUTING и оба старых docs совпали с Git blob; архив старого README совпал; удалений нет |
| Сохранение рабочих файлов | SHA256 рабочей SQLite и credentials.json до/после совпали; настройки и процесс Ollama не изменялись |

Журналы и JSON-подтверждения расположены в `.publication/task15/evidence/` и исключены из коммита. Подготовка включает 53 изменяемых пути (52 добавления и обновление README); итоговое дерево — 56 файлов с учётом трёх неизменённых старых материалов. В двух исторических скриптах сверки рейтинга убраны только пустые строки в конце для git diff --check; формула не менялась. Автотесты в текущей версии включают проверку границы публичного срока 9 часов, поэтому фактическое число — 58, а не прежние 57.

Используется отдельный clean-venv без system-site-packages: до установки в нём был только pip. Зависимости устанавливаются из requirements-lock.txt. Чистые исходники экспортируются из проверяемого Git index в `.publication/task15/clean-copy`, без .git, runtime, рабочей SQLite, credentials, старых доказательств и .venv. Smoke создаёт собственную базу и случайный пароль в TemporaryDirectory, использует свободный loopback-порт и завершает свой Uvicorn. Он не отправляет запросов к Ollama и не включает Cloudflare. Модельные ответы unittest подставлены; реальная генерация AI в этой задаче не проверяется и не выдаётся за выполненную.

Рабочая SQLite и credentials не открываются приложением для этой проверки. До и после сравниваются SHA256 файлов без печати их содержимого. Существующие процессы и настройки Ollama/туннеля не меняются.

## Git-операции: выполнено и план

Выполнено только локально: `git clone --no-hardlinks` существующего URL, read-only log/branch/ls-tree/rev-parse, `git switch -c feature/T15-final-handoff`, подготовка файлов, затем `git add -- .gitignore README.md TASK15_PUBLICATION_REPORT.md CONTRIBUTING.md docs scripts smartrecruit-backend web start-local.ps1 start-public.ps1 stop-public.ps1` и просмотр diff. Проверка использует git cat-file, git check-ignore и git write-tree. Для двух негативных проб использованы git hash-object -w и git update-index --cacheinfo с отдельным GIT_INDEX_FILE; временный index удалён, основной не менялся. git checkout-index экспортировал подготовленные файлы в чистую копию. Это не создание коммита/тега и не отправка на сервер. Из-за разного Windows-владельца песочницы Git-операции выполнялись в контексте владельца клона; глобальный safe.directory и Git config не менялись.

После подтверждения пользователя предполагается следующий порядок **из подготовленного клона**:

```powershell
git fetch origin
git diff --cached --check
git diff --cached --stat
git diff --cached
```

Сначала сравнить свежий origin/main с зафиксированной базой. Если main изменился, остановить публикацию, безопасно перенести подготовленные изменения на свежую базу, повторить аудит и тесты и представить обновлённый diff. Не использовать reset --hard, автоматический checkout --ours/theirs или force.

При неизменной проверенной базе и подтверждённом наборе:

```powershell
git commit -m "feat(T15): prepare SmartRecruit AI final educational handoff"
git push -u origin feature/T15-final-handoff
```

Затем открыть PR `feature/T15-final-handoff → main` с T-ID, целью, составом изменений, проверками и ограничениями. Это также ожидает подтверждения, на текущем этапе PR не создавался. Проверка коллегой и merge выполняются отдельно по CONTRIBUTING. **Не выполнены** commit, push, release, tag, force push, удаление веток, изменение remote refs и перезапись файлов GitHub. Обновления main будут возможны только после согласованного PR; никакие рабочие файлы ПК не добавляются в этот коммит автоматически.

## Что требует подтверждения и что остаётся

На согласование передаётся подготовленный index и полный diff. Публиковать его можно только после подтверждения пользователя. Git-автор должен быть настроен владельцем; существующий Git config не менялся. Пароль на новой машине задаётся пользователем при setup. cloudflared и модель загружаются отдельно из официальных источников. Проверка другого сетевого подключения/университетской демонстрации и независимое ревью не заменяются текущими автотестами.

## Полный список файлов будущего дерева

```text
.gitignore
CONTRIBUTING.md
README.md
TASK15_PUBLICATION_REPORT.md
docs/KANBAN_S9_RULES.md
docs/README_BEFORE_T15.md
docs/S10_ACCEPTANCE_AND_DECISIONS.md
docs/history/BACKEND_README_BEFORE_T15.md
scripts/check_publication.py
scripts/verify_clean_install.py
smartrecruit-backend/.gitignore
smartrecruit-backend/AI_QUALITY_REPORT.md
smartrecruit-backend/README.md
smartrecruit-backend/STAGE1_REPORT.md
smartrecruit-backend/STAGE2_REPORT.md
smartrecruit-backend/STAGE3_CLOUDFLARE_REPORT.md
smartrecruit-backend/T1205_REPORT.md
smartrecruit-backend/T1206_PRIVACY_AND_POC.md
smartrecruit-backend/ai_workflow.py
smartrecruit-backend/app.py
smartrecruit-backend/backup.py
smartrecruit-backend/public_launcher.py
smartrecruit-backend/public_security.py
smartrecruit-backend/quality_cases.py
smartrecruit-backend/requirements-lock.txt
smartrecruit-backend/requirements.txt
smartrecruit-backend/resume_quality.py
smartrecruit-backend/run.py
smartrecruit-backend/scoring.py
smartrecruit-backend/server.py
smartrecruit-backend/setup.py
smartrecruit-backend/storage.py
smartrecruit-backend/t1206_checks.py
smartrecruit-backend/test_app.py
smartrecruit-backend/test_public.py
smartrecruit-backend/test_public_launcher.py
smartrecruit-backend/test_quality.py
smartrecruit-backend/test_quality_flow.py
smartrecruit-backend/test_stage1.py
smartrecruit-backend/test_stage2.py
smartrecruit-backend/verify_live.py
smartrecruit-backend/verify_public_remote.py
smartrecruit-backend/verify_quality_real.py
smartrecruit-backend/verify_scoring.py
smartrecruit-backend/verify_stage1_live.py
smartrecruit-backend/verify_stage2_live.py
smartrecruit-backend/verify_stage3_local.py
smartrecruit-backend/verify_stage3_preservation.py
smartrecruit-backend/verify_stage3_scoring.py
start-local.ps1
start-public.ps1
stop-public.ps1
web/app.js
web/index.html
web/scoring.js
web/style.css
```
