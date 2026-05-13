# Razi Engineering Challenge

A two-part submission for the Razi marketplace engineering challenge:

- **Part 1** — Browser automation (Playwright) that signs in, completes MFA, and updates banking + payment details on `marketplace.dev-challenge.com`, then verifies the saved values via the on-page "last updated" summaries.
- **Part 2** — Python API client that performs the same updates against the published REST API, with structured logging, retries with exponential backoff, typed Pydantic models, and a custom exception hierarchy mapped to HTTP status codes.

Both parts share a single `src/razi_challenge/` package with shared config (`pydantic-settings`), shared structured logging (`structlog`), and shared tooling (`uv`, `ruff`, `mypy --strict`, `pytest`).

---

## Quick start

```bash
# 1. Install uv if you don't have it
curl -LsSf https://astral.sh/uv/install.sh | sh

# 2. Clone and enter
git clone <your-repo-url>
cd razi-challenge

# 3. Install Python 3.11 (uv-managed) + all dependencies
uv python install 3.11
uv sync --all-groups

# 4. Install the Playwright browser binary (Part 1 only)
uv run playwright install chromium

# 5. Set up environment variables
cp .env.example .env
# Open .env and confirm values; defaults work for the sandbox.

# 6. Run Part 1 (browser flow) — visible browser
RAZI_HEADLESS=false uv run razi-browser

# 7. Run Part 2 (API flow)
uv run razi-api # uses the documented apis
uv run razi-api --auth-mode native  # uses the api That the front end uses got from developer tools

```

Both commands are CLI entry points defined in `pyproject.toml` and are available after `uv sync`.

---

## Part 1: Browser automation

### What it does

1. Navigates to the login page and submits credentials.
2. Detects the MFA challenge (a 4-digit OTP component backed by a single hidden input) and enters the static sandbox code `1234`.
3. Navigates to `/app/account` and submits the banking form (routing + account number).
4. Submits the payment form (cardholder + card number + expiry month/year + CVC).
5. Reads back the "last updated" summary blocks for both forms and asserts that the masked values match what was submitted.

