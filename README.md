# Private Spend Auditor

A local-first credit-card and UPI spend tracker. Sensitive statement and transaction payloads are encrypted before they enter SQLite. Known merchants are categorized deterministically; an optional Ollama fallback can classify only ambiguous descriptions through the loopback interface.

The default path uses direct Gmail ingestion and deliberately excludes Telegram, hosted calendars, telemetry, and cloud models. Parsing and categorization remain local. An optional Hermes skill may send aggregate-only insight context to the model provider a user explicitly configures.

Start with [configuration](docs/configuration.md). To support another issuer or email layout, follow [adding a bank](docs/adding-a-bank.md). Scheduling and the optional aggregate-insight agent are covered in [Hermes integration](docs/hermes.md).

## Why use this instead of an online spend analyser?

Financial data is unusually revealing: merchants can expose health, travel, relationships, location, subscriptions, income patterns, and daily routines. A hosted analyser may offer an easier onboarding experience, but it can also introduce another organization, database, employee-access boundary, retention policy, analytics stack, and breach surface between you and your statements.

Private Spend Auditor is for people who prefer local custody and auditability over seamless cloud convenience:

| Concern | Private Spend Auditor | Typical hosted analyser |
|---|---|---|
| Financial records | Encrypted in a database on your machine | Uploaded to or synchronized through provider infrastructure |
| Statement passwords | Entered locally and stored in the OS Keychain | Handling depends on the provider |
| Parsing | Deterministic local parsers that fail closed | Usually opaque server-side processing |
| AI | Off by default; optional Ollama stays on loopback | Commonly processed by a hosted model or service |
| Mail integration | Direct Gmail API with your own OAuth client; no mailbox intermediary | May add an aggregation or integration vendor |
| Telemetry | None by default | Depends on product policy and configuration |
| Portability | SQLite, HTML, JSON, and open source code | Export and retention depend on the service |
| Verification | Parsers, filters, schemas, and tests are inspectable | Implementation is generally not inspectable |

This is a tradeoff, not a claim that every hosted product is unsafe. Local-first software requires setup, your computer must run scheduled jobs, and you are responsible for backups and OS security. In exchange, the default architecture avoids giving a new third party your transaction history.

The precise claim is **“no additional third party receives your financial data by default,”** not “the data has never touched a cloud.” Gmail already stores statement emails, and Gmail OAuth grants mailbox-wide read access because Google does not provide sender-scoped authorization. The application narrows access locally with exact sender, subject, and attachment rules.

## Current capabilities

- Imports UTF-8 text/CSV/HTML statements and text-based PDFs.
- Includes tested adapters for Axis ATLAS, SBI Prime, HDFC Swiggy, ICICI Amazon Pay, and ICICI Coral.
- Prompts for protected-PDF passwords without putting them in shell history.
- Extracts the statement period, due date, totals, and conservative transaction rows.
- Stores sensitive payloads with AES-256-GCM encryption; on macOS the key is kept in Keychain.
- Detects repeated source files and flags possible duplicate transaction rows for review.
- Categorizes known merchants with local rules and optionally calls Ollama for ambiguous ones.
- Shows a local statement and category summary.
- Discovers configured SBI, HDFC, Axis, and ICICI statement emails directly through the Gmail API.
- Keeps Gmail OAuth tokens and per-card PDF passwords in macOS Keychain.
- Imports spend-only UPI alerts from HDFC and Canara using exact sender, subject, and debit-body checks.
- Builds separate credit-card, UPI, and combined CC + UPI local dashboards.

The bundled generic parser is an interchange format for development, not a claim of universal bank support. Each configured issuer has a dedicated parser adapter plus synthetic regression fixtures; unknown or invalid layouts fail closed for review.

## Setup

