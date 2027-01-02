# Cloud Infrastructure & Deployment (Google Cloud Platform)

Документация по критерию **Cloud** (этап 4 дипломного проекта **FactMap Scholar** — веб-сервис автоматического извлечения и верификации фактов из научных публикаций на основе NLI-моделей).

- **Студент:** Коноплич Богдан (Bahdan Kanoplich)
- **Руководитель:** Липчанский Максим, к.т.н., доцент кафедры «Компьютерная инженерия и программирование» НТУ «ХПИ»
- **Облачный провайдер:** Google Cloud Platform (GCP), регион `europe-west1` (Бельгия, Tier 1)
- **Репозиторий:** https://github.com/Turbobodik/diploma

## 1. Публичные ссылки на развёрнутое приложение

- **Веб-приложение (Frontend SPA):** https://factmap-web-1005533418141.europe-west1.run.app
- **REST API (Backend):** https://factmap-api-1005533418141.europe-west1.run.app
- **Swagger UI (OpenAPI 3.1):** https://factmap-api-1005533418141.europe-west1.run.app/docs
- **ReDoc:** https://factmap-api-1005533418141.europe-west1.run.app/redoc
- **Health check (активная конфигурация и ML-модель):** https://factmap-api-1005533418141.europe-west1.run.app/health
- **Prometheus metrics:** https://factmap-api-1005533418141.europe-west1.run.app/metrics

---

## 2. Таблица соответствия: заявлено в критерии → где реализовано → как проверить

