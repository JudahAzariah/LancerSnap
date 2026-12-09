# LancerSnap — Development Setup

How to run the LancerSnap mobile app and backend locally.

## Repository layout

| Path | Contents |
| :--- | :--- |
| `mobile/` | React Native + Expo mobile application (TypeScript) |
| `backend/` | FastAPI backend API (Python) |
| `supabase/` | Database migrations (SQL) and their tests |
| `docs/` | SDD, Implementation Plan, and this guide |

## Prerequisites

- **Node.js 22.13 or newer** (required by the Expo SDK used in `mobile/`) and npm
  - On Windows, the Node 22 installer adds `npm.ps1`. If PowerShell says
    running scripts is disabled, use `npm.cmd` / `npx.cmd` instead of
    `npm` / `npx`, or use Git Bash.
- **Python 3.12 or newer**
- Git

## Backend (`backend/`)

```bash
cd backend
python -m venv .venv
```

Activate the virtual environment:

```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Windows (Git Bash)
source .venv/Scripts/activate
# macOS / Linux
source .venv/bin/activate
```

Install dependencies and create your local environment file:

```bash
pip install -e ".[dev]"
cp .env.example .env
```

Run the API:

```bash
uvicorn app.main:app --reload --port 8000
```

Check it: <http://localhost:8000/health> should return `{"status":"ok"}`.
Interactive API docs (`/docs`) are **off by default** (LS-33), because a tunnel
makes the backend public. To use them locally, set `API_DOCS=true` in
`backend/.env` and restart; set it back to `false` before starting a tunnel.

Quality checks:

```bash
pytest
ruff check .
ruff format --check .
```

## Mobile app (`mobile/`)

```bash
cd mobile
npm install
cp .env.example .env
npm start
```

`npm start` launches the Expo dev server. From there:

- press `w` to open the app in a web browser, or
- scan the QR code with **Expo Go** on a phone, or
- press `a` for an Android emulator / `i` for an iOS simulator (macOS only).

The placeholder home screen shows whether the backend is reachable.

> On a physical phone, `localhost` is the phone itself. Set
> `EXPO_PUBLIC_API_URL` in `mobile/.env` to your computer's LAN address
> (for example `http://192.168.1.20:8000`) and start the backend with
> `--host 0.0.0.0`.

Quality checks:

```bash
npm test
npm run typecheck
npm run lint
```

### Testing on a phone with Expo Go (LS-28)

The phone must reach two servers on the computer: the Expo dev server
(Metro, port 8081) and the backend (port 8000). Install the latest
**Expo Go** from the App Store or Google Play (it must support Expo SDK 58).

Recent Expo Go versions need the **same Expo account** in Expo Go and on the
computer. Sign in once on the computer:

```bash
npx expo login
```

Then pick a network option.

#### Option A: same Wi-Fi (LAN)

Works on home networks; usually **not** on campus Wi-Fi.

1. Put the phone and the computer on the same Wi-Fi network.
2. Find the computer's Wi-Fi IP address (`ipconfig` on Windows) and set
   `EXPO_PUBLIC_API_URL=http://<that address>:8000` in `mobile/.env`.
3. Start the backend so other devices can reach it:
   `uvicorn app.main:app --reload --host 0.0.0.0 --port 8000`
4. Start the app with `npx expo start --lan` in `mobile/`.
5. On the phone, open `http://<that address>:8000/health` in the browser
   first. If it does not load, the firewall or the network is blocking the
   connection: use a phone hotspot (the computer joins the phone's hotspot,
   then repeat from step 2) or Option B.
6. Scan the QR code with the iPhone Camera or the Expo Go app (Android).

#### Option B: tunnels (any network, including CBU-LANCERS)

CBU-LANCERS blocks devices on the same Wi-Fi from reaching each other, so the
phone reaches both servers through public tunnels:

- **the backend through ngrok:** a free account gives one fixed address that
  never changes;
- **the app through Expo's own tunnel.**

Tested on an iPhone on 2026-12-05.

**One-time setup (each developer does this with their own account):**

1. Install the ngrok agent (Windows: `winget install --id Ngrok.Ngrok -e`),
   then update it. ngrok refuses agents older than 3.30
   (`ERR_NGROK_121`), and winget may install an older one:

   ```bash
   ngrok update
   ```

2. Create a free account at <https://dashboard.ngrok.com/signup>.
3. Copy **your** authtoken from the dashboard (Getting Started → Your
   Authtoken) and save it in ngrok's own config, never in the project. Paste
   the real token in place of the placeholder:

   ```bash
   ngrok config add-authtoken YOUR_TOKEN_HERE
   ```

   On Windows, if more than one `ngrok` is installed, run the winget one
   explicitly:
   `& "$env:LOCALAPPDATA\Microsoft\WinGet\Links\ngrok.exe" config add-authtoken …`.
4. Note your free dev domain (dashboard → Domains). It looks like
   `<three-words>.ngrok-free.dev` (or `.ngrok-free.app`).