Python 3.10 or newer is required.

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/spend-tracker init
```

`init` creates the SQLite schema under `.private-spend-auditor/` and stores a randomly generated encryption key in macOS Keychain. On other operating systems, set `SPEND_TRACKER_KEY` to a URL-safe base64-encoded 32-byte key supplied by the OS secret manager.

## Try the safe fixture

```bash
.venv/bin/spend-tracker import tests/fixtures/sample_statement.txt --account demo-card
.venv/bin/spend-tracker list
.venv/bin/spend-tracker summary 1
```

## Run the local visual demo

```bash
.venv/bin/spend-tracker demo --open
```

The demo binds only to `127.0.0.1:8765`. Select up to ten local statement files, provide a separate account alias and password for each protected PDF, and review parsed fields, transaction rows, validation results, and category totals. Files are processed in memory and are not persisted by the demo.

For a password-protected PDF:

```bash
.venv/bin/spend-tracker import statement.pdf --account personal-card --ask-password
```

To enable local Ollama categorization for only unmatched merchants:

```bash
.venv/bin/spend-tracker import statement.pdf \
  --account personal-card \
  --ask-password \
  --ollama-model qwen2.5:7b
```

No hosted model endpoint is configurable. The Ollama client is hard-coded to `127.0.0.1`.

## Direct Gmail setup

Gmail collection uses Google's API directly—there is no Composio or other mailbox intermediary. The OAuth scope is `gmail.readonly`: Google grants mailbox-wide read access because Gmail does not offer a sender-limited scope, while the application itself applies exact local sender, anchored subject, and attachment-filename checks.

First list the configured profiles, then enter each password through the hidden prompt:

```bash
.venv/bin/spend-tracker bank-profiles
.venv/bin/spend-tracker set-password sbi-prime
.venv/bin/spend-tracker set-password hdfc-swiggy
.venv/bin/spend-tracker set-password axis-atlas
.venv/bin/spend-tracker set-password icici-amazon-pay
.venv/bin/spend-tracker set-password icici-coral
```

Passwords are never accepted as command-line arguments, so they do not enter shell history. Each value is stored as a separate macOS Keychain entry.

Next, create a Google Cloud project, enable the Gmail API, configure the OAuth consent screen, and create an OAuth client with application type **Desktop app**. Download its JSON file somewhere outside the repository and authorize once:

```bash
.venv/bin/spend-tracker gmail-auth \
  --client-secret /absolute/path/to/desktop-oauth-client.json
```

The client JSON is read in place and is not copied. The resulting access/refresh token is stored in Keychain rather than `token.json`.

Validate matching messages without saving parsed data:

```bash
.venv/bin/spend-tracker gmail-sync --dry-run
```

Then import supported statements into the encrypted local store:

```bash
.venv/bin/spend-tracker gmail-sync
```

After installing a parser or adding newly extracted fields such as reward points, safely reparse existing sources without duplicating statements:

```bash
.venv/bin/spend-tracker gmail-sync --dry-run --refresh --max-messages 100
.venv/bin/spend-tracker gmail-sync --refresh --max-messages 100
```

The collector downloads only locally verified matching PDF attachments, processes them in memory, and does not archive raw PDFs. Source hashes prevent importing the same attachment twice. Parser coverage includes Axis ATLAS, SBI Prime, HDFC Swiggy, ICICI Amazon Pay, and ICICI Coral. Both dry-run and live sync apply the same fail-closed validation gate before anything is persisted.

Never commit the OAuth client JSON. This repository ignores OAuth credential filenames, PDFs, private reports, generated databases, and local policy files. Before publishing a fork, run the audit in [configuration](docs/configuration.md#before-publishing-a-fork).

## Create private parser fixtures

Unsupported layouts can be converted into layout-preserving, PII-redacted fixtures without an LLM call. The command fetches only the newest exact-matching Gmail attachment, decrypts and extracts it in memory, and preserves dates, amounts, merchant descriptions, transaction references, debit/credit markers, line breaks, and spacing. It removes labeled names and addresses, emails, phone numbers, PAN/Aadhaar patterns, card/account identifiers, masked identifiers, and URLs before running a fail-closed pattern audit.

```bash
.venv/bin/spend-tracker make-fixture sbi-prime
.venv/bin/spend-tracker make-fixture hdfc-swiggy
.venv/bin/spend-tracker make-fixture icici-amazon-pay
.venv/bin/spend-tracker make-fixture icici-coral
```

Fixtures are written with owner-only permissions under `.private-spend-auditor/fixtures/`. The CLI reports only structural counts. It never prints statement text. Re-audit a fixture at any time:

```bash
.venv/bin/spend-tracker audit-fixture \
  .private-spend-auditor/fixtures/sbi-prime.structure.txt
