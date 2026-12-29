# CNC Finance — Project Brief for Claude Code

(Formerly "CmPro". The original Excel workbook is still named `CmPro.xlsm`
on disk — that filename is left as-is below where it refers to the real file.)

## What this is

A bookkeeping system for **Code N Code Solution** (trading as Codencode),
a Malaysian sole proprietorship (SSM Reg. No. AS0511861-M, Johor Bahru)
running coding/AI education courses and consulting projects. This is a
software rebuild of an existing Excel workbook (`CmPro.xlsm`) that the
business currently uses for bookkeeping.

**Read this whole file before changing anything** — it explains what's
real, what's a mockup, and what you're actually being asked to build.

## Current state (important: two disconnected halves)

- **`frontend/dashboard.html`** — a fully client-side, single-file HTML/JS
  dashboard. Looks and behaves like a real app (add/delete transactions,
  contacts, invoices, assets; generates receipts/vouchers as printable
  PDFs via the browser's print dialog; a Balance Sheet/P&L/Trial Balance
  that recalculate live). **But all state lives in JS arrays in memory —
  nothing persists, nothing is real, there is no backend call.** It was
  built as a design/UX proof of concept, seeded once with real historical
  data reconciled from 5 months of actual bank statements (see
  `docs/bank-ledger-apr-aug-2026.md`), but that seed data is just hardcoded
  into the HTML.

- **`backend/`** — a **working, tested** Telegram bot (FastAPI + SQLite +
  Gemini for text/photo extraction + WeasyPrint for PDF generation). This
  is real, deployable code, already smoke-tested. It has its own SQLite
  database and does not talk to `frontend/dashboard.html` at all.

**These two do not know about each other yet.** That's the main gap.

## Your primary task

Wire the two together into one real system:

1. **Turn `backend/storage.py` into a proper JSON API.** Add a thin FastAPI
   router (or extend `backend/main.py`) exposing REST/JSON endpoints for
   transactions, contacts, invoices, and assets — CRUD operations that
   mirror exactly what `frontend/dashboard.html`'s JS functions
   (`addTransaction`, `deleteTransaction`, `addContact`, `addInvoice`,
   `markPaid`, `addAsset`, etc.) currently do to their in-memory arrays.
   The schema is already defined in `storage.py` — extend it with an
   `assets` table (name, category, cost, dep) and a `notes` table
   (free-text, single row) to match what the dashboard expects.

2. **Replace the dashboard's in-memory arrays with `fetch()` calls.** Every
   place in `dashboard.html`'s `<script>` that currently does
   `transactions.push(...)`, `contacts.push(...)`, etc. should instead
   `POST`/`GET`/`DELETE` against the new API and re-render from the
   response. Keep the exact same visual design, CSS, and layout — only the
   data layer changes.

3. **Reuse `backend/pdf_generator.py` for the dashboard's document
   generation**, instead of the current client-side `window.print()`
   approach. When someone clicks 🧾 Receipt / 📗 Cash Voucher / 📕 Payment
   Voucher / an invoice in the dashboard, that should hit a backend
   endpoint that calls the same `render_receipt_pdf` /
   `render_voucher_pdf` / `render_invoice_pdf` functions already used by
   the Telegram bot, and return the PDF for download. This guarantees the
   Telegram bot and the dashboard produce byte-identical documents with
   consistent auto-numbering (RCP-/PV-/CV-/INV- sequences shared via the
   same `counters` table).

4. **Replace the dashboard's access control.** It currently "locks" the UI
   client-side and unlocks with a hardcoded password (`zc123`) typed into
   a `window.prompt()` — this is a placeholder, not real security. Replace
   it with actual auth (even something simple like a single shared login
   behind a session cookie is fine for a one-person business; don't
   over-engineer this into multi-tenant RBAC).

5. **Deploy both as one service to Railway** (this business already
   deploys `codencode.sg`, `gocare.my`, and `cccrest.my` via GitHub +
   Railway — follow the same pattern). The Telegram bot and the dashboard
   API can be the same FastAPI app on one Railway service, sharing one
   SQLite file (or migrate to Postgres if Railway makes that easier —
   your call, just keep the schema equivalent).

## Data model (already implemented in `backend/storage.py`)

```
transactions: id, date, description, type ('in'|'out'), category, amount, payer_payee, chat_id, created_at
contacts:     id, name, type ('debtor'|'creditor'), balance, code (auto-provisioned account code)
invoices:     id, number, contact, date, due, amount, status ('Unpaid'|'Paid'|'Overdue')
counters:     name, value          -- shared sequences for RCP-/PV-/CV-/INV- numbering
category_codes: category, code    -- auto chart-of-accounts, provisioned on first use
```

