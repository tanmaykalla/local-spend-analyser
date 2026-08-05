# Configuration

## Requirements

- Python 3.10 or newer recommended
- macOS Keychain for zero-file secret storage, or an OS-supplied `SPEND_TRACKER_KEY` elsewhere
- Gmail account containing statement or UPI alerts
- Optional local Ollama installation

## Install

```bash
git clone <your-repository-url> private-spend-auditor
cd private-spend-auditor
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/spend-tracker init
```

The database and reports live in `.private-spend-auditor/`, which is ignored by Git and created with owner-only permissions.

## Configure Gmail OAuth

1. Create a Google Cloud project and enable the Gmail API.
2. Configure the OAuth consent screen and add your Gmail address as a test user.
3. Create an OAuth client with application type **Desktop app**.
4. Download the client JSON outside this repository.
5. Authorize the read-only Gmail scope:

   ```bash
   .venv/bin/spend-tracker gmail-auth \
     --client-secret /path/outside/the/repository/desktop-oauth-client.json
   ```

The client file is read in place and never copied. The resulting token is stored in macOS Keychain. Gmail offers mailbox-wide `gmail.readonly`, not a sender-scoped permission; exact sender, subject, and filename checks are enforced locally.

## Configure statement passwords

List supported profiles and store one password per card:

```bash
.venv/bin/spend-tracker bank-profiles
.venv/bin/spend-tracker set-password axis-atlas
```

Repeat `set-password` for every card you own. The prompt is hidden and the value is stored in Keychain. Do not put a password, DOB, phone suffix, PAN, account number, or password-construction rule in shell commands, source code, tests, documentation, issues, Hermes prompts, skills, or memory.

Banks normally describe their password convention in the statement email. Construct the password yourself and store only the final value through the hidden prompt. Each supported profile uses one Keychain value; rerun `set-password` if it changes.

## Validate before importing

```bash
.venv/bin/spend-tracker gmail-sync --dry-run --max-messages 100
.venv/bin/spend-tracker upi-sync --after 2026/01/01 --max-messages 1000 --dry-run
```

Import only after every expected profile passes:

```bash
.venv/bin/spend-tracker gmail-sync --max-messages 100
.venv/bin/spend-tracker upi-sync --after 2026/01/01 --max-messages 1000
.venv/bin/spend-tracker build-dashboards
```

Change the first-run UPI date as needed. Later runs use per-bank high-water marks with an overlap and Gmail message-ID deduplication.

## Optional card policy and Ollama

```bash
cp card-policy.example.json .private-spend-auditor/card-policy.json
```

Enter only current terms you verified. Unverified values never produce card-switch recommendations. Ollama calls are hard-coded to `127.0.0.1`; raw PDFs are not sent to it.

## Before publishing a fork

```bash
git status --short --ignored
git grep -n -I -E '(/Users/|client_secret|refresh_token|access_token|BEGIN .*PRIVATE KEY)'
git ls-files '*.pdf' '*.db' '*.sqlite' '*.sqlite3' '.private-spend-auditor/*'
PYTHONWARNINGS=ignore .venv/bin/pytest -q
```

The second and third commands should return no personal paths, credentials, financial documents, databases, or private report artifacts. Synthetic test identifiers are intentionally fake.