```

The audit rejects common residual PII patterns and unredacted sensitive labeled fields. Deterministic pattern matching cannot prove that an arbitrary PDF contains no unusual or unlabeled PII, so review every generated fixture locally before sharing it or using it as parser-development input. Raw PDFs, passwords, and extracted unredacted text are never written by this workflow.

## Combined spend insights

The insight engine combines imported transactions across cards and months, removes repeated overlapping rows, and calculates totals locally before any model is called. It reports monthly change, card/category/merchant concentration, forex fees, and foreign-currency spend.

```bash
.venv/bin/spend-tracker insights --months 6
```

Add local Ollama narration when you want explanations and suggested actions:

```bash
.venv/bin/spend-tracker insights --months 6 --ollama-model qwen2.5:7b
```

The prompt goes only to `127.0.0.1:11434` and contains the calculated aggregate snapshot, not PDFs, card numbers, contact details, or account identifiers. The model is instructed not to invent benefits or reward rates.

For comparisons such as “this card incurred high forex fees; use another owned card with a lower effective cost,” copy `card-policy.example.json`, enter terms you have verified, and set `verified` to `true` for those cards:

```bash
cp card-policy.example.json .private-spend-auditor/card-policy.json
.venv/bin/spend-tracker insights \
  --months 6 \
  --ollama-model qwen2.5:7b \
  --card-policy .private-spend-auditor/card-policy.json
```

Effective cost is calculated as forex markup minus foreign-spend reward rate. Reward caps, exclusions, GST, conversion rates, and current issuer terms still require verification; unverified policy entries never produce card-switch recommendations.

Render any saved insight JSON as an owner-only local HTML dashboard:

```bash
.venv/bin/spend-tracker render-insights \
  .private-spend-auditor/insights-ai-2026.json \
  --open
```

The report is self-contained and makes no network requests. It includes summary metrics, monthly trajectory, card/category/merchant rankings, reward points/cashback, forex fees, findings, actions, caveats, and a transaction explorer. Click a card such as `icici-amazon-pay` to view only that card’s purchases ordered largest first; category and merchant rankings are clickable too.

## UPI ingestion and dashboards

UPI ingestion recognizes only the audited HDFC and Canara alert templates. It requires an explicit debit phrase and rejects incoming credits, refunds, reversals, ATM/IMPS alerts, promotions, and unfamiliar layouts instead of guessing.

Validate all 2026 matching mail without saving, then perform the one-time historical import:

```bash
.venv/bin/spend-tracker upi-sync --after 2026/01/01 --max-messages 1000 --dry-run
.venv/bin/spend-tracker upi-sync --after 2026/01/01 --max-messages 1000
```

Each bank stores an incremental high-water mark. Later runs query only newer mail plus a 48-hour overlap; opaque Gmail message IDs prevent duplicates. Build the two additional self-contained dashboards with:

```bash
.venv/bin/spend-tracker build-dashboards --months 8 --open
```

This creates owner-only `upi-spends.html` and `combined-spends.html` files under `.private-spend-auditor/`. The UPI report has combined HDFC + Canara totals and clickable per-bank drilldowns. The combined report adds payment-rail and account filters. The existing credit-card report is neither overwritten nor merged.

```text
Gmail readonly
  ├─ statement PDFs ─> bank parsers ─> validation ─> encrypted CC rows ─┐
  └─ UPI alert bodies ─> debit-only gate ─> encrypted UPI rows ────────┼─> local aggregates
                                                                      ├─> credit-card dashboard
                                                                      ├─> UPI dashboard
                                                                      └─> combined dashboard
```

## Supported generic format

The text fixture format accepts metadata followed by pipe-delimited rows:

```text
Issuer: Example Bank
Statement Period: 01 Jul 2026 - 31 Jul 2026
Payment Due Date: 18 Aug 2026
Total Amount Due: INR 5,374.00

