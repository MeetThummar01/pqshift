"""Command line entry point: pqshift scan | draft | show | approve | reject | log | web"""

import argparse
import sys

from pqshift import config, drafter, ranking, review, scanner


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="pqshift", description=__doc__.split(":")[0])
    parser.add_argument("--project", default="sample_bank", help="folder with a pqshift.toml (default: sample_bank)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("scan", help="find RSA and ECC and rank what to fix first")
    draft = commands.add_parser("draft", help="have Claude draft a replacement and test it")
    draft.add_argument("path", help="file from the scan, such as bank/kyc.py")
    draft.add_argument("--ai", default="auto", choices=["auto", "api", "claude-code"])
    for name, text in (("show", "print a draft's diff and checks"), ("approve", "apply a draft"), ("reject", "turn a draft down")):
        command = commands.add_parser(name, help=text)
        command.add_argument("draft_id")
        if name != "show":
            command.add_argument("--by", required=True, help="your name, for the log")
        if name == "reject":
            command.add_argument("--reason", required=True)
    commands.add_parser("log", help="print every draft and decision")
    web = commands.add_parser("web", help="open the review page on this computer")
    web.add_argument("--port", type=int, default=8420)
    web.add_argument("--ai", default="auto", choices=["auto", "api", "claude-code"])
    args = parser.parse_args(argv)
    try:
        return _run(args)
    except (config.ConfigError, scanner.ScanError, drafter.DraftError, review.ReviewError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1


def _run(args) -> int:
    project = config.load(args.project)
    reviews = review.Reviews(project)

    if args.command == "scan":
        for item in ranking.rank(project, scanner.scan(project)):
            band = "Upgraded" if item.site.legacy_only else item.band
            print(f"{item.score:>3}  {band:<9} {item.site.path:<24} {', '.join(item.site.algorithms):<5} {item.asset.data}")
            for part in item.parts:
                print(f"       {part.points:>2}/{part.out_of:<3} {part.label}: {part.reason}")
        return 0

    if args.command == "draft":
        site = find_site(project, args.path)
        before = review.read_source(project, site.path)
        name, ask = drafter.choose_source(args.ai)
        last = reviews.latest(site.path)
        reason = last["reason"] if last and last["status"] == review.REJECTED else ""
        result = drafter.write_draft(project, site, before, ask, name, reason, progress=lambda m: print(f"{m}..."))
        record = reviews.save(site, before, result)
        _print_checks(record)
        print(f"\nDraft {record['id']} is {record['status']}. Read it with: pqshift show {record['id']}")
        return 0 if record["status"] == review.READY else 1

    if args.command == "show":
        record = reviews.get(args.draft_id)
        print(review.diff(record))
        print(f"\n{record['summary']}")
        for title, key in (("Look closely at", "look_closely_at"), ("Before release", "before_release")):
            if record[key]:
                print(f"\n{title}:")
                print("\n".join(f"- {line}" for line in record[key]))
        print()
        _print_checks(record)
        return 0

    if args.command == "approve":
        record = reviews.get(args.draft_id)
        if not sys.stdin.isatty():
            raise review.ReviewError("Approval needs a person at the keyboard. Run this in a terminal.")
        print(review.diff(record))
        if input(f"\nApply this to {record['path']}? Type yes: ").strip().lower() != "yes":
            print("Nothing was changed.")
            return 1
        reviews.approve(args.draft_id, args.by, record["after_sha256"])
        print(f"Applied to {record['path']}.")
        return 0

    if args.command == "reject":
        reviews.reject(args.draft_id, args.by, args.reason)
        print("Rejected. The next draft will be told why.")
        return 0

    if args.command == "log":
        entries, intact = reviews.history()
        for entry in entries:
            print(f"{entry['time']}  {entry['event']:<21} {entry['path']:<24} {entry['by']}  {entry['draft']}")
        print("The log is intact." if intact else "WARNING: someone has edited the log.")
        return 0 if intact else 1

    from pqshift.web.app import serve

    serve(project, args.port, args.ai)
    return 0


def find_site(project: config.Project, path: str) -> scanner.Site:
    """Return the scanned file at this path, if a draft makes sense for it."""
    path = path.replace("\\", "/")
    for site in scanner.scan(project):
        if site.path == path:
            if site.legacy_only:
                raise review.ReviewError(f"{path} is already upgraded. It only uses the old algorithm to read old records.")
            if not site.draftable:
                raise review.ReviewError(f"{path} isn't Python, so it needs a manual fix.")
            return site
    raise review.ReviewError(f"The scan found nothing to fix in {path}.")


def _print_checks(record: dict) -> None:
    for check in record["checks"]:
        print(f"{'PASS' if check['passed'] else 'FAIL'}  {check['name']}: {check['detail']}")


if __name__ == "__main__":
    sys.exit(main())