5. Sign in to Expo on the computer, with the **same account** as Expo Go on
   the phone:

   ```bash
   npx expo login
   ```

**Each session:**

1. Start the backend as usual (port 8000).
2. Start the backend tunnel on your domain, and leave it running:

   ```bash
   ngrok http 8000 --url https://<your-domain>.ngrok-free.dev
   ```

   The dashboard suggests port 8080. The backend uses **8000**.
3. Check `https://<your-domain>.ngrok-free.dev/health` returns
   `{"status":"ok"}`. Then set this in `mobile/.env` (only needed once,
   because the domain never changes):

   ```
   EXPO_PUBLIC_API_URL=https://<your-domain>.ngrok-free.dev
   ```

4. Start the app through Expo's tunnel:

   ```bash
   npx expo start --tunnel --clear
   ```

5. On the phone, close Expo Go completely, then scan the QR code it prints
   with the Camera (iPhone) or Expo Go (Android), or open the `exps://…`
   address it shows.

**Troubleshooting:**

| Message | Cause and fix |
| :--- | :--- |
| `502 Bad gateway: No server is connected to handle the request` in Expo Go | An **old Expo link**. Every restart of `expo start --tunnel` makes a new address, and old ones (including Expo Go's "Recently opened" list) stop working. Scan the current QR code. |
| `ERR_NGROK_4018` (not authenticated) | No authtoken is saved for the ngrok you are running. Repeat setup step 3 with that same `ngrok`. |
| `ERR_NGROK_105` (does not look like an authtoken) | The saved token is wrong. A common cause is saving the `YOUR_TOKEN_HERE` placeholder. Save the real one. |
| `ERR_NGROK_121` (agent too old) | Run `ngrok update`. |
| `Couldn't create a signed tunnel URL`, or Expo Go says you are not signed in to Expo CLI | Run `npx expo login` with the same account as Expo Go. |
| The Expo tunnel crashes with `getaddrinfo ENOTFOUND …on.expo.app` | The Expo tunnel dropped (sleep or a network change). Restart `npx expo start --tunnel --clear` and use the new QR code. |

**Security notes:**

- While the tunnel runs, the backend is reachable from the internet.
  - Every endpoint except `/health` still requires a signed-in user. This was
    checked through the tunnel: unsigned and fake-token requests get 401.
  - The API docs (`/docs`, `/redoc`, `/openapi.json`) are off unless
    `API_DOCS=true` (LS-33), so they return 404 through the tunnel. Keep it
    off while tunnelling.
  - Stop the tunnel (Ctrl+C) when you finish testing.
- The ngrok authtoken stays in ngrok's own config file in your user profile.
  Never put it in `.env`, the repository, or chat.
- The free ngrok plan allows 1 GB and 20,000 requests a month, which is
  plenty for testing. ngrok shows a warning page to ordinary web browsers on
  free domains; the app's requests are not affected.

**Fallback without an account: a Cloudflare quick tunnel.** Install
`cloudflared` (Windows: `winget install --id Cloudflare.cloudflared -e`) and
run:

```bash
cloudflared tunnel --no-autoupdate --url http://localhost:8000
```

It prints a random `https://….trycloudflare.com` address. That address
changes on every restart, so update `mobile/.env` and restart Expo with
`--clear` each time. Quick tunnels have no uptime guarantee and are
rate-limited: on campus Wi-Fi they often fail with status 429 for long
periods (seen on 2026-12-03 and 2026-12-05), because many devices share one
public address.

`--host 0.0.0.0` (Option A) lets other devices on the network reach the
backend. All endpoints except `/health` still require a signed-in user.

## Supabase authentication

LancerSnap uses Supabase for sign-in. The mobile app signs the user in with
Supabase and sends the access token to the backend, which verifies it on every
protected request.

1. Create a project at <https://supabase.com> (or use the existing LancerSnap project).
2. In the Supabase dashboard, copy two **public** values:
   - **Project URL** (Project Settings → Data API), like `https://<project-ref>.supabase.co`
   - **Publishable key** (Project Settings → API Keys; older projects call it the `anon` key)
3. Put them in the local env files:

   | File | Variable | Value |
   | :--- | :--- | :--- |
   | `mobile/.env` | `EXPO_PUBLIC_SUPABASE_URL` | Project URL |
   | `mobile/.env` | `EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Publishable key |
   | `backend/.env` | `SUPABASE_URL` | Project URL |

4. Create a test account: Authentication → Users → **Add user**, with an email
   and password, and tick **Auto Confirm User**. There is no self-service
   sign-up in the app; accounts are created by an administrator.
5. Restart both dev servers so they pick up the new values, then sign in.

After signing in, the home screen shows "Server check: your session is
verified" when the backend has accepted the token.

Notes:

- The backend verifies tokens with the project's public signing keys, so it
  needs no Supabase secret. Only if your project still uses the legacy shared
  JWT secret, set `SUPABASE_JWT_SECRET` in `backend/.env` (never in `mobile/`).
- Do **not** put the Supabase secret / `service_role` key or the database
  password in `mobile/.env`.
- Production CBU single sign-on is an open decision (SDD OQ-07) and is not
  implemented.

## Environment variables and secrets

- Real values live only in local `.env` files, which are git-ignored.
- Only `.env.example` templates (names and safe defaults, no real values) are committed.
- `EXPO_PUBLIC_*` variables are compiled into the mobile app and are visible to
  anyone who has the app. **Never** put secrets in `mobile/.env`.
- API keys, service credentials, and other secrets belong only in `backend/.env`
  (or the deployment's secret manager). See `POLICY.md` §12.

## Database

The backend connects to PostgreSQL directly. In the Supabase dashboard click
**Connect**, copy the **Session pooler** connection string, replace
`[YOUR-PASSWORD]` with the database password, and set it as `DATABASE_URL` in
`backend/.env`. This value is a secret: it never goes in `mobile/.env` or in git.

Report photos are stored in a private Supabase Storage bucket. So the backend
can create signed upload and download links, set `SUPABASE_SECRET_KEY` in
`backend/.env` to the project's **secret** API key (Project Settings → API Keys
→ Secret keys, starting `sb_secret_`; older projects: the `service_role` key).
This is a secret with full access to the project: backend only, never in
`mobile/.env`, never in git.

## AI analysis

After a report is saved, the backend can analyze it in the background with an
AI service (LS-11). Submission never waits for it, and an AI outage never stops
a report from being accepted. Choose the provider with `AI_PROVIDER` in
`backend/.env`:

| `AI_PROVIDER` | What happens | Cost |
| :--- | :--- | :--- |
| `disabled` (default) | No analysis. | None |
| `mock` | Built-in fake results labelled "[Mock analysis]". No network calls. Use this for development. | None |
| `anthropic` | Claude via the Anthropic API. Needs `ANTHROPIC_API_KEY`. | **Every analysis is a paid API call** |

- `ANTHROPIC_API_KEY` is a secret: backend only, never in `mobile/.env`, never in git.
- **Bounded decisions (LS-30).** `DECISION_PROVIDER` chooses who confirms the
  category before a report may be routed automatically:

  | `DECISION_PROVIDER` | What happens | Cost |
  | :--- | :--- | :--- |
  | `disabled` (default) | No bounded decision, so **no report is routed automatically**: every analyzed report goes to manual review | Free |
  | `mock` | Fake decisions that pick the first category; for local testing | Free |
  | `jev` | Jev via the TypeSafe API. Needs `TYPESAFE_API_KEY` (backend only, never in git) | Paid per input token |

  Thresholds and failure behaviour: [Bounded-Decisions.md](Bounded-Decisions.md).
- `AI_MODEL` defaults to `claude-haiku-5-5`, the lowest-cost current model
  (chosen by the project owner). Another model can be set here without code
  changes.
- Photos are downscaled and stripped of metadata (including GPS) before they
  are sent. No student identity is sent.
- Each attempt times out after `AI_TIMEOUT_SECONDS` (60). Temporary failures
  are retried up to `AI_MAX_ATTEMPTS` (3) in total; then the analysis is
  recorded as `failed` with a short reason.
- Results below `AI_CONFIDENCE_THRESHOLD` (0.6) are marked uncertain, and
  potential safety hazards are always stored as high priority. See
  [AI-Analysis-Schema.md](AI-Analysis-Schema.md).
- Staff on the report's team and administrators can read the result with
  `GET /reports/{id}/analysis` and send a report again with
  `POST /reports/{id}/analysis`.
- Restart the backend after changing these settings.

Backend tests never call a real AI service.

## Database tests

Backend tests do not use the Supabase database. They start a throwaway in-memory
Postgres from `supabase/`, so run `npm install` in `supabase/` once (Node.js
required); without it, the database tests are skipped.

The schema is defined by SQL migrations in `supabase/migrations/`. See
[Database-Schema.md](Database-Schema.md) for what the tables mean, how to apply
migrations to a Supabase project, and how to run the migration tests.

## Continuous integration (LS-32)

GitHub Actions runs every check on each pull request and each push to `main`
([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)). The results show
on the pull request, under **Checks**.

| Job | What it runs | Same as locally |
| :--- | :--- | :--- |
| Backend | `ruff check`, `ruff format --check`, `pytest` | `cd backend` |
| App | typecheck, lint, Jest | `cd mobile && npm run typecheck && npm run lint && npx jest` |
| Database | migration and access-policy tests | `cd supabase && npm test` |

- **No secrets.** The workflow has read-only access and no repository
  secrets. Tests use mocks, keys generated at test time, and the in-memory
  database, so nothing calls Supabase, Claude, or Jev.
- **Skipped tests fail the backend job.** Locally, the database tests are
  skipped when `supabase/` packages are missing. In CI, a skip almost always
  means the test database did not start, so it is treated as a failure.
- **Jest gets a 30-second per-test limit in CI.** A fresh runner has no Jest
  cache, so the first screen tests load slowly.
- A new push to the same branch cancels the run already in progress.