01 Jul 2026 | WWW SWIGGY IN | INR 549.00 | DR
```

CSV files require `date`, `description`, and `amount` columns. Optional columns are `direction` and `reference`.

## Privacy boundary

- By default, no statement text, transaction row, merchant, amount, card alias, report, or database payload is sent to a new third party.
- SQLite exposes file hashes, row relationships, and timestamps; statement and transaction payloads are encrypted with authenticated encryption.
- Raw files are read in place and are never copied or decrypted to a temporary file by the application.
- On macOS, PDF passwords, OAuth tokens, the database encryption key, and reminder credentials live in Keychain; other systems should supply equivalent OS-managed secrets.
- Logs and CLI output contain counts and validation outcomes, not transaction descriptions.
- Reports are self-contained local HTML with no external fonts, analytics, scripts, or network requests.
- Local notifications contain generic status only. Telegram and hosted-calendar delivery are not enabled by default.
- Optional Ollama calls use only `127.0.0.1`. Optional hosted Hermes insights are a separate, explicit privacy mode: the configured provider receives the documented aggregate context, never raw PDFs, email bodies, identifiers, or individual transaction rows.

### Default data flow

```text
Gmail ──read-only OAuth──> exact local filters ──> local parser
                                                   │
                                                   ▼
OS Keychain ──encryption key/passwords──> encrypted SQLite
                                                   │
                                                   ▼
                                    self-contained local dashboards
```

There is no application server, shared transaction database, Composio account, advertising SDK, product analytics endpoint, or cloud-model call in the default path.

## Weekly incremental scheduling

The local model is not the scheduler. The deterministic `scheduled-sync` command owns credit-card and incremental UPI ingestion, validation, encrypted persistence, dashboard regeneration, due-date checks, and a local job ledger. Either the operating system scheduler or a Hermes script-only cron job can invoke it weekly:

```bash
.venv/bin/spend-tracker scheduled-sync --max-messages 100 --months 8 --days 7 --notify
.venv/bin/spend-tracker jobs
```

Use `--profile axis-atlas` (or repeat `--profile`) to limit a scheduled run. Notifications contain only a generic “credit card payment due” message and relative day count; bank, card alias, amount, and account data remain out of notification payloads. Preview upcoming dates locally without sending notifications:

```bash
.venv/bin/spend-tracker due-reminders --days 7
```

The idempotent stages are:

```text
collect -> source/message dedupe -> parse -> debit/validation gate -> encrypt -> report -> remind
```

Each scheduled run writes terminal status to SQLite. Source hashes and Gmail message IDs make collection/import safe to retry after interruption. The recommended cadence is:

- Weekly: collect matching CC and UPI mail, import unseen sources, rebuild reports, and check due reminders.
- Monthly: reconcile provisional email-derived transactions against authoritative card/bank statements.

The bundled `scripts/hermes-weekly-spend-sync.sh` wrapper is designed for Hermes scheduling. It emits counts and completion state only and sends a generic macOS notification; transaction descriptions, amounts, account aliases, reminders, and dashboard contents are not included in that status. A Sunday 21:00 local job can be registered with:

```bash
cp scripts/hermes-weekly-spend-sync.sh ~/.hermes/scripts/
PROJECT_DIR="$(pwd)"
hermes cron create '0 21 * * 0' \
  --name 'Weekly private spend update' \
  --script hermes-weekly-spend-sync.sh \
  --no-agent \
  --deliver local \
  --workdir "$PROJECT_DIR"
```

See [Hermes integration](docs/hermes.md) before enabling the optional LLM insight skill. A hosted Hermes provider receives the documented aggregate context; keep `--no-agent` if that disclosure is not acceptable.

UPI email rows should be treated as provisional because alerts can be delayed, absent, or later reversed. A future bank-statement reconciliation stage should confirm them without counting the same spend twice.

Hermes can schedule the deterministic command in script-only/no-agent mode, which avoids putting transaction content into an agent conversation. The Hermes gateway and the computer must be running for scheduled work; guaranteed execution while a laptop is off requires an always-on local machine such as a home server.

Never use a hosted Hermes model to process raw financial data. Codex-backed inference is remote even when file and shell tools execute locally. The optional skill is constrained to the generated aggregate context; use a local model or keep `--no-agent` when even aggregate disclosure is unacceptable. Hermes also persists session history locally, so final scheduler output must remain status-only.

## Next build milestones

1. Validate every configured card parser against the full 2026 mailbox set and review warnings.
2. Add a review command/UI with provenance for uncertain rows.
3. Reconcile provisional UPI alerts against downloadable bank-account statements.
4. Detect reversal/refund alerts and link them to provisional UPI spends.
