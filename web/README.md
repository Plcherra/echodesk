# EchoDesk web app

Browser version of the EchoDesk account: sign up and sign in, onboarding, dashboard, receptionists, call history (transcript and recording), settings, and Stripe plans.

It is a static Vite + React app. The marketing site in `landing/` stays the public homepage. This app talks to the same Supabase project and FastAPI routes the mobile app already uses (`/api/mobile/*`). No second billing implementation.

## Why this stack

The API already returns a Stripe Checkout URL and a Billing Portal URL. A Node server is not required. A static build can sit next to the landing site on the existing nginx host, with `/api` still proxied to FastAPI. Vite’s dev server proxies `/api` to `127.0.0.1:8000`, so local work does not need CORS changes.

## Run locally

```bash
cd web
cp .env.example .env.local
npm install
npm run dev
```

Open http://127.0.0.1:5173/login.

Sample screens, with no Supabase and no backend, are at http://127.0.0.1:5173/demo/dashboard. An Apple-billed sample plans page is http://127.0.0.1:5173/demo/plans?billing=apple.

From `web/`:

```bash
npm test
npm run lint
npm run build
```

## Environment

| Variable | Purpose |
| --- | --- |
| `VITE_SUPABASE_URL` | Same as `NEXT_PUBLIC_SUPABASE_URL` |
| `VITE_SUPABASE_ANON_KEY` | Same as `NEXT_PUBLIC_SUPABASE_ANON_KEY` |
| `VITE_API_BASE_URL` | API origin. Leave empty when `/api` is same-origin (Vite proxy or nginx). |

Backend values that must agree with this app:

- `NEXT_PUBLIC_APP_URL` / `APP_URL` is where Stripe Checkout and the billing portal send the browser. Checkout success is `{APP_URL}/dashboard?session_id=...` and the portal returns to `{APP_URL}/settings`. For local checkout, set `NEXT_PUBLIC_APP_URL=http://127.0.0.1:5173`.
- The web app sends `return_scheme: "web"` so those redirects stay on `APP_URL` instead of the `echodesk://` mobile scheme.
- Google Calendar connect uses `return_to=dashboard`. The strings `onboarding` and `settings` are reserved for the mobile deep link.
- Add `http://127.0.0.1:5173/login` and the production `/login` and `/reset-password` URLs to the Supabase Auth redirect allow list. Email confirmation and password reset land there.

`NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY` is not used. Checkout is a server-created Stripe session, same as Android.

## What the screens do

- **Sign up / sign in / reset** via Supabase email and password. After a session exists, the app calls `POST /api/mobile/profile/ensure`.
- **Onboarding** reads `GET /api/mobile/onboarding-status`, saves the business with `PATCH /api/mobile/settings/business`, and starts Calendar OAuth with `GET /api/mobile/google-auth-url`.
- **Dashboard** reads `GET /api/mobile/dashboard-summary` and the user’s receptionists. A `session_id` query calls `POST /api/mobile/sync-session`.
- **Receptionists** list and edit through Supabase (owner RLS) plus `PATCH /api/mobile/receptionists/{id}`. Create calls `POST /api/mobile/receptionists/create`, which can provision a real phone number. The form does not place a call.
- **Calls** use the call-history, call detail, and recording-url endpoints. The recording player loads the short-lived URL from the API.
- **Plans** are Starter $69 / 250 min, Growth $149 / 750 min, and Business $249 / 1,500 min, with overage $0.25 / $0.20 / $0.18. New Stripe subscriptions are described as a 14-day trial capped at 50 minutes. The active plan is **Current**. A higher tier is **Upgrade**. A lower tier has no button. Upgrade opens the Stripe billing portal when the account already has a Stripe customer, so it changes the existing subscription instead of starting a second one. Checkout is only used for a first subscription.
- **Apple billing** (`billing_plan_metadata.billing_source = apple`) shows **Current** on that plan and tells the person to manage it in iPhone Settings → Subscriptions. There is no Stripe checkout button and no billing-portal button.
- **Settings** includes the business profile, Calendar connect, Stripe billing portal (`POST /api/mobile/billing-portal`), legal links, sign out, and account deletion (`DELETE /api/mobile/account`).