| Заявлено в критерии / требованиях экспертизы | Где реализовано | Как проверить |
|---|---|---|
| **Контейнеризация приложения (Docker)** | [backend/Dockerfile](../../backend/Dockerfile) (Python 3.12, non-root `uid 10001`, `HEALTHCHECK`, опциональная предзагрузка весов ML), [frontend/Dockerfile](../../frontend/Dockerfile) (multi-stage Node 22 + Nginx 1.27), [frontend/nginx.cloudrun.conf](../../frontend/nginx.cloudrun.conf), [docker-compose.yml](../../docker-compose.yml) | Локально: `docker compose up --build` → открыть `http://localhost:8080` и `http://localhost:8000/health`. В CI: job `docker` в [.github/workflows/ci.yml](../../.github/workflows/ci.yml) |
| **Развёртывание в облачной инфраструктуре (GCP)** | Два управляемых контейнерных сервиса **Cloud Run** (`factmap-web` и `factmap-api`) в регионе `europe-west1`, сценарий развёртывания [infra/gcp/deploy.sh](../../infra/gcp/deploy.sh), сборки [infra/gcp/cloudbuild.backend.yaml](../../infra/gcp/cloudbuild.backend.yaml) и [infra/gcp/cloudbuild.frontend.yaml](../../infra/gcp/cloudbuild.frontend.yaml) | Открыть публичный URL фронтенда в браузере, выполнить `curl -fsS <API_URL>/health` (ожидается `200 OK`, `"status": "ok"`, `"ml_backend": "transformers"`), запустить демо-анализ или загрузить PDF/TXT |
| **Управляемые облачные сервисы** | **Cloud SQL for PostgreSQL 16** (`factmap-pg`, 3NF-схема [backend/ddl/001_init.sql](../../backend/ddl/001_init.sql)), **Cloud Run** (serverless-контейнеры), **Secret Manager**, **Artifact Registry**, **Cloud Build** | Зарегистрироваться в веб-приложении, создать проект, загрузить документ и перезагрузить страницу — данные сохраняются в управляемой БД Cloud SQL; в `/health` отображается активная конфигурация сервиса |
| **Секреты в облачном хранилище секретов, не в коде** | `factmap-database-url` и `factmap-jwt-secret` в **Google Cloud Secret Manager**, монтируются в Cloud Run через `--set-secrets` ([infra/gcp/deploy.sh](../../infra/gcp/deploy.sh)); чтение из env в [backend/app/core/config.py](../../backend/app/core/config.py); в репозитории только шаблоны [backend/.env.example](../../backend/.env.example) и [frontend/.env.example](../../frontend/.env.example) | Проверить историю Git (`git log --all -- "*.env" "*.pem" "*.key"` — пусто); в GCP Console / CLI: `gcloud secrets list` и `gcloud run services describe factmap-api --region=europe-west1` (секреты подключены через `secretKeyRef`, не plain env) |
| **Настройки сети: firewall / ingress, открытые порты** | Cloud Run Edge HTTPS (443) + внутренние порты `8080`/`8000`; у Cloud SQL `Authorized Networks` пуст (внешний TCP `5432` полностью закрыт), подключение только через IAM-авторизованный **Cloud SQL Auth Proxy** (`/cloudsql/...`); строгий `CORS_ORIGINS` и rate limiting в [backend/app/main.py](../../backend/app/main.py) | `curl -I <API_URL>/health` (HTTPS 443, TLS); `gcloud sql instances describe factmap-pg --format="value(settings.ipConfiguration.authorizedNetworks)"` (пустой вывод — внешний доступ к `5432` закрыт); проверка CORS-заголовка `Access-Control-Allow-Origin` |
| **CI/CD пайплайн и масштабируемость** | CI: [.github/workflows/ci.yml](../../.github/workflows/ci.yml) (Ruff, Pytest ≥ 80% coverage, `pip-audit`, Redocly OpenAPI lint, ESLint, Vitest, Playwright E2E, Docker build). CD: [.github/workflows/deploy-gcp.yml](../../.github/workflows/deploy-gcp.yml) (деплой в Cloud Run). Масштабирование Cloud Run: `--min-instances=0 --max-instances=2` | Вкладка GitHub Actions в репозитории (зелёные запуски `FactMap Scholar CI`); в конфигурации Cloud Run: автоскейлинг от 0 до 2 реплик (`maxScale: 2`), zero-downtime обновления ревизий |
| **Пошаговое воспроизведение и очистка платных ресурсов** | Пошаговая инструкция ниже + [infra/gcp/deploy.sh](../../infra/gcp/deploy.sh) + [infra/gcp/artifact-cleanup-policy.json](../../infra/gcp/artifact-cleanup-policy.json) + [infra/gcp/teardown.sh](../../infra/gcp/teardown.sh) | Выполнить разделы 6 и 7 данного документа; после 23 декабря запустить `bash infra/gcp/teardown.sh` и убедиться, что `gcloud run services list`, `gcloud sql instances list` и `gcloud artifacts repositories list` пусты |

---

## 3. Облачная архитектура и список развёрнутых ресурсов

### Архитектурная схема (GCP, регион `europe-west1`)

```mermaid
flowchart LR
  User(["Пользователь / Эксперт\n(Browser / cURL)"])
  GH["GitHub Actions\n(CI/CD: ci.yml + deploy-gcp.yml)"]

  subgraph GCP["Google Cloud Platform — регион europe-west1 (Tier 1)"]
    GFE["Google Front End\nManaged TLS 1.3 (HTTPS 443)"]
    Web["Cloud Run: factmap-web\nNginx 1.27 + React SPA\n(порт 8080, 1 vCPU / 256 MiB, 0..2)"]
    Api["Cloud Run: factmap-api\nFastAPI + Multilingual NLI/Embeddings\n(порт 8000, 2 vCPU / 4 GiB, 0..2)"]
    SA["IAM Service Account\nfactmap-api-sa\n(cloudsql.client + secretAccessor)"]
    SM["Secret Manager\nfactmap-database-url\nfactmap-jwt-secret"]
    Proxy["Cloud SQL Auth Proxy\nUnix socket /cloudsql/..."]
    SQL[("Cloud SQL for PostgreSQL 16\nfactmap-pg / БД factmap\nВнешний TCP 5432 ЗАКРЫТ")]
    AR["Artifact Registry\nfactmap-scholar (Docker)\nCleanup: keep latest 2"]
    CB["Cloud Build\nСборка образов"]
  end

  User -- "HTTPS :443" --> GFE
  GFE --> Web
  GFE --> Api
  Web -. "REST API + Bearer JWT\n(CORS allowlist)" .-> GFE
  Api -- "IAM auth" --> SA
  SA -- "Read secrets at startup" --> SM
  Api -- "Unix socket (mTLS)" --> Proxy
  Proxy --> SQL
  GH -- "Build & Deploy" --> CB
  CB -- "Push image" --> AR
  AR -- "Pull image" --> Web
  AR -- "Pull image" --> Api
```

