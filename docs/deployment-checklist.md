# NorthStar production deployment checklist

NorthStar currently runs as a local development stack (`docker/docker-compose.yml`). Before deploying it anywhere with real athlete data, every item below must be changed or verified. Each item points to the exact file and setting involved.

---

## 1. Open ports and exposed services

- [ ] **Do not publish PostgreSQL port `5432` to the host or internet.**
  - File: `docker/docker-compose.yml` (`services.db.ports`: `"5432:5432"`).
  - Change: Remove the `ports` mapping so only containers on the internal Docker network can reach `db`.
- [ ] **Do not publish Ollama port `11434` externally.**
  - File: `docker/docker-compose.yml` (`services.ollama.ports`: `"11434:11434"`).
  - Change: Remove the `ports` mapping so only the `api` container can reach `OLLAMA_URL`.
- [ ] **Put `api` (`8000`) and `web` (`3000`) behind a TLS reverse proxy.**
  - Files: `docker/docker-compose.yml` (`services.api.ports`: `"8000:8000"`, `services.web.ports`: `"3000:3000"`), `apps/api/Dockerfile` (line 32: `EXPOSE 8000`).
  - Change: Bind containers to localhost or an internal network only, and terminate HTTPS at a reverse proxy (for example Nginx or Caddy).
- [ ] **Limit the size of a request body at the reverse proxy.**
  - Files: the reverse proxy's configuration; `docs/threat-model.md` ("Hardening request input", finding 3).
  - Why: the API has no overall limit on a request body. Its own fields are capped (a search query at 300 characters, a CSV import at 1,000,000 characters), but a body is read in full before those caps are checked, so a very large request still costs memory and time.
  - Change: Set a body-size limit above the largest legitimate request, which is a bulk CSV import (`POST /players/import` or `POST /results/import`, 1,000,000 characters). Measured with Arabic names, that body is about 1.4 MB as the web app sends it and about 2.7 MB from a client that escapes non-ASCII text; a file of nothing but Arabic letters, escaped, could reach about 6 MB. So `8m` leaves room: in nginx, `client_max_body_size 8m;` (in Caddy, `request_body { max_size 8MB }`). A larger body is then refused at the proxy with `413` and never reaches the API.
- [ ] **Answer only for NorthStar's own host name at the reverse proxy.**
  - Files: the reverse proxy's configuration; `docs/threat-model.md` ("Dependency and image scanning", `starlette-via-fastapi`).
  - Why: the API's redirect for a missing or extra trailing slash (for example `GET /players/` to `/players`) builds its `Location` from the request's `Host` header. Checked on a local copy: a request sent with `Host: evil.example` was redirected to `http://evil.example/players`. A browser only sends its own host, so this matters if a shared cache in front of the API stores such a redirect and serves it to others.
  - Change: Name the real host on the site that proxies to the API, and refuse every other host. In nginx, set `server_name` to the real host on that server block, and add a default server that closes the connection for any other host: `server { listen 443 ssl default_server; ssl_reject_handshake on; }` (for plain HTTP, `listen 80 default_server; return 444;`). In Caddy, use the real host as the site address rather than `:443` or `:80`, which accepts any host. Then the API only ever sees its own host in `Host`.
- [ ] **Remove local source bind-mounts and dev reload flags.**
  - Files: `docker/docker-compose.yml` (`services.api.volumes`: `../apps/api:/app`, `services.web.volumes`: `../apps/web:/app`), `apps/api/Dockerfile` (line 35: `CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]`).
  - Change: Remove `--reload` in production and run from immutable built images without host source mounts. Build `apps/web` for production (`next build` and `next start`) instead of running a dev server.

---

## 2. Default passwords and secrets

- [ ] **Replace hard-coded PostgreSQL credentials (`northstar:northstar`).**
  - Files: `docker/docker-compose.yml` (`services.db.environment`: `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`; `services.api.environment.DATABASE_URL`; `services.seed.environment.DATABASE_URL`), `.env.example` (`DATABASE_URL`), `apps/api/app/config.py` (`Settings.database_url`).
  - Change: Use a strong random database password injected via environment variables or a secret manager, never committed to Git.
- [ ] **Set a strong `JWT_SECRET` (at least 32 random characters).**
  - Files: `apps/api/app/config.py` (`DEVELOPMENT_JWT_SECRET`, `Settings.jwt_secret`, `Settings._refuse_the_development_secret`), `.env.example` (`JWT_SECRET`).
  - Change: Generate a secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Outside `ENVIRONMENT=development`, the API refuses to start if `JWT_SECRET` is missing, shorter than 32 characters, or equal to `DEVELOPMENT_JWT_SECRET`.
- [ ] **Never seed synthetic demo accounts (`northstar-demo`) in production.**
  - Files: `apps/api/app/security.py` (`DEMO_PASSWORD`), `CLAUDE.md` ("Decisions already made").
  - Change: Create real staff/admin accounts with unique strong passwords; never run the synthetic account seeder against a real database.
- [ ] **Protect `FOOTYSTATS_API_KEY` outside Git and container images.**
  - Files: `.env.example` (`FOOTYSTATS_API_KEY`), `data/pipelines/footystats/fetch.py` (`key_from_env`), `data/pipelines/footystats/client.py` (`Client.redact`).
  - Change: Inject `FOOTYSTATS_API_KEY` only on the host or secret store running ingestion jobs. Never bake it into Docker images or commit `.env`.