Add for full dashboard parity:
```
assets: id, name, category, cost, dep
notes:  id (always 1), text, updated_at
```

## Two companies

The app keeps books for Code N Code Solution (`cnc`, the main one) and CNC
Technology and Solution (`cts`, a partnership). Nothing is ever combined.
- Each has its own SQLite file: `DB_PATH`, and `company-cts.db` beside it (stamp
  files: `company-cts/` inside the stamp folder). **Back up both.** Accounts,
  company access and letterhead details (`users`, `company_access`,
  `companies`) live only in the main file.
- Roles are per company (`company_access.role`): the same person can be an
  admin in one and a director in the other. `user["role"]` is always the role
  in the request's company; only a director of every company manages accounts.
- Every request names its company with `?co=cts` (none = main).
  `frontend/assets/company.js` adds it to fetch, links and `window.open`;
  `main.CompanyMiddleware` selects the file; `auth.require_auth` checks access.
  Load `company.js` on any new signed-in page, and `await Company.load()` first.
- Never hardcode a company name, bank or address: use `companies.profile()`.
- Telegram, LMS, Sales CRM, HRDC quotations, the seed and the one-off
  migrations are for the main company only. (The one exception: the bot
  reminds about the partnership's Borang P due date, with no figures.)
- Tax: `cnc` is a sole proprietorship (Borang B, `borang_b.py`); `cts` is a
  partnership (Borang P and a CP30 per partner, `borang_p.py`). Each refuses the other's.
- Management account (`accounts.py`, Financials page): one year's P&L and balance
  sheet for either company, from the same totals as the tax drafts.
- `cts` documents are numbered `CTS-INV-001`, `CTS-RCP-001`, ...

## Design system (preserve this — don't restyle)

Bright "private banking" look: warm ivory canvas, white cards, emerald and
champagne gold. Shared by every page, in one place:
- `frontend/assets/theme.css` holds all colours, type, spacing and shared
  components (sidebar, page header, cards, KPI cards, buttons, tabs, forms,
  tables, `.tag` statuses, charts, dialogs), for light and dark. Link it after
  a page's own `<style>`; page styles hold page-specific rules only.
- `frontend/assets/theme.js` sets `<html data-theme>` (light by default,
  remembered in `localStorage['cnc-theme']`), handles any
  `[data-theme-toggle]` button and the sidebar drawer below 1024px.
- Use the variables, don't hardcode colours. Gold is an accent; small gold
  text uses `--gold-text`, which is dark enough to read.
- Playfair Display for headings and big figures, Inter for everything else
  (tabular numerals), JetBrains Mono only for document IDs and hashes.
- Charts: `barChart()`, `cashChart()`, `revenueMix()` and `meters()` in
  `dashboard.html`. Revenue is gold, expenses emerald.
- PDF pages, stamps and signatures stay on white in dark mode, and the
  generated PDFs have their own styles in the backend.

## Known gaps / open questions to flag back to the user, don't silently guess

- Several ledger entries in the seeded historical data are labeled
  "·unclear" in `docs/bank-ledger-apr-aug-2026.md` (a RM6,000 transfer
  from "Gao Carey Yueming," a RM1,549 transfer from "Lim Ban Soon," and
  recurring "Salary - NSJB" deposits) — these were bucketed as generic
  "Other Income" for lack of better information. Don't reclassify them
  without asking.
- `backend/gemini_parser.py`'s default model string
  (`gemini-flash-lite-latest`) may be stale by the time you read this —
  Gemini model names and pricing change often. Check
  https://ai.google.dev/gemini-api/docs/models before relying on it.
- WhatsApp integration was scoped in conversation but not started —
  Telegram was built first because it needs no business verification.
  If asked to add WhatsApp, use the Meta Cloud API (official), matching
  the pattern already used in this business's other automation
  (`telegram-tax-bot`/`whatsapp-tax-bot` project).
- The dashboard's Trial Balance uses a plug entry ("Owner's Equity") to
  force debit = credit, since the underlying ledger isn't true
  double-entry — this is intentional and mirrors how the original
  `CmPro.xlsm` workbook also used plug entries (e.g. "Accumulated Profit
  & Loss" on its Balance Sheet). Don't "fix" this into full double-entry
  bookkeeping unless asked — it's a deliberate simplification for a
  single-person sole proprietorship.