### Список всех развёрнутых ресурсов GCP

| Ресурс | Сервис GCP | Регион | Конфигурация / тариф | Назначение |
|---|---|---|---|---|
| `factmap-web` | Cloud Run (Managed) | `europe-west1` | `1 vCPU`, `256 MiB RAM`, `min=0`, `max=2`, порт `8080` — **Always Free Tier** | Раздача production-сборки SPA (React 19 + TypeScript + Vite) через Nginx с SPA fallback и `/livez` |
| `factmap-api` | Cloud Run (Managed) | `europe-west1` | `2 vCPU`, `4 GiB RAM`, `--no-cpu-throttling`, `min=0`, `max=2`, порт `8000` — **Always Free Tier** | FastAPI REST API + реальный мультиязычный ML-пайплайн (`paraphrase-multilingual-MiniLM-L12-v2` + `mDeBERTa-v3-base-mnli-xnli`) |
| `factmap-pg` | Cloud SQL for PostgreSQL 16 | `europe-west1` | **30-day Free Trial Instance** (\$0, авто-приостановка без списания), БД `factmap`, пользователь `factmap` | Управляемая реляционная БД для пользователей, проектов, документов, фрагментов, векторов, утверждений и рёбер графа |
| `factmap-database-url`, `factmap-jwt-secret` | Secret Manager | Global (automatic replication) | 2 активные версии из 6 бесплатных — **Always Free Tier** | Хранение строки подключения к Cloud SQL и секрета подписи JWT |
| `factmap-scholar` | Artifact Registry (Docker) | `europe-west1` | Cleanup Policy: хранить только 2 последние версии каждого образа ([artifact-cleanup-policy.json](../../infra/gcp/artifact-cleanup-policy.json)) | Хранение контейнерных образов `factmap-api` и `factmap-web` |
| `factmap-api-sa` | IAM Service Account | Project-wide | Роли: `roles/cloudsql.client`, `roles/secretmanager.secretAccessor` | Идентичность контейнера `factmap-api` по принципу минимальных привилегий |
| Cloud Build | Cloud Build | Global | Дефолтный worker (`2,500` бесплатных минут/мес — **Free Tier**) | Сборка Docker-образов и загрузка в Artifact Registry |
| GitHub Actions | GitHub Actions | GitHub-hosted | Бесплатно для публичного репозитория | CI-проверки ([ci.yml](../../.github/workflows/ci.yml)) и CD-деплой ([deploy-gcp.yml](../../.github/workflows/deploy-gcp.yml)) |

---

## 4. Управление секретами и IAM

1. **Никаких секретов в коде и истории Git:**
   - Файлы `.env`, приватные ключи и пароли исключены через [`.gitignore`](../../.gitignore). В репозитории хранятся только шаблоны [`backend/.env.example`](../../backend/.env.example) и [`frontend/.env.example`](../../frontend/.env.example).
