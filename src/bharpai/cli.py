"""Command line: run, verify, replay, actions-check, scout, site, keygen."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

from . import __version__, ledger
from .store import Store

ENV_NAMES = (ledger.SIGNING_KEY_ENV, "GEMINI_API_KEY", "BHARPAI_MODEL")


def load_dotenv(path: Path) -> None:
    """Read the few names we use from an ignored .env file. Values are never printed."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        name, sep, value = line.strip().partition("=")
        if sep and name in ENV_NAMES and name not in os.environ:
            os.environ[name] = value.strip().strip('"').strip("'")


def cmd_keygen(args: argparse.Namespace) -> int:
    env_path, pub_path = Path(args.env), Path(args.pub)
    existing = env_path.read_text(encoding="utf-8") if env_path.exists() else ""
    if f"{ledger.SIGNING_KEY_ENV}=" in existing:
        print(f"{env_path} already holds a signing key; not replacing it", file=sys.stderr)
        return 1
    seed = ledger.generate_seed_b64()
    public = ledger.public_b64(ledger.load_private_key(seed))
    fd = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as handle:
        handle.write(("" if existing.endswith("\n") or not existing else "\n")
                     + f"{ledger.SIGNING_KEY_ENV}={seed}\n")
    os.chmod(env_path, 0o600)
    keys = json.loads(pub_path.read_text(encoding="utf-8"))["keys"] if pub_path.exists() else []
    keys.append({"id": ledger.key_id(public), "alg": "ed25519", "public": public})
    pub_path.parent.mkdir(parents=True, exist_ok=True)
    pub_path.write_text(json.dumps({"keys": keys}, indent=1) + "\n", encoding="utf-8")
    print(f"private seed written to {env_path} (not shown); public key {ledger.key_id(public)} in {pub_path}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    data = Path(args.data)
    head = count = None
    summary = data / "site" / "summary.json"
    if summary.exists():
        # The run writes the ledger's length and last hash here too. A ledger cut short shows up.
        recorded = json.loads(summary.read_text(encoding="utf-8")).get("ledger", {})
        head, count = recorded.get("head"), recorded.get("receipts")
    try:
        report = ledger.verify_file(data / "ledger.jsonl", ledger.load_trusted(Path(args.keys)),
                                    expect_head=head, expect_count=count, whole_runs=True)
    except ledger.LedgerError as exc:
        print(f"LEDGER BROKEN: {exc}", file=sys.stderr)
        return 1
    # The last run signed a hash of the case file the page shows. Check the file is that one.
    cases = data / "site" / "cases.json"
    receipts = ledger.read(data / "ledger.jsonl")
    signed_state = ledger.signed_state(receipts)
    try:
        Store(data).check_state(signed_state)
    except ledger.LedgerError as exc:
        print(f"LEDGER BROKEN: {exc}", file=sys.stderr)
        return 1
    last = receipts[-1].body()["body"]
    signed = last.get("cases_sha256")
    tied = "the case file was not signed by this run"
    if signed is not None:
        if not cases.exists() or hashlib.sha256(cases.read_bytes()).hexdigest() != signed:
            print("LEDGER BROKEN: the case file is not the one the last run signed", file=sys.stderr)
            return 1
        tied = "the case file matches its signed hash"
    named = last.get("summary_sha256")
    if named is not None:
        from .run import runs_in, summary_sha256
        shown = json.loads(summary.read_text(encoding="utf-8")) if summary.exists() else {}
        runs = runs_in(receipts)
        if summary_sha256(shown) != named or shown.get("runs_total") != len(runs) or shown.get("runs") != runs[-72:]:
            print("LEDGER BROKEN: the summary is not the one the last run signed", file=sys.stderr)
            return 1
        tied += ", the summary matches its signed hash"
    tied += ", the state file matches its signed hash" if signed_state else ", the state file was not signed"
    print(f"ledger ok: {report.count} receipts, head {report.head[:16]}, keys {', '.join(report.keys) or 'none'}, {tied}")
    return 0


def _reader(readings: Path, data: Path, trusted: dict[str, str]):  # type: ignore[no-untyped-def]
    """The model reader. It reuses a stored answer only when a key we trust signed for it."""
    from . import reader as reader_mod
    receipts = []
    for folder in dict.fromkeys((readings, data)):
        found = ledger.read(folder / "ledger.jsonl")
        if found:
            ledger.verify_receipts(found, trusted)
        receipts += found
    return reader_mod.build(readings, trusted, receipts)


def cmd_run(args: argparse.Namespace) -> int:
    from . import casework, run as run_mod
    from . import reader as reader_mod
    try:
        keys = Path(args.keys)
        trusted = ledger.load_trusted(keys) if keys.exists() else {}
        reader = investigate = None
        if not args.no_model and os.environ.get("GEMINI_API_KEY"):
            own = ledger.public_b64(ledger.load_private_key())
            # Readings and findings depend only on the vendor's text, so two buyers can share them.
            shared, known = Path(args.readings_from or args.data), {**trusted, ledger.key_id(own): own}
            reader = _reader(shared, Path(args.data), known)
            investigate = casework.Casework(shared, known, ledgers=(Path(args.data),))
        run_mod.run(Path(args.data), Path(args.tenant), reader=reader, reader_budget=args.budget,
                    investigate=investigate, call_gap_s=reader_mod.CALL_GAP_S, trusted_keys=trusted)
    except ledger.LedgerError as exc:
        print(f"refusing to run: {exc}", file=sys.stderr)
        return 1
    return 0


def _logs(tenant: str) -> tuple[list[Path], list[tuple[str, str]]]:
    """The log files of the buyer named, or of every buyer profile under tenants/. A log is used
    only when its hash is the one a decision was signed with. Also says whose logs these are, so
    that one which was edited since is told apart from one that is not here."""
    from . import tenant as tenant_mod
    profiles = [Path(tenant)] if tenant else sorted(Path("tenants").glob("*.toml"))
    buyers = [tenant_mod.load(profile) for profile in profiles]
    found = [(s.evidence, (buyer.name, s.vendor)) for buyer in buyers for s in buyer.subscriptions
             if s.evidence and s.evidence.exists()]
    return [path for path, _whose in found], [whose for _path, whose in found]


def cmd_replay(args: argparse.Namespace) -> int:
    from . import registry, replay
    data = Path(args.data)
    logs, buyers = _logs(args.tenant)
    try:
        run_id, results = replay.replay(data, registry.load(), ledger.load_trusted(Path(args.keys)),
                                        Path(args.readings_from or args.data), logs, buyers)
    except ledger.LedgerError as exc:
        print(f"LEDGER BROKEN: {exc}", file=sys.stderr)
        return 1
    print(replay.report(run_id, results))
    if any(result.status == replay.DIFFERS for result in results):
        return 1
    missed = sum(result.status != replay.EXACT for result in results)
    if missed or not results:
        # A decision that was not worked out again must not look like a pass.
        print(f"{missed or 'no'} decision{'s' if missed != 1 else ''} could not be replayed", file=sys.stderr)
        return 2
    return 0


def cmd_actions_check(args: argparse.Namespace) -> int:
    from . import actions_check, registry
    github = next(vendor for vendor in registry.load() if vendor.id == "github")
    try:
        listing = actions_check.parse(Path(args.file).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, actions_check.ActionsFileError) as exc:
        print(f"cannot read {args.file}: {exc}", file=sys.stderr)
        return 1
    print(actions_check.report(listing, github))
    return 0


def _copy_buyer(data: Path, keys: Path, dest: Path) -> dict[str, str]:
    """Copy one buyer's run data into the site and say who the buyer is."""
    dest.mkdir(parents=True, exist_ok=True)
    for name in ("summary.json", "cases.json"):
        shutil.copyfile(data / "site" / name, dest / name)
    shutil.copyfile(data / "ledger.jsonl", dest / "ledger.jsonl")
    shutil.copyfile(keys, dest / "keys.json")
    tenant = json.loads((data / "site" / "summary.json").read_text(encoding="utf-8"))["tenant"]
    return {"name": str(tenant["name"]), "sample": bool(tenant["sample_evidence"])}


def cmd_site(args: argparse.Namespace) -> int:
    """Put the static dashboard and the latest run's data in one folder, ready to serve."""
    data, out, keys = Path(args.data), Path(args.out), Path(args.keys)
    if not (data / "site" / "summary.json").exists():
        print(f"no run data under {data}; run the agent first", file=sys.stderr)
        return 1
    shutil.copytree(Path(args.web), out, dirs_exist_ok=True)
    buyers = [{"id": "", "path": "data", **_copy_buyer(data, keys, out / "data")}]
    for item in args.extra or []:
        name, _, folder = item.partition("=")
        if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", name) or not folder:
            print(f"--extra wants name=folder with a short lower-case name, got {item!r}", file=sys.stderr)
            return 1
        if not (Path(folder) / "site" / "summary.json").exists():
            print(f"no run data under {folder}; leaving buyer {name!r} out of the site", file=sys.stderr)
            continue
        buyers.append({"id": name, "path": f"buyers/{name}",
                       **_copy_buyer(Path(folder), keys, out / "buyers" / name)})
    (out / "data" / "buyers.json").write_text(json.dumps({"buyers": buyers}, indent=1) + "\n", encoding="utf-8")
    print(f"site written to {out} for {len(buyers)} buyer profile(s); "
          f"serve it with: python -m http.server -d {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["scout"]:
        # The scout has its own arguments. It drafts a vendor for a person and is no part of a run.
        from . import scout
        load_dotenv(Path(".env"))
        return scout.main(argv[1:])
    parser = argparse.ArgumentParser(prog="bharpai", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    run_p = sub.add_parser("run", help="one unattended run")
    run_p.add_argument("--data", default="data", help="directory holding the ledger and snapshots")
    run_p.add_argument("--tenant", default="tenants/example.toml", help="the buyer's profile")
    run_p.add_argument("--no-model", action="store_true", help="read no write-up and investigate no case")
    run_p.add_argument("--budget", type=int, default=12, help="most model calls in one run")
    run_p.add_argument("--readings-from", default="", metavar="DIR",
                       help="share the model readings and findings kept under another data directory")
    run_p.add_argument("--keys", default="keys/ledger.pub.json",
                       help="public keys whose earlier receipts may already be in the ledger")
    run_p.set_defaults(func=cmd_run)

    verify_p = sub.add_parser("verify", help="check every hash link and signature in the ledger")
    verify_p.add_argument("--data", default="data")
    verify_p.add_argument("--keys", default="keys/ledger.pub.json")
    verify_p.set_defaults(func=cmd_verify)

    replay_p = sub.add_parser("replay", help="work out every decision in force again from stored inputs, "
                                             "with no network and no model, and compare")
    replay_p.add_argument("--data", default="data", help="directory holding the ledger and snapshots")
    replay_p.add_argument("--tenant", default="", help="the buyer's profile, for the buyer's log; "
                                                       "by default every profile under tenants/ is searched")
    replay_p.add_argument("--readings-from", default="", metavar="DIR",
                          help="the data directory that holds the model readings and findings, if it is another one")
    replay_p.add_argument("--keys", default="keys/ledger.pub.json")
    replay_p.set_defaults(func=cmd_replay)

    actions_p = sub.add_parser("actions-check", help="screen your own GitHub Actions runs for late starts; "
                                                     "a help for a person, never an input to a case")
    actions_p.add_argument("file", help="the actions-runs.csv that the case's command wrote")
    actions_p.set_defaults(func=cmd_actions_check)

    sub.add_parser("scout", help="draft the registry entry of a new vendor from its SLA page, for a person to approve",
                   add_help=False)

    site_p = sub.add_parser("site", help="assemble the static dashboard with the latest run data")
    site_p.add_argument("--data", default="data")
    site_p.add_argument("--web", default="web")
    site_p.add_argument("--keys", default="keys/ledger.pub.json")
    site_p.add_argument("--out", default="_site")
    site_p.add_argument("--extra", action="append", metavar="NAME=DIR",
                        help="another buyer's data directory to publish beside the first")
    site_p.set_defaults(func=cmd_site)

    key_p = sub.add_parser("keygen", help="make a ledger signing key")
    key_p.add_argument("--env", default=".env")
    key_p.add_argument("--pub", default="keys/ledger.pub.json")
    key_p.set_defaults(func=cmd_keygen)

    args = parser.parse_args(argv)
    load_dotenv(Path(".env"))
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
