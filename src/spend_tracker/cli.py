from __future__ import annotations

import argparse
import contextlib
import getpass
import io
import json
import os
import re
import sys
import webbrowser
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .crypto import Cipher, KeyUnavailable, get_or_create_key
from .bank_profiles import BANK_PROFILES, get_profile
from .gmail import GmailIntegrationError, authorize_gmail, build_gmail_service, sync_gmail
from .fixtures import create_gmail_fixture
from .insights import (
    InsightError,
    build_cc_activity_snapshot,
    build_combined_snapshot,
    build_spend_snapshot,
    build_upi_snapshot,
    load_card_policy,
    ollama_spend_insights,
)
from .redaction import FixtureAuditError, audit_fixture
from .reminders import collect_due_reminders, send_local_notifications
from .report import render_insights_file
from .activity_report import write_activity_report
from .upi import UPI_EMAIL_PROFILES, create_upi_fixture, discover_upi_templates, sync_upi
from .secrets import KeychainSecretStore, SecretUnavailable, statement_password_account
from .service import import_statement
from .storage import DuplicateImport, Repository


def default_db_path() -> Path:
    configured = os.environ.get("SPEND_TRACKER_DB")
    if configured:
        return Path(configured).expanduser()
    return Path.cwd() / ".private-spend-auditor" / "tracker.db"


def open_repository(path: Path, create_key: bool = False) -> Repository:
    return Repository(path, Cipher(get_or_create_key(create=create_key)))


def format_money(amount_minor: int, currency: str = "INR") -> str:
    return f"{currency} {amount_minor / 100:,.2f}"


def _write_private_json(path: Path, value) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, ensure_ascii=False)
    os.chmod(path, 0o600)
    return path


def command_init(args: argparse.Namespace) -> int:
    repository = open_repository(args.db, create_key=True)
    repository.close()
    print(f"Initialized encrypted local store at {args.db}")
    return 0


def command_import(args: argparse.Namespace) -> int:
    password: Optional[str] = None
    if args.ask_password:
        password = getpass.getpass("PDF password: ")

    repository = open_repository(args.db)
    try:
        statement_id, statement, issues = import_statement(
            repository,
            path=args.path,
            account_alias=args.account,
            password=password,
            ollama_model=args.ollama_model,
        )
    finally:
        repository.close()

    print(f"Imported statement {statement_id}: {statement.source_name}")
    print(f"Transactions: {len(statement.transactions)}")
    print(f"Validation issues: {len(issues)}")
    for issue in issues:
        print(f"  [{issue.severity}] {issue.code}: {issue.message}")
    return 0 if not any(issue.severity == "error" for issue in issues) else 2