2. **Google Cloud Secret Manager:**
   - `factmap-jwt-secret` — случайный 48-байтный криптостойкий ключ (`openssl rand -base64 48`), сгенерированный при деплое.
   - `factmap-database-url` — строка подключения вида `postgresql+psycopg://factmap:<GENERATED_HEX_PASSWORD>@/factmap?host=/cloudsql/<PROJECT_ID>:europe-west1:factmap-pg`.
   - Секреты подключаются в Cloud Run декларативно через `--set-secrets` и не отображаются в открытом виде в `envVars` или репозитории.
   - При повторных деплоях скрипт [`infra/gcp/deploy.sh`](../../infra/gcp/deploy.sh) не пересоздаёт существующие секреты, сохраняя ровно **2 активные версии** (в пределах бесплатного лимита 6 версий).
3. **Принцип минимальных привилегий (Least Privilege IAM):**
   - `factmap-api` запускается не под дефолтным Compute Engine SA (`Editor`), а под выделенным сервисным аккаунтом `factmap-api-sa` ровно с двумя ролями:
     - `roles/cloudsql.client` (подключение к Cloud SQL через Auth Proxy),
     - `roles/secretmanager.secretAccessor` (чтение секретов при старте ревизии).
   - Контейнер `factmap-api` внутри работает от непривилегированного пользователя `appuser` (`uid 10001`).

---

## 5. Настройки сети, firewall / ingress и открытые порты

| Уровень / Компонент | Порт / Протокол | Доступность | Правило безопасности / Firewall |
|---|---|---|---|
| **Google Front End → `factmap-web`** | `443/TCP` (HTTPS) | Публичный (`ingress: all`) | Управляемый TLS-сертификат Google; HTTP `80` автоматически редиректится на HTTPS `443` |
| **Google Front End → `factmap-api`** | `443/TCP` (HTTPS) | Публичный (`ingress: all`) | Управляемый TLS 1.2/1.3; L7-защита: строгий `CORS_ORIGINS` (только URL `factmap-web`), rate limiting `60 req/min` на IP/пользователя |
| **Контейнер `factmap-web` (Nginx)** | `8080/TCP` (HTTP) | Только внутренний контур Cloud Run | Напрямую из интернета порт `8080` недоступен; Nginx добавляет `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy` |
| **Контейнер `factmap-api` (Uvicorn)** | `8000/TCP` (HTTP) | Только внутренний контур Cloud Run | Напрямую из интернета порт `8000` недоступен; принимает трафик только от Google Front End |
| **Cloud SQL `factmap-pg` (PostgreSQL 16)** | `5432/TCP` | **ЗАКРЫТ из интернета** | В Cloud SQL Networking **Authorized Networks = пусто (0 правил)** — внешние TCP-подключения к `5432` отклоняются на уровне firewall GCP |
| **`factmap-api` → Cloud SQL `factmap-pg`** | Unix socket `/cloudsql/...` | Приватный канал с mTLS + IAM | Встроенный Cloud SQL Auth Proxy в Cloud Run шифрует трафик и проверяет IAM-роль `roles/cloudsql.client` сервисного аккаунта `factmap-api-sa` |

> Для локального запуска через [`docker-compose.yml`](../../docker-compose.yml) создаётся изолированная bridge-сеть Docker, наружу проброшены только `8080:80` (Nginx), `8000:8000` (API) и `5433:5432` (PostgreSQL dev).

---

## 6. Пошаговая инструкция развёртывания с нуля

Инструкция рассчитана на **Google Cloud Shell** (встроенный терминал в браузере GCP Console — локальная установка Docker или `gcloud` не требуется).

### Шаг 1. Подготовка проекта GCP (2 минуты)