Privacy: https://echodesk.us/privacy.html  
Terms: https://echodesk.us/terms.html

## Deploy

Production nginx serves this app from `/var/www/echodesk-web` on the account routes below. `/` stays the marketing site in `landing/`. `/demo` is in the build for local sample screens and is not routed on the VPS.

A normal VPS redeploy builds and publishes the app. As `echodesk`, from `/opt/echodesk/app`:

```bash
cd /opt/echodesk/app
git fetch origin
git pull origin main
node -v
npm -v
bash deploy/scripts/deploy-systemd.sh
sudo nginx -t
```

`DEPLOY_WEB` defaults to 1. `SKIP_WEB=1` skips the web build. The script soft-fails the web step so a Node problem does not block the backend. `sync-nginx-config.sh` (which `deploy-systemd.sh` runs) replaces `{{WEB_ROOT}}` with `/var/www/echodesk-web`, runs `sudo nginx -t`, and reloads nginx.

Web build only, then the same nginx test:

```bash
cd /opt/echodesk/app
bash deploy/scripts/deploy-web.sh
bash deploy/scripts/sync-nginx-config.sh
sudo nginx -t
```

### Node.js

Vite 6.4 needs **Node.js 18.x, 20.x, or 22+**. Node 19 and 21 are not supported. CI uses Node.js 22. Ubuntu 24.04’s apt `nodejs` (18.x) is new enough. If `node` or `npm` is missing or older:

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo -E bash -
sudo apt-get install -y nodejs
node -v && npm -v
```

`deploy-web.sh` exits with those install commands when Node is missing or too old.

### What the build uses

The script reads `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` from the app `.env` (`/opt/echodesk/app/.env`) and exports them as `VITE_SUPABASE_URL` and `VITE_SUPABASE_ANON_KEY`. It sets `VITE_API_BASE_URL` empty (same-origin `/api`). It does not print the values. Then:

```bash
cd web && npm ci --include=dev && npm run build
```

`web/dist/` is rsynced to `/var/www/echodesk-web` as `www-data`, directories `755`, files `644`.

### nginx routes

`deploy/nginx/callbot.conf.template` (port 80 and 443) and `callbot-http-only.conf.template` already contain these locations. `/`, `/api/`, `/privacy`, `/terms`, `/opt-in`, `/auth/callback`, and the voice WebSocket locations are unchanged.

```nginx
location /login { root /var/www/echodesk-web; try_files /index.html =404; }
location /signup { root /var/www/echodesk-web; try_files /index.html =404; }
location /reset-password { root /var/www/echodesk-web; try_files /index.html =404; }
location /onboarding { root /var/www/echodesk-web; try_files /index.html =404; }
location /dashboard { root /var/www/echodesk-web; try_files /index.html =404; }
location /plans { root /var/www/echodesk-web; try_files /index.html =404; }
location /settings { root /var/www/echodesk-web; try_files /index.html =404; }
location /receptionists { root /var/www/echodesk-web; try_files /index.html =404; }
location /calls { root /var/www/echodesk-web; try_files /index.html =404; }
location ^~ /assets/ { root /var/www/echodesk-web; try_files $uri =404; }
```

The `/receptionists` prefix covers `/receptionists/new` and `/receptionists/:id`. The `/calls` prefix covers `/calls/:receptionistId/:callId`. Router paths checked in `web/src/App.tsx`: those, plus `/demo` (omitted) and `/` (left on the marketing site).

`/assets/` is Vite’s hashed JS and CSS. The marketing site emits CSS under `/_astro/` on `/var/www/echodesk-landing`, so the two docroots do not share that URL prefix.

`NEXT_PUBLIC_APP_URL` / `APP_URL` should be the origin that serves `/dashboard` (`https://echodesk.us` when these locations are on that host). Checkout success is `{APP_URL}/dashboard?session_id=...` and the billing portal returns to `{APP_URL}/settings`.

## Follow-ups

- Appointment review queue
- Staff, locations, services, and website knowledge editors
- SMS registration screens
- Editing bookable hours through a dedicated API field (hours save today uses the owner’s Supabase update)
- Voice preview playback (the mobile app calls `/api/mobile/voice-presets/{key}/preview`)
- Outbound calling is intentionally absent