def command_list(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    try:
        statements = repository.list_statements()
    finally:
        repository.close()

    if not statements:
        print("No statements imported.")
        return 0
    for statement_id, statement, issue_count in statements:
        period = f"{statement.period_start or '?'} to {statement.period_end or '?'}"
        print(
            f"{statement_id}: {statement.account_alias} | {period} | "
            f"{len(statement.transactions)} transactions | {issue_count} issues"
        )
    return 0


def command_summary(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    try:
        statements = repository.list_statements()
    finally:
        repository.close()

    selected = next((item for item in statements if item[0] == args.statement_id), None)
    if not selected:
        print(f"Statement {args.statement_id} was not found", file=sys.stderr)
        return 1

    _, statement, issue_count = selected
    totals = defaultdict(int)
    credits = 0
    debits = 0
    review_count = 0
    for transaction in statement.transactions:
        if transaction.direction == "credit":
            credits += transaction.amount_minor
        else:
            debits += transaction.amount_minor
            totals[transaction.category] += transaction.amount_minor
        if transaction.category == "Uncategorized" or transaction.confidence < 0.75:
            review_count += 1

    print(f"Statement {args.statement_id}: {statement.account_alias}")
    print(f"Period: {statement.period_start or '?'} to {statement.period_end or '?'}")
    print(f"Due: {statement.due_date or '?'}")
    if statement.total_due_minor is not None:
        print(f"Total due: {format_money(statement.total_due_minor, statement.currency)}")
    print(f"Debits: {format_money(debits, statement.currency)}")
    print(f"Credits: {format_money(credits, statement.currency)}")
    print("Categories:")
    for category, amount in sorted(totals.items(), key=lambda item: item[1], reverse=True):
        print(f"  {category}: {format_money(amount, statement.currency)}")
    print(f"Needs category review: {review_count}")
    print(f"Validation issues: {issue_count}")
    return 0


def command_demo(args: argparse.Namespace) -> int:
    from .webapp import run_demo

    run_demo(port=args.port, open_browser=args.open)
    return 0


def command_bank_profiles(args: argparse.Namespace) -> int:
    for profile in BANK_PROFILES:
        print(f"{profile.profile_id}: {profile.bank} {profile.variant} | {profile.sender}")
    return 0


def command_set_password(args: argparse.Namespace) -> int:
    profile = get_profile(args.profile_id)
    if not profile:
        raise ValueError(f"Unknown bank profile: {args.profile_id}")
    first = getpass.getpass(f"Statement password for {profile.bank} {profile.variant}: ")
    second = getpass.getpass("Confirm password: ")
    if first != second:
        raise ValueError("Passwords did not match")
    KeychainSecretStore().set(statement_password_account(profile.profile_id), first)
    print(f"Stored statement password for {profile.profile_id} in macOS Keychain")
    return 0


def command_gmail_auth(args: argparse.Namespace) -> int:
    authorize_gmail(args.client_secret, KeychainSecretStore())
    print("Stored read-only Gmail OAuth token in macOS Keychain")
    return 0


def command_gmail_sync(args: argparse.Namespace) -> int:
    secret_store = KeychainSecretStore()
    service = build_gmail_service(secret_store)
    repository = open_repository(args.db)
    try:
        results = sync_gmail(
            repository,
            service,
            secret_store,
            dry_run=args.dry_run,
            max_messages_per_profile=args.max_messages,
            profile_ids=args.profile,
            refresh_existing=args.refresh,
        )
    finally:
        repository.close()

    if not results:
        print("No new matching statement attachments found.")
        return 0
    failed = False
    grouped = defaultdict(list)
    for result in results:
        grouped[(result.profile_id, result.status)].append(result)
    for (profile_id, status), group in sorted(grouped.items()):
        details = [f"statements={len(group)}"]
        transaction_total = sum(item.transaction_count or 0 for item in group)
        issue_total = sum(item.issue_count or 0 for item in group)
        if transaction_total:
            details.append(f"transactions={transaction_total}")
        if issue_total:
            details.append(f"issues={issue_total}")
        errors = sorted({item.error for item in group if item.error})
        if errors:
            details.append(errors[0])
        print(f"{profile_id}: {status} | {' | '.join(details)}")
        if status in {"missing_password", "needs_parser_or_review"}:
            failed = True
    return 2 if failed else 0


def default_fixture_path(profile_id: str) -> Path:
    private_root = Path.cwd() / ".private-spend-auditor"
    fixture_root = private_root / "fixtures"
    private_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    fixture_root.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(private_root, 0o700)
    os.chmod(fixture_root, 0o700)
    return fixture_root / f"{profile_id}.structure.txt"


def command_make_fixture(args: argparse.Namespace) -> int:
    profile = get_profile(args.profile_id)
    if not profile:
        raise ValueError(f"Unknown bank profile: {args.profile_id}")
    secret_store = KeychainSecretStore()
    service = build_gmail_service(secret_store)
    output = args.output or default_fixture_path(profile.profile_id)
    path, audit = create_gmail_fixture(
        service,
        secret_store,
        profile,
        output,
        max_messages=args.max_messages,
    )
    print(f"Created audited fixture: {path}")
    print(
        f"Audit passed | lines={audit.line_count} | characters={audit.character_count} | "
        f"placeholders={sum(audit.placeholder_counts.values())}"
    )
    return 0


def command_audit_fixture(args: argparse.Namespace) -> int:
    value = args.path.read_text(encoding="utf-8")
    audit = audit_fixture(value)
    print(
        f"{'PASS' if audit.passed else 'FAIL'} | lines={audit.line_count} | "
        f"characters={audit.character_count} | placeholders={sum(audit.placeholder_counts.values())}"
    )
    if audit.failures:
        print("Failures: " + ", ".join(audit.failures))
    return 0 if audit.passed else 2


def command_insights(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    try:
        statements = [item[1] for item in repository.list_statements()]
    finally:
        repository.close()
    policy = load_card_policy(args.card_policy)
    snapshot = build_spend_snapshot(statements, months=args.months, card_policy=policy)
    analysis = None
    if args.ollama_model:
        print(
            f"Generating insights locally with {args.ollama_model}; large models may take several minutes...",
            file=sys.stderr,
            flush=True,
        )
        analysis = ollama_spend_insights(
            snapshot,
            args.ollama_model,
            timeout_seconds=args.ollama_timeout,
            max_output_tokens=args.ollama_max_tokens,
        )
    print(json.dumps({"metrics": snapshot, "analysis": analysis}, indent=2))
    return 0


def command_due_reminders(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    try:
        statements = [item[1] for item in repository.list_statements()]
    finally:
        repository.close()
    reminders = collect_due_reminders(statements, within_days=args.days)
    if not reminders:
        print("No upcoming card payments in the selected window.")
        return 0
    for reminder in reminders:
        print(
            f"{reminder.account_alias}: due {reminder.due_date.isoformat()} | "
            f"{format_money(reminder.amount_minor)} | days={reminder.days_remaining}"
        )
    if args.notify:
        delivered = send_local_notifications(reminders)
        print(f"Delivered {delivered} generic local notification(s).")
    return 0


def command_jobs(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    try:
        rows = repository.recent_jobs(limit=args.limit)
    finally:
        repository.close()
    if not rows:
        print("No scheduled job runs recorded.")
        return 0
    for row in rows:
        print(
            f"{row['id']}: {row['job_name']} | {row['status']} | "
            f"started={row['started_at']} | finished={row['finished_at'] or '-'} | {row['detail']}"
        )
    return 0


def _count_new_cc_statements(output: str) -> int:
    return sum(
        int(value)
        for value in re.findall(
            r"^[^:\n]+:\s+(?:imported|refreshed)\s+\|\s+statements=(\d+)",
            output,
            flags=re.M,
        )
    )


def command_scheduled_sync(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    job_id = repository.start_job("gmail-sync")
    repository.close()
    try:
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            sync_exit = command_gmail_sync(args)
        cc_output = captured.getvalue()
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            upi_exit = command_upi_sync(args)
        upi_output = captured.getvalue()
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            reminder_exit = command_due_reminders(args)
        captured = io.StringIO()
        with contextlib.redirect_stdout(captured):
            dashboard_exit = command_build_dashboards(args)
        cc_new = _count_new_cc_statements(cc_output)
        upi_new = sum(int(value) for value in re.findall(r"new_spends=(\d+)", upi_output))
        terminal_status = (
            "completed"
            if sync_exit == 0
            and upi_exit == 0
            and reminder_exit == 0
            and dashboard_exit == 0
            else "partial"
        )
        detail = (
            f"cc_sync_exit={sync_exit}; upi_sync_exit={upi_exit}; "
            f"reminder_exit={reminder_exit}; dashboard_exit={dashboard_exit}"
        )
    except Exception:
        repository = open_repository(args.db)
        try:
            repository.finish_job(job_id, "failed", "scheduled command raised an error")
        finally:
            repository.close()
        raise
    repository = open_repository(args.db)
    try:
        repository.finish_job(job_id, terminal_status, detail)
    finally:
        repository.close()
    print(
        f"Weekly spend update: {terminal_status} | new_cc_statements={cc_new} | "
        f"new_upi_spends={upi_new} | dashboards=week,month,ytd"
    )
    return 0 if terminal_status == "completed" else 2


def command_render_insights(args: argparse.Namespace) -> int:
    output = args.output or args.path.with_suffix(".html")
    path = render_insights_file(args.path, output)
    print(f"Created local insight report: {path}")
    if args.open:
        webbrowser.open(path.resolve().as_uri())
    return 0


def command_upi_discover(args: argparse.Namespace) -> int:
    service = build_gmail_service(KeychainSecretStore())
    templates = discover_upi_templates(service, after=args.after, max_messages=args.max_messages)
    if not templates:
        print("No HDFC/Canara UPI subject templates found.")
        return 0
    for sender, subject, count in templates:
        print(f"{count:4d} | {sender} | {subject}")
    return 0


def command_make_upi_fixture(args: argparse.Namespace) -> int:
    profile = next(item for item in UPI_EMAIL_PROFILES if item.profile_id == args.profile)
    output = args.output or default_fixture_path(profile.profile_id)
    path = create_upi_fixture(
        build_gmail_service(KeychainSecretStore()), profile, output, after=args.after
    )
    print(f"Created audited UPI fixture: {path}")
    return 0


def command_upi_sync(args: argparse.Namespace) -> int:
    profile_ids = (
        args.upi_profile if hasattr(args, "upi_profile") else getattr(args, "profile", None)
    )
    repository = open_repository(args.db)
    try:
        results = sync_upi(
            repository,
            build_gmail_service(KeychainSecretStore()),
            after=args.after,
            max_messages_per_profile=args.max_messages,
            dry_run=args.dry_run,
            profile_ids=profile_ids,
        )
    finally:
        repository.close()
    failed = False
    for result in results:
        print(
            f"{result.profile_id}: {'validated' if args.dry_run else 'synced'} | "
            f"new_spends={result.imported} | existing={result.already_imported} | "
            f"rejected_non_spends={result.rejected} | failures={result.failed}"
        )
        failed = failed or result.failed > 0
    return 2 if failed else 0


def command_build_dashboards(args: argparse.Namespace) -> int:
    repository = open_repository(args.db)
    try:
        statements = [item[1] for item in repository.list_statements()]
        upi_transactions = repository.list_upi_transactions()
    finally:
        repository.close()
    output_dir = args.output_dir
    snapshots = {"cc": {}, "upi": {}, "combined": {}}
    for period in ("week", "month", "ytd"):
        snapshots["cc"][period] = build_cc_activity_snapshot(
            statements, months=args.months, period=period
        )
        snapshots["upi"][period] = build_upi_snapshot(
            upi_transactions, months=args.months, period=period
        )
        snapshots["combined"][period] = build_combined_snapshot(
            statements, upi_transactions, months=args.months, period=period
        )

    insight_path = output_dir / "hermes-insights.json"
    insight_views = {}
    if insight_path.exists():
        try:
            insight_views = json.loads(insight_path.read_text(encoding="utf-8")).get("views", {})
        except (OSError, json.JSONDecodeError, AttributeError):
            insight_views = {}

    context_views = {
        kind: {
            period: {key: value for key, value in snapshot.items() if key != "transactions"}
            for period, snapshot in periods.items()
        }
        for kind, periods in snapshots.items()
    }
    _write_private_json(
        output_dir / "hermes-insight-context.json",
        {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "privacy": "Aggregates only; no individual transaction rows or source documents.",
            "views": context_views,
        },
    )
    generated = []
    for period in ("week", "month", "ytd"):
        generated.append(write_activity_report(
            {"metrics": snapshots["cc"][period], "analysis": insight_views.get("cc", {}).get(period)},
            output_dir / f"cc-spends-{period}.html",
        ))
        generated.append(write_activity_report(
            {"metrics": snapshots["upi"][period], "analysis": insight_views.get("upi", {}).get(period)},
            output_dir / f"upi-spends-{period}.html",
        ))
        generated.append(write_activity_report(
            {"metrics": snapshots["combined"][period], "analysis": insight_views.get("combined", {}).get(period)},
            output_dir / f"combined-spends-{period}.html",
        ))
    # Stable aliases point to the most useful default: year to date.
    upi_path = write_activity_report(
        {"metrics": snapshots["upi"]["ytd"], "analysis": insight_views.get("upi", {}).get("ytd")},
        output_dir / "upi-spends.html",
    )
    combined_path = write_activity_report(
        {"metrics": snapshots["combined"]["ytd"], "analysis": insight_views.get("combined", {}).get("ytd")},
        output_dir / "combined-spends.html",
    )
    generated.extend((upi_path, combined_path))
    print(f"Created {len(generated)} local dashboards in {output_dir}")
    print("Views: credit-card, UPI, and combined × last-7-days, month-to-date, and YTD.")
    print("Existing AI credit-card dashboard was not changed.")
    if args.open:
        webbrowser.open((output_dir / "combined-spends-ytd.html").resolve().as_uri())
    return 0


def _validate_hermes_insights(value) -> None:
    if not isinstance(value, dict) or not isinstance(value.get("views"), dict):
        raise ValueError("Hermes insights must contain a views object")
    for kind in ("cc", "upi", "combined"):
        periods = value["views"].get(kind)
        if not isinstance(periods, dict):
            raise ValueError(f"Hermes insights are missing {kind} views")
        for period in ("week", "month", "ytd"):
            analysis = periods.get(period)
            if not isinstance(analysis, dict) or not isinstance(analysis.get("summary"), str):
                raise ValueError(f"Hermes insights are missing {kind}.{period}.summary")
            if len(analysis["summary"]) > 600:
                raise ValueError("Hermes insight summaries must be at most 600 characters")
            for field in ("findings", "actions"):
                if not isinstance(analysis.get(field), list) or len(analysis[field]) > 5:
                    raise ValueError(f"{kind}.{period}.{field} must contain at most five items")
                for item in analysis[field]:
                    required = ("title", "evidence") if field == "findings" else ("action", "reason")
                    if not isinstance(item, dict) or not all(
                        isinstance(item.get(key), str) and len(item[key]) <= 500
                        for key in required
                    ):
                        raise ValueError(f"Invalid item in {kind}.{period}.{field}")


def command_apply_hermes_insights(args: argparse.Namespace) -> int:
    if args.path.stat().st_size > 500_000:
        raise ValueError("Hermes insights exceed the 500 KB limit")
    value = json.loads(args.path.read_text(encoding="utf-8"))
    _validate_hermes_insights(value)
    _write_private_json(args.output_dir / "hermes-insights.json", value)
    args.open = False
    command_build_dashboards(args)
    print("Applied validated Hermes insights to all local dashboards.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="spend-tracker", description="Local-first credit-card statement auditor"
    )
    parser.add_argument("--db", type=Path, default=default_db_path())
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Create the local encrypted store")
    init_parser.set_defaults(handler=command_init)

    import_parser = subparsers.add_parser("import", help="Import a statement file")
    import_parser.add_argument("path", type=Path)
    import_parser.add_argument("--account", required=True, help="Local alias, such as personal-card")
    import_parser.add_argument(
        "--ask-password", action="store_true", help="Prompt securely for a PDF password"
    )
    import_parser.add_argument(
        "--ollama-model",
        help="Use this local Ollama model only for merchants not matched by local rules",
    )
    import_parser.set_defaults(handler=command_import)

    list_parser = subparsers.add_parser("list", help="List imported statements")
    list_parser.set_defaults(handler=command_list)

    summary_parser = subparsers.add_parser("summary", help="Show one statement summary")
    summary_parser.add_argument("statement_id", type=int)
    summary_parser.set_defaults(handler=command_summary)

    demo_parser = subparsers.add_parser("demo", help="Open the local multi-file review demo")
    demo_parser.add_argument("--port", type=int, default=8765)
    demo_parser.add_argument("--open", action="store_true", help="Open the demo in a browser")
    demo_parser.set_defaults(handler=command_demo)

    profiles_parser = subparsers.add_parser("bank-profiles", help="List configured statement profiles")
    profiles_parser.set_defaults(handler=command_bank_profiles)

    password_parser = subparsers.add_parser(
        "set-password", help="Store one statement password in macOS Keychain"
    )
    password_parser.add_argument("profile_id", choices=[item.profile_id for item in BANK_PROFILES])
    password_parser.set_defaults(handler=command_set_password)

    gmail_auth_parser = subparsers.add_parser(
        "gmail-auth", help="Authorize direct read-only Gmail access"
    )
    gmail_auth_parser.add_argument("--client-secret", type=Path, required=True)
    gmail_auth_parser.set_defaults(handler=command_gmail_auth)

    gmail_sync_parser = subparsers.add_parser(
        "gmail-sync", help="Discover and import matching Gmail statement attachments"
    )
    gmail_sync_parser.add_argument(
        "--dry-run", action="store_true", help="Parse and validate without saving statements"
    )
    gmail_sync_parser.add_argument("--max-messages", type=int, default=24)
    gmail_sync_parser.add_argument(
        "--refresh", action="store_true", help="Reparse and replace already-imported sources"
    )
    gmail_sync_parser.add_argument(
        "--profile",
        action="append",
        choices=[item.profile_id for item in BANK_PROFILES],
        help="Sync only this profile; repeat to select multiple profiles",
    )
    gmail_sync_parser.set_defaults(handler=command_gmail_sync)

    fixture_parser = subparsers.add_parser(
        "make-fixture", help="Create an audited PII-redacted fixture from the newest matching Gmail PDF"
    )
    fixture_parser.add_argument("profile_id", choices=[item.profile_id for item in BANK_PROFILES])
    fixture_parser.add_argument("--output", type=Path)
    fixture_parser.add_argument("--max-messages", type=int, default=24)
    fixture_parser.set_defaults(handler=command_make_fixture)

    audit_parser = subparsers.add_parser(
        "audit-fixture", help="Check a redacted fixture for possible data leakage"
    )
    audit_parser.add_argument("path", type=Path)
    audit_parser.set_defaults(handler=command_audit_fixture)

    insights_parser = subparsers.add_parser(
        "insights", help="Analyze combined multi-card spend with optional local Ollama narration"
    )
    insights_parser.add_argument("--months", type=int, default=6)
    insights_parser.add_argument(
        "--ollama-model", help="Generate grounded narrative insights using loopback-only Ollama"
    )
    insights_parser.add_argument(
        "--ollama-timeout", type=int, default=600, help="Local model timeout in seconds"
    )
    insights_parser.add_argument(
        "--ollama-max-tokens", type=int, default=768, help="Maximum generated insight tokens"
    )
    insights_parser.add_argument(
        "--card-policy", type=Path, help="Verified local card benefit and forex policy JSON"
    )
    insights_parser.set_defaults(handler=command_insights)

    reminder_parser = subparsers.add_parser(
        "due-reminders", help="List upcoming due dates and optionally send generic local notifications"
    )
    reminder_parser.add_argument("--days", type=int, default=7)
    reminder_parser.add_argument("--notify", action="store_true")
    reminder_parser.set_defaults(handler=command_due_reminders)

    jobs_parser = subparsers.add_parser("jobs", help="List recent scheduler job runs")
    jobs_parser.add_argument("--limit", type=int, default=20)
    jobs_parser.set_defaults(handler=command_jobs)

    scheduled_parser = subparsers.add_parser(
        "scheduled-sync", help="Scheduler-safe Gmail sync followed by local due-date checks"
    )
    scheduled_parser.add_argument("--max-messages", type=int, default=24)
    scheduled_parser.add_argument("--refresh", action="store_true")
    scheduled_parser.add_argument(
        "--profile",
        action="append",
        choices=[item.profile_id for item in BANK_PROFILES],
    )
    scheduled_parser.add_argument("--days", type=int, default=7)
    scheduled_parser.add_argument("--notify", action="store_true")
    scheduled_parser.add_argument("--months", type=int, default=8)
    scheduled_parser.add_argument(
        "--output-dir", type=Path, default=Path.cwd() / ".private-spend-auditor"
    )
    scheduled_parser.add_argument("--after", default="2026/01/01")
    scheduled_parser.add_argument(
        "--upi-profile",
        action="append",
        choices=[item.profile_id for item in UPI_EMAIL_PROFILES],
    )
    scheduled_parser.set_defaults(handler=command_scheduled_sync, dry_run=False, open=False)

    report_parser = subparsers.add_parser(
        "render-insights", help="Render insight JSON as a private local HTML dashboard"
    )
    report_parser.add_argument("path", type=Path)
    report_parser.add_argument("--output", type=Path)
    report_parser.add_argument("--open", action="store_true")
    report_parser.set_defaults(handler=command_render_insights)

    upi_discover_parser = subparsers.add_parser(
        "upi-discover", help="List sanitized HDFC/Canara UPI sender and subject templates"
    )
    upi_discover_parser.add_argument("--after", default="2026/01/01")
    upi_discover_parser.add_argument("--max-messages", type=int, default=500)
    upi_discover_parser.set_defaults(handler=command_upi_discover)

    upi_fixture_parser = subparsers.add_parser(
        "make-upi-fixture", help="Create a PII-redacted fixture from a matching UPI alert"
    )
    upi_fixture_parser.add_argument(
        "profile", choices=[item.profile_id for item in UPI_EMAIL_PROFILES]
    )
    upi_fixture_parser.add_argument("--after", default="2026/01/01")
    upi_fixture_parser.add_argument("--output", type=Path)
    upi_fixture_parser.set_defaults(handler=command_make_upi_fixture)

    upi_sync_parser = subparsers.add_parser(
        "upi-sync", help="Import HDFC and Canara UPI debit alerts from Gmail"
    )
    upi_sync_parser.add_argument(
        "--after", default="2026/01/01", help="First-run Gmail lower bound (YYYY/MM/DD)"
    )
    upi_sync_parser.add_argument("--max-messages", type=int, default=1000)
    upi_sync_parser.add_argument("--dry-run", action="store_true")
    upi_sync_parser.add_argument(
        "--profile",
        action="append",
        choices=[item.profile_id for item in UPI_EMAIL_PROFILES],
    )
    upi_sync_parser.set_defaults(handler=command_upi_sync)

    dashboard_parser = subparsers.add_parser(
        "build-dashboards", help="Build separate UPI and combined CC + UPI local dashboards"
    )
    dashboard_parser.add_argument("--months", type=int, default=8)
    dashboard_parser.add_argument(
        "--output-dir", type=Path, default=Path.cwd() / ".private-spend-auditor"
    )
    dashboard_parser.add_argument("--open", action="store_true")
    dashboard_parser.set_defaults(handler=command_build_dashboards)

    apply_insights_parser = subparsers.add_parser(
        "apply-hermes-insights",
        help="Validate Hermes insight JSON and rebuild all local dashboards",
    )
    apply_insights_parser.add_argument("path", type=Path)
    apply_insights_parser.add_argument("--months", type=int, default=8)
    apply_insights_parser.add_argument(
        "--output-dir", type=Path, default=Path.cwd() / ".private-spend-auditor"
    )
    apply_insights_parser.set_defaults(handler=command_apply_hermes_insights)
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (
        KeyUnavailable,
        SecretUnavailable,
        GmailIntegrationError,
        InsightError,
        FixtureAuditError,
        DuplicateImport,
        FileNotFoundError,
        RuntimeError,
        ValueError,
    ) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