1. Откройте [Google Cloud Console](https://console.cloud.google.com/) и создайте новый проект (например, `factmap-scholar-pg`).
2. Привяжите Billing Account (Free Trial \$300 / Free Tier). Рекомендуется сразу создать Budget Alert на \$1 в разделе **Billing → Budgets & alerts**.

### Шаг 2. Создание управляемой БД Cloud SQL (30-day Free Trial, \$0)

1. Перейдите в **SQL → Get Started** и нажмите **Create free instance** (*Experience Cloud SQL at no cost for 30 days*).
2. Укажите параметры:
   - **Database engine:** PostgreSQL 16
   - **Instance ID:** `factmap-pg`
   - **Region:** `europe-west1` (Belgium, Tier 1)
   - **Password:** задайте надёжный пароль для администратора `postgres` (приложение будет работать под отдельным пользователем `factmap`, которого создаст скрипт).
3. В секции **Connections → Networking** оставьте **Authorized networks** пустым (чтобы порт `5432` был полностью закрыт из интернета).
4. Нажмите **Create free instance** и дождитесь статуса **RUNNABLE** (~3–5 минут).

### Шаг 3. Развёртывание через `infra/gcp/deploy.sh`

Откройте **Cloud Shell** (иконка `>_` в правом верхнем углу GCP Console) и выполните:

```bash
git clone https://github.com/Turbobodik/diploma.git
cd diploma
```

Запустите скрипт развёртывания (по умолчанию собирает образ с **реальными мультиязычными ML-моделями** `paraphrase-multilingual-MiniLM-L12-v2` + `mDeBERTa-v3-base-mnli-xnli`, работает на русском и английском):

```bash
PROJECT_ID="factmap-scholar-pg" REGION="europe-west1" bash infra/gcp/deploy.sh
```

> **Быстрый smoke-деплой (опционально, ~2 мин):** если нужно сначала проверить инфраструктуру без сборки PyTorch/весов, запустите `PROJECT_ID="factmap-scholar-pg" ML_MODE=stub bash infra/gcp/deploy.sh`, а затем переключитесь на реальные модели повторным запуском без `ML_MODE=stub` — URL сервисов останутся прежними.

Что автоматически выполняет [`infra/gcp/deploy.sh`](../../infra/gcp/deploy.sh):
1. Включает необходимые GCP API (`run`, `sqladmin`, `secretmanager`, `artifactregistry`, `cloudbuild`, `iam`).
2. Проверяет, что `factmap-pg` запущен и не имеет открытых внешних Authorized Networks; создаёт БД `factmap`.
3. Создаёт сервисный аккаунт `factmap-api-sa` с ролями `roles/cloudsql.client` и `roles/secretmanager.secretAccessor` (а также минимальные роли сборки для Cloud Build worker SA).
4. Генерирует пароль пользователя `factmap` и ключ JWT, сохраняет `factmap-database-url` и `factmap-jwt-secret` в **Secret Manager**.
5. Создаёт Docker-репозиторий `factmap-scholar` в **Artifact Registry** и применяет Cleanup Policy (`keep latest 2`).
6. Собирает бэкенд-образ в **Cloud Build** (с предзагрузкой весов HuggingFace в `/app/.cache/huggingface`) и деплоит `factmap-api` в **Cloud Run** (`2 vCPU / 4 GiB RAM`, `--no-cpu-throttling`, `min=0`, `max=2`, Cloud SQL Auth Proxy, Secret Manager). При первом старте [`backend/app/db.py`](../../backend/app/db.py) автоматически применяет DDL [`backend/ddl/001_init.sql`](../../backend/ddl/001_init.sql).
7. Собирает фронтенд-образ (`NGINX_CONF=nginx.cloudrun.conf`, `VITE_API_BASE_URL=<API_URL>`) и деплоит `factmap-web` в **Cloud Run** (`1 vCPU / 256 MiB RAM`, порт `8080`).
8. Ограничивает `CORS_ORIGINS` на `factmap-api` адресами `factmap-web` и выполняет live health checks.

### Шаг 4. Проверка развёрнутого окружения

```bash
# 1. Проверка API и активной ML-конфигурации
curl -fsS "https://factmap-api-1005533418141.europe-west1.run.app/health"

# 2. Проверка фронтенда (ожидается HTTP 200)
curl -fsS -I "https://factmap-web-1005533418141.europe-west1.run.app/"

# 3. Проверка отсутствия открытых внешних IP на Cloud SQL (вывод должен быть пустым)
gcloud sql instances describe factmap-pg \
  --project="factmap-scholar-pg" \
  --format="value(settings.ipConfiguration.authorizedNetworks)"

# 4. Проверка секретов в Secret Manager
gcloud secrets list --project="factmap-scholar-pg"
```

Затем откройте https://factmap-web-1005533418141.europe-west1.run.app в браузере → нажмите **Демо-проект (КиберЛенинка)** или зарегистрируйтесь и загрузите свои PDF/TXT статьи → убедитесь, что граф доказательств (`entailment` / `contradiction`) строится реальной мультиязычной NLI-моделью.

### Шаг 5. Настройка автоматического CD из GitHub Actions (опционально)

Workflow [`.github/workflows/deploy-gcp.yml`](../../.github/workflows/deploy-gcp.yml) автоматически пересобирает и выкатывает обновления в Cloud Run при пуше в `main` (или вручную через **Actions → Run workflow**):

1. В GitHub → **Settings → Secrets and variables → Actions → Variables** задайте:
   - `GCP_PROJECT_ID` = `factmap-scholar-pg`
   - `GCP_REGION` = `europe-west1`
   - `GCP_SQL_INSTANCE` = `factmap-pg`
   - `GCP_ML_MODE` = `transformers`
   - `GCP_DEPLOY_ENABLED` = `true`
2. В **Secrets** добавьте учётные данные деплой-аккаунта через Workload Identity Federation (`GCP_WIF_PROVIDER` + `GCP_WIF_SERVICE_ACCOUNT`) или JSON-ключ выделенного deployer SA (`GCP_SA_KEY`).

---

## 7. Контроль затрат и удаление ресурсов после проверки

### Ожидаемая стоимость за период проверки (2–23 декабря): **\$0**

- **Cloud Run (`factmap-api`, `factmap-web`):** `min-instances=0` (scale-to-zero), регион `europe-west1` (Tier 1) — укладывается в ежемесячный Always Free лимит (2M запросов, 240K vCPU-s, 450K GiB-s).
- **Cloud SQL (`factmap-pg`):** 30-day Free Trial (\$0; через 30 дней автоматически приостанавливается без списания).
- **Secret Manager:** 2 активные версии из 6 бесплатных (\$0).
- **Cloud Build:** 2,500 бесплатных минут/мес на стандартном воркере (\$0).
- **Artifact Registry:** политика очистки [`artifact-cleanup-policy.json`](../../infra/gcp/artifact-cleanup-policy.json) автоматически удаляет старые образы (хранит не более 2 версий); возможный остаток сверх 0.5 GB для полного ML-образа (~1.5 GB) стоит ~\$0.15/мес и полностью покрывается \$300 Free Trial кредитом.

### План очистки после завершения экспертизы (после 23 декабря)

Запустите в Cloud Shell скрипт полной очистки [`infra/gcp/teardown.sh`](../../infra/gcp/teardown.sh):

```bash
PROJECT_ID="factmap-scholar-pg" REGION="europe-west1" bash infra/gcp/teardown.sh
```

Скрипт удалит оба сервиса Cloud Run, инстанс Cloud SQL, секреты Secret Manager, репозиторий Artifact Registry и сервисный аккаунт `factmap-api-sa`.

После этого убедитесь, что платных ресурсов не осталось:

```bash
gcloud run services list --project="factmap-scholar-pg"
gcloud sql instances list --project="factmap-scholar-pg"
gcloud artifacts repositories list --project="factmap-scholar-pg"
gcloud secrets list --project="factmap-scholar-pg"
```

Либо удалите проект целиком (`gcloud projects delete factmap-scholar-pg`) для 100% гарантии нулевых списаний.