---

## 3. Development-only routes, flags, and seeders

- [ ] **Set `ENVIRONMENT` to `production` (anything other than `development`).**
  - Files: `docker/docker-compose.yml` (`services.api.environment.ENVIRONMENT`: `development`), `apps/api/app/config.py` (`Settings.environment`).
  - Effect: Enables `Secure` cookies and activates the `JWT_SECRET` startup guard.
- [ ] **Disable or remove the `/dev/identities` endpoint.**
  - Files: `apps/api/app/routers/dev.py` (`@router.get("/identities")`), `apps/api/app/main.py` (line 80: `app.include_router(dev.router)`).
  - Current behavior: Returns `404` when `environment != "development"`. For defense in depth, remove `app.include_router(dev.router)` or exclude it from production builds.
- [ ] **Disable interactive OpenAPI/Swagger UI if the API is internet-facing.**
  - Files: `apps/api/app/main.py` (line 52: `FastAPI(title=settings.app_name, lifespan=lifespan)`, line 86: `root()` returning `{"docs": "/docs"}`).
  - Change: Set `docs_url=None, redoc_url=None, openapi_url=None` when `environment != "development"` if API docs should not be public.
- [ ] **Disable and remove the one-shot `seed` service.**
  - Files: `docker/docker-compose.yml` (`services.seed`), `docker/seed.Dockerfile`.
  - Change: Do not include the `seed` container in production compose/orchestration manifests.

---

## 4. Cookie, session, CORS, and Origin settings

- [ ] **Serve over HTTPS so `Secure` session cookies work.**
  - Files: `apps/api/app/routers/auth.py` (`login`, `logout` setting `SESSION_COOKIE` with `httponly=True`, `samesite="lax"`, `secure=settings.session_cookie_secure`), `apps/api/app/config.py` (`Settings.cookie_secure`, `Settings.session_cookie_secure`).
  - Change: Ensure `COOKIE_SECURE` is not overridden to `false` in production, and serve both `web` and `api` over HTTPS.
- [ ] **Set `CORS_ORIGINS` and `NEXT_PUBLIC_API_URL` to exact production HTTPS origins.**
  - Files: `apps/api/app/config.py` (`Settings.cors_origins`), `apps/api/app/main.py` (`CORSMiddleware` with `allow_credentials=True`), `apps/api/app/deps.py` (`check_origin`), `docker/docker-compose.yml` (`CORS_ORIGINS`, `NEXT_PUBLIC_API_URL`), `.env.example` (`NEXT_PUBLIC_API_URL`), `apps/web/lib/api.ts` (`credentials: "include"`).
  - Change: Replace `http://localhost:3000` and `http://localhost:8000` with the exact production URLs. Note that `check_origin` relies on `CORS_ORIGINS` to block cross-site state-changing requests.
- [ ] **Review `SESSION_HOURS` and stateless token revocation limits.**
  - Files: `apps/api/app/config.py` (`Settings.session_hours`: `8`), `apps/api/app/security.py` (`issue_token`), `.env.example` (`SESSION_HOURS`).
  - Note: Tokens cannot be revoked individually before expiry unless the account is deactivated (`User.is_active = false`). Keep `SESSION_HOURS` short.

---

## 5. Database, audit, and operational hardening

- [ ] **Enforce append-only `audit_log` and `flag_event` at the PostgreSQL level.**
  - Files: `apps/api/app/models/audit_log.py` (line 6 `TODO`), `docs/schema.md` (line 429 `TODO`).
  - Change: Add a PostgreSQL `BEFORE UPDATE OR DELETE` trigger (or `REVOKE UPDATE, DELETE ON audit_log, flag_event` from the application DB user) so neither app bugs nor compromised app credentials can alter audit history.
- [ ] **Add per-IP rate limiting on sign-in, and rate limiting on submissions, at the reverse proxy.**
  - Files: `apps/api/app/rate_limit.py`, `apps/api/app/routers/submissions.py`, `docs/threat-model.md` ("Known gaps").
  - Built: the per-email sign-in limit is in the API (`apps/api/app/rate_limit.py`: 5 failures in 5 minutes lock the email for 60 seconds, answered 429 and audited).
  - Change: Add the per-IP sign-in limit and a limit on `POST /submissions` at the reverse proxy before public exposure. The API cannot count by IP itself until uvicorn runs behind a trusted proxy (`--proxy-headers --forwarded-allow-ips=<proxy>`); without it every request has the Docker gateway's address, as `app/rate_limit.py` explains. The per-email counts are in memory, so they reset on restart and are not shared between workers.
- [ ] **Configure encrypted, automated PostgreSQL backups and keep real data out of Git.**
  - Files: `docker/docker-compose.yml` (`volumes.pgdata`), `data/pipelines/footystats/fetch.py` (`check_outside_repo`).
  - Change: Replace the single local `pgdata` volume with managed or encrypted backup storage, and keep any FootyStats cache or database dump outside the repository.
- [ ] **Confirm Next.js production build and security headers.**
  - File: `apps/web/next.config.mjs`.
  - Change: Add HTTP security headers (such as `Content-Security-Policy`, `X-Content-Type-Options`, and `Referrer-Policy`) at the reverse proxy or in `next.config.mjs`.
