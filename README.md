# SofTeq Studio: Website and Administration System

A database-driven website for SofTeq Studio with a secure administration portal, so all public content
(portfolio, services, pricing, settings, testimonials) is managed from the browser, with no code edits.

**Stack:** FastAPI, Jinja2 + HTML/CSS/JavaScript, SQLAlchemy, SQLite, local file storage for uploads.

## Quick start

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # optional in development
uvicorn app.main:app --reload
```

Open <http://localhost:8000> (website) and <http://localhost:8000/admin> (administration).

On the **first start** an administrator is created. If `SOFTEQ_ADMIN_PASSWORD` is not set, a random password is
printed once in the console. Sign in, then change it under *My account*. To create or reset an administrator later:

```bash
python scripts/create_admin.py
```

## First things to do in the admin portal

1. **Settings**: set your email, phone and **WhatsApp number** (digits with country code, e.g. `2567XXXXXXXX`).
   The WhatsApp button and links stay hidden until a number is set. No contact details are pre-filled.
2. **Pricing**: three starter packages are created as **drafts** with illustrative prices (Starter Website
   from UGX 100,000; the others are "Custom quote"). Review them, then publish.
3. **Services**: four starter services are published (website development, business systems, automation,
   custom software). Edit the text freely.
4. **Categories** then **Portfolio**: create categories (nesting allowed), add a project, upload images, create
   image groups, pick a cover, and publish. Use *Preview draft* to check it first.
5. **Testimonials**: none are pre-filled. Add only real feedback, with the customer's permission.
6. When a customer pays, open the inquiry, set the status to **Won** and enter the value. The dashboard tracks
   progress toward the UGX 100,000 goal.

## Feature map (PRD section 2, 3 and 4)

| Requirement | Where |
|---|---|
| Home, services, portfolio, pricing, about, contact, testimonials | `/`, `/services`, `/portfolio`, `/pricing`, `/about`, `/contact` |
| WhatsApp integration | Floating button, footer, contact page, thank-you page, inquiry follow-up links |
| Inquiry forms | `/contact` (CSRF, honeypot, rate limit) then Admin > Inquiries (status, notes, value, CSV export) |
| SEO | Per-page titles/descriptions, canonical + Open Graph tags, JSON-LD, `sitemap.xml`, `robots.txt` |
| Authentication, dashboard, statistics | `/admin`: counts, revenue goal, weekly inquiry chart |
| Nested categories, image groups, multi-upload, sorting, cover image | Admin > Categories, Portfolio > Images & groups (drag-and-drop with arrow-button fallback for touch) |
| Services, pricing, testimonials | Admin > Services / Pricing / Testimonials |
| Media library | Admin > Media library (search, alt text, usage count, safe delete) |
| Settings | Admin > Settings (brand, hero, about, contact, social, SEO, revenue goal) |
| Activity history | Admin > Activity (who did what, when, from which IP) |
| Publishing and drafts | Draft/Published on projects, services, packages, testimonials; draft preview for admins |

## Security (PRD section 6)

- **Passwords:** scrypt with per-password salt; password policy; constant-time comparison.
- **Sessions:** signed cookies, `HttpOnly`, `SameSite=Lax`, `Secure` in production, 8 h idle and 12 h absolute
  limit, session reset on login.
- **CSRF:** every state-changing request (forms and JavaScript) needs the session's token.
- **Admin-only endpoints:** every `/admin/*` route except the login page requires an active administrator.
- **Login throttling:** 5 failed attempts per IP (10 per account) in 15 minutes, stored in the database.
- **Uploads:** extension allow-list, real image decoding (Pillow), extension/content match, size and pixel
  limits, metadata stripped by re-encoding, random server-side file names, path-traversal-safe deletion.
- **Headers:** Content-Security-Policy (no inline scripts or styles), `nosniff`, frame denial, referrer and
  permissions policies, HSTS in production, `no-store` on admin pages.
- **Other:** CSV export is protected against spreadsheet formula injection; open redirects are blocked; API docs
  are disabled; **no public registration route exists**.
- **HTTPS:** enforced in production (see below).

## Email notifications

Inquiry emails are optional. Leave the SMTP variables unset and the contact form
still saves every inquiry; the admin portal shows that email is not configured.

Set these in `.env` (never in the database):

```bash
SOFTEQ_SMTP_HOST=smtp.example.com
SOFTEQ_SMTP_PORT=587
SOFTEQ_SMTP_USERNAME=hello@example.com
SOFTEQ_SMTP_PASSWORD=your-password
SOFTEQ_SMTP_ENCRYPTION=starttls   # starttls | ssl | none
SOFTEQ_SMTP_FROM_EMAIL=hello@example.com
SOFTEQ_SMTP_FROM_NAME=SofTeq Studio
```

Then in Admin > Settings > Email:

1. Set the notification recipient.
2. Turn administrator notifications on or off.
3. Optionally turn on customer confirmation emails.
4. Use *Send test email* to verify delivery.

Emails are sent in a background task after the inquiry is saved. A delivery
failure never loses the inquiry. The last attempt and per-inquiry status are
shown in Settings and on the inquiry page.

## Analytics

SofTeq Studio records its own page views. These numbers appear under
Admin > Analytics and do not depend on Google or Meta.

What is stored:

- Page path (query strings are discarded)
- Referrer host only (or “Direct”)
- A random visitor key used to estimate unique visitors
- The time of the view

What is not stored: IP addresses, full user agents, names, emails, or anything
typed into forms.

Google Analytics 4 and Meta Pixel are optional. Set a measurement ID
(`G-XXXXXXXX`) or a numeric Pixel ID in Admin > Settings > Analytics. The
scripts are not loaded until a visitor accepts the cookie notice, and each
script is loaded only once. A Lead / generate_lead event fires once on the
thank-you page. Reports from those platforms stay in Google and Meta; they are
not imported here.

## Production deployment

1. Set environment (in `.env` or the service unit): `SOFTEQ_ENV=production`, a 32+ character
   `SOFTEQ_SECRET_KEY`, `SOFTEQ_SITE_URL=https://your-domain`, `SOFTEQ_TRUST_PROXY_HEADERS=true`, and a strong
   `SOFTEQ_ADMIN_PASSWORD` for first start.
2. Run uvicorn behind a TLS-terminating proxy. `deploy/Caddyfile` (automatic HTTPS) and `deploy/softeq.service`
   (systemd) are provided. Run with `--proxy-headers --forwarded-allow-ips=127.0.0.1`.
3. **Back up** the `data/` folder (SQLite database) and `uploads/` folder regularly.
4. Use a **single worker** with SQLite (the default in the service file). Moving to PostgreSQL later only needs
   `SOFTEQ_DATABASE_URL` to change (add the driver to `requirements.txt`).

## Tests

```bash
pytest
```

The repaired project currently passes all automated tests in the supplied test suite.
See `REPAIR_NOTES.md` for the changes and pre-launch checklist.

`tests/test_security.py`, `test_media_utils.py` and `test_templates.py` cover hashing, lock-out maths, redirect and
CSV safety, upload validation and template rendering. `tests/test_app.py` is an end-to-end suite (login, CSRF,
throttling, portfolio create/upload/publish, inquiry form) that runs when FastAPI, SQLAlchemy and httpx are installed.

## Project layout

```
app/
  main.py            application, middleware, error pages
  config.py          environment configuration
  models.py          SQLAlchemy models
  security.py        hashing, CSRF, lock-out, safe redirects (stdlib only)
  media_utils.py     upload validation and storage (Pillow)
  settings_defs.py   editable site settings (drives the Settings form)
  routers/           public.py and admin_*.py
  templates/         public/ and admin/ (Jinja2)
  static/            CSS and JavaScript
data/                SQLite database (created at runtime)
uploads/             uploaded media (created at runtime)
deploy/              Caddyfile and systemd unit
tests/
```