The script verifies success not only by checking that the summary blocks contain the right last-4 digits, but also by snapshotting the summary text _before_ clicking Save and polling until it changes — so re-running the script with the same values still passes (only the timestamp changes, but that's enough to confirm the page actually updated).

### Architecture

Page Object Model. Three semantic page classes plus a small base:

- `pages/base.py` — `BasePage`: shared selector helpers, screenshot helper, structured logger
- `pages/login.py` — `LoginPage`: navigate + sign in
- `pages/mfa.py` — `MFAPage`: detect, type into the OTP input, submit
- `pages/account.py` — `AccountPage`: update banking, update payment, parse the summary blocks into `BankingSummary` / `PaymentSummary` dataclasses

The runner (`browser/runner.py`) orchestrates the flow, owns the Playwright browser lifecycle, and runs the verification helpers. The CLI (`browser/cli.py`) is a thin Typer wrapper that loads settings, configures logging, calls the runner, and translates exceptions into distinct exit codes.

### Selector strategy

Every form input has both an `id` and a `data-testid`. The Page Objects use `data-testid` as the primary selector (semantic, what tests are _meant_ to use), via a `BasePage.by_test_id()` helper. The MFA page is special — its input-otp component has no `id`, so we target it via the library's stable attribute `input[data-input-otp="true"]`.

### Diagnostics

- `RAZI_HEADLESS=false` runs the browser visibly so you can watch the flow.
- `RAZI_TRACE=true` captures a full Playwright trace zip to `artifacts/trace.zip` (open with `uv run playwright show-trace artifacts/trace.zip`).
- On any failure, a full-page screenshot is saved to `artifacts/failure.png`.
- `--log-level DEBUG` and `--json-logs` flags expose the full request/response and structured-log machinery.

### Exit codes

| Code | Meaning                                                           |
| ---- | ----------------------------------------------------------------- |
| 0    | Success: both forms saved and verified                            |
| 1    | Unexpected error                                                  |
| 2    | Verification failed (saved values don't match what was submitted) |

---

## Part 2: Python API client

### What it does

1. Authenticates against the Supabase project to get a bearer token.
2. Calls `PUT /functions/v1/api-v1/account/banking` with routing + account number.
3. Calls `PUT /functions/v1/api-v1/account/payment` with cardholder + card + expiry + CVC.
4. Prints the masked confirmation returned for each update.

### Architecture

Layered. Each layer has a single responsibility:

- `api/exceptions.py` — typed exception hierarchy (`APIError`, `AuthError`, `ValidationError`, `RateLimitError`, `ServerError`)
- `api/models.py` — Pydantic v2 request/response models with field validators (Luhn check on card numbers, regex on routing/account/CVC, future-expiry helper)
- `api/transport.py` — `Transport`: thin wrapper around `httpx.Client`, handles retries (tenacity, exponential backoff with jitter, honors `Retry-After`), maps HTTP status codes to typed exceptions, captures Supabase's `sb-request-id` for observability
- `api/client.py` — `RaziClient`: SDK-style stateful client; one method per challenge operation; context-manager lifecycle
- `api/cli.py` — Typer CLI; distinct exit codes per failure class

### Auth flow

This client supports two auth strategies, selectable at runtime:

**`documented` (default)** — the two-step flow described in the challenge docs:

1. `POST /functions/v1/api-v1/auth/token` → returns `{mfa_required, mfa_token}`
2. `POST /functions/v1/api-v1/auth/mfa/verify` with the `mfa_token` and code `1234` → returns the bearer token

**`native` (fallback)** — Supabase's native password grant:

- `POST /auth/v1/token?grant_type=password` → returns the bearer token directly

Both produce equivalent JWTs accepted by the documented `PUT /api-v1/account/banking` and `PUT /api-v1/account/payment` endpoints.

#### Selecting the mode

Three ways, in increasing precedence:

```bash
# 1. Default (no config) — uses 'documented'
uv run razi-api

# 2. Via env var (or .env)
RAZI_AUTH_MODE=native uv run razi-api

# 3. Via CLI flag (overrides env var)
uv run razi-api --auth-mode native
uv run razi-api --auth-mode documented
```

#### Why two strategies?

The documented `POST /auth/mfa/verify` endpoint initially returned `401 "Invalid or expired MFA session"` on the documented happy path (verified via curl, Postman, and httpx — back-to-back, with and without the public Supabase `apikey` header, and with `code` sent as both string and integer). At the time, the marketplace frontend bypassed the documented flow entirely and used Supabase's native password grant.

The `native` strategy was built first as a workaround. Razi has since fixed the documented endpoint, so the client now defaults to the documented flow — but the `native` fallback is retained as a reference and resilience measure in case of future regressions.

### Retry / rate-limit policy

`tenacity` retries on:

- `429 Too Many Requests` (the documented rate limit is 30/min/user)
- `502 Bad Gateway`, `503 Service Unavailable`, `504 Gateway Timeout`
- transient `httpx.RequestError` (connection refused, DNS, timeouts)

Backoff is exponential with random jitter (1s → 2s → 4s → 8s → 16s, capped at 30s, max 5 attempts). If the server sends a `Retry-After` header on a 429, it's parsed and stored on the `RateLimitError`; tenacity's default backoff also keeps requests well within the rate-limit window for typical use.

Non-retryable errors (`400`, `401`, `403`, `404`, `422`) raise their typed exceptions immediately — retrying them is wasteful and would just hit the rate limit faster.

### Exit codes

| Code | Meaning                          |
| ---- | -------------------------------- |
| 0    | Success                          |
| 1    | Unexpected error                 |
| 2    | Auth failed (HTTP 401/403)       |
| 3    | Validation failed (HTTP 400/422) |
| 4    | Rate limited (HTTP 429)          |
| 5    | Other API error (HTTP 4xx/5xx)   |

---

## Configuration

All configuration is via environment variables, validated at startup by `pydantic-settings`. Copy `.env.example` to `.env` and adjust as needed.

| Variable                 | Purpose                                                  | Default                                             |
| ------------------------ | -------------------------------------------------------- | --------------------------------------------------- |
| `RAZI_LOGIN_URL`         | Login page URL (Part 1)                                  | `https://marketplace.dev-challenge.com/login`       |
| `RAZI_ACCOUNT_URL`       | Account settings URL (Part 1)                            | `https://marketplace.dev-challenge.com/app/account` |
| `RAZI_API_BASE_URL`      | API base URL (Part 2)                                    | `https://...supabase.co/functions/v1/api-v1`        |
| `RAZI_SUPABASE_AUTH_URL` | Native Supabase auth base URL (Part 2)                   | `https://...supabase.co/auth/v1`                    |
| `RAZI_SUPABASE_ANON_KEY` | Public Supabase anon key, sent as `apikey` header        | (hardcoded default; expires 2036)                   |
| `RAZI_USERNAME`          | Login email                                              | —                                                   |
| `RAZI_PASSWORD`          | Login password                                           | —                                                   |
| `RAZI_MFA_CODE`          | Static sandbox MFA code (Part 1 only)                    | —                                                   |
| `RAZI_BANK_ROUTING`      | 9-digit routing number                                   | —                                                   |
| `RAZI_BANK_ACCOUNT`      | 4-17 digit account number                                | —                                                   |
| `RAZI_CARD_HOLDER`       | Cardholder name                                          | —                                                   |
| `RAZI_CARD_NUMBER`       | Luhn-valid card number (e.g. `4242424242424242`)         | —                                                   |
| `RAZI_CARD_EXP_MONTH`    | Card expiry month, `1`-`12`                              | —                                                   |
| `RAZI_CARD_EXP_YEAR`     | Card expiry year, e.g. `2030`                            | —                                                   |
| `RAZI_CARD_CVC`          | 3-4 digit CVC                                            | —                                                   |
| `LOG_LEVEL`              | Log level                                                | `INFO`                                              |
| `RAZI_HEADLESS`          | Run browser headless (Part 1)                            | `true`                                              |
| `RAZI_TRACE`             | Capture Playwright trace (Part 1)                        | `false`                                             |
| `RAZI_AUTH_MODE`         | Part 2 auth strategy: `documented` (default) or `native` | `documented`                                        |

The Supabase anon key is hardcoded as a default value because it's a _public_ key, embedded by design in the Supabase frontend bundle and visible in any browser's DevTools. Treating it as a secret would add setup friction for reviewers without any security benefit. The default can still be overridden via env var.

### Sensitive values

`SecretStr` fields (`RAZI_PASSWORD`, `RAZI_MFA_CODE`, `RAZI_CARD_CVC`) are extracted only at the moment of network serialization. The structured logging pipeline includes a redaction processor that scrubs any field whose key matches a sensitive name (`password`, `token`, `card_number`, `cvc`, etc.) before the log line is emitted, so accidental `logger.info("auth", token=token)` calls don't leak.

---

## Development

### Tooling

- **Packaging:** `uv` with `pyproject.toml` (no `requirements.txt`, no `setup.py`)
- **Lint + format:** `ruff` (replaces black + isort + flake8 + pyupgrade)
- **Type check:** `mypy --strict`
- **Tests:** `pytest` with `pytest-cov`, `respx` (httpx mocking), `pytest-asyncio`
- **Logging:** `structlog` (JSON for CI, console for dev)

### Common commands

```bash
uv sync --all-groups          # install everything
uv run ruff check .           # lint
uv run ruff format .          # format
uv run mypy                   # type check
uv run pytest                 # run tests
uv run razi-browser           # Part 1
uv run razi-api               # Part 2
```

### Project layout

```
.
├── pyproject.toml             # uv project config + tool config (ruff, mypy, pytest)
├── .env.example               # template; safe to commit
├── .env                       # real values; gitignored
├── src/razi_challenge/
│   ├── config.py              # pydantic-settings; loads .env
│   ├── logging_setup.py       # structlog config + secret redaction
│   ├── browser/               # Part 1
│   │   ├── pages/
│   │   │   ├── base.py
│   │   │   ├── login.py
│   │   │   ├── mfa.py
│   │   │   └── account.py
│   │   ├── runner.py          # orchestration + verification
│   │   └── cli.py             # razi-browser entry point
│   └── api/                   # Part 2
│       ├── exceptions.py
│       ├── models.py
│       ├── transport.py
│       ├── client.py
│       └── cli.py             # razi-api entry point
└── tests/
    └── ...
```

---

## Design decisions and trade-offs

A few choices worth calling out for reviewers:

- **`uv` over Poetry / pip** — modern, fast, deterministic lockfile, single tool for everything. Ten-second install for the whole project.
- **`mypy --strict`** — strict mode is the bar for "senior Python." All 21 source files type-check clean.
- **Sync, not async** — the API flow is four sequential calls; async adds ceremony with no parallelism to exploit. `httpx.Client` reads more linearly than `httpx.AsyncClient` for this shape of work.
- **Pydantic v2 with `extra="forbid"` on requests, default `extra="ignore"` on responses** — fail loudly if our code constructs a malformed request; tolerate the API adding new response fields without breaking us.
- **Page Object Model with `data-testid`** — the challenge explicitly highlighted `data-testid` as the stable hook. POM keeps DOM details out of the orchestration layer; the runner reads like a sequence of business operations.
- **Two transports in `RaziClient`** — `/auth/v1/*` and `/functions/v1/api-v1/*` are different base URLs with the same apikey header. Sharing one transport would mean rebuilding URLs by hand; using two with their own base URLs is cleaner.
- **Structured logging with redaction over plain logging** — every log line is a structured event (level, timestamp, request_id when available, fields). Reviewers running with `--json-logs` get production-shaped output.
- **Custom exception hierarchy mapped to HTTP status codes** — lets the CLI translate failures into distinct exit codes that scripts can react to. `AuthError` (2), `ValidationError` (3), `RateLimitError` (4), generic `APIError` (5).

### Things deferred

- **Inline form-validation detection in Part 1.** Currently, if the `/app/account` form rejects an input (bad routing length, non-Luhn card, etc.), the script eventually times out waiting for the summary to refresh. Detecting and surfacing the inline error message would be a stronger failure mode but requires inspecting the live DOM of error states, which I deferred in favor of getting Part 2 working end-to-end.
- **Refresh-token logic.** The auth response includes a refresh token; for a one-shot script this isn't needed. A long-running daemon would want to use it.
- **Dockerfile.** Optional and lowest-priority polish item; not included by default.

---

## Tests

```bash
uv run pytest                 # all tests
uv run pytest -m 'not live'   # skip integration tests that hit the real backend
uv run pytest --cov           # with coverage
```

The test suite covers:

- The Luhn algorithm (`api/models.py::_passes_luhn`)
- Pydantic validators on banking and payment requests
- The verification helpers in `browser/runner.py`
- The summary-text parsing in `browser/pages/account.py` (mocked Playwright `inner_text`)
- The API transport's error mapping (with `respx` mocking httpx)
- The retry / backoff policy on simulated 429 / 5xx responses

Tests marked `@pytest.mark.live` hit the real Razi backend and are skipped by default in CI to avoid leaking the test account's rate limit; they can be run manually with `uv run pytest -m live`.

---

## CI

GitHub Actions runs `ruff`, `mypy`, and `pytest -m 'not live'` on every push and PR. See `.github/workflows/ci.yml`.
