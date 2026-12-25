"""Runs qScan from pqc-tools and groups what it finds into one item per file."""

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from pqshift import codeview
from pqshift.config import Project

QSCAN = Path(__file__).resolve().parent.parent / "node_modules/@quantakrypto/qscan/dist/cli.js"


class ScanError(Exception):
    pass


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    algorithm: str
    category: str
    severity: str
    message: str
    snippet: str


@dataclass
class Site:
    """One file that needs work, with everything found in it."""

    path: str
    findings: list[Finding]
    algorithms: list[str]
    roles: list[str]
    legacy_only: bool = False
    draftable: bool = field(default=False)

    @property
    def harvestable(self) -> bool:
        """True if someone can copy the data now and decrypt it later."""
        return bool({codeview.ENCRYPTS, codeview.AGREES} & set(self.roles))


CATEGORY_ROLE = {
    "kem": codeview.ENCRYPTS, "key-exchange": codeview.AGREES, "signature": codeview.SIGNS,
}
SEVERITIES = ("critical", "high", "medium", "low", "info")


def run_qscan(root: Path, source: tuple[str, ...]) -> list[Finding]:
    """Scan the source folders under root and return qScan's findings, unchanged."""
    node = shutil.which("node")
    if not node:
        raise ScanError("Node.js 20 or newer is needed to run qScan.")
    if not QSCAN.exists():
        raise ScanError(f"qScan is not installed. Run `npm ci` in {QSCAN.parents[4]}.")
    findings = []
    for folder in source:
        if not (root / folder).exists():
            raise ScanError(f"The source folder {folder} does not exist in {root}.")
        # A project can't switch off its own checks with a qScan config file.
        result = subprocess.run(
            [node, str(QSCAN), str(root / folder), "--format", "json", "--no-config-file"],
            capture_output=True, text=True, encoding="utf-8", timeout=300,
        )
        # Exit 1 means "found something". Anything above that is a real failure.
        if result.returncode > 1:
            raise ScanError(f"qScan failed: {result.stderr.strip() or result.returncode}")
        try:
            report = json.loads(result.stdout)
        except json.JSONDecodeError:
            raise ScanError(f"qScan returned something other than JSON: {result.stderr.strip()}") from None
        for item in report["findings"]:
            location = item["location"]
            inside = location["file"].replace("\\", "/")
            findings.append(
                Finding(
                    file=(Path(folder) / inside).as_posix(),
                    line=location["line"],
                    rule=item["ruleId"],
                    algorithm=item.get("algorithm") or "Unknown",
                    category=item["category"],
                    severity=item["severity"],
                    message=item["message"],
                    snippet=location.get("snippet", ""),
                )
            )
    return findings


def scan(project: Project) -> list[Site]:
    """Return one Site per file that qScan or our own reader found classical crypto in."""
    by_file: dict[str, list[Finding]] = {}
    for finding in run_qscan(project.root, project.source):
        by_file.setdefault(finding.file, []).append(finding)

    python_files = {
        path.relative_to(project.root).as_posix()
        for folder in project.source
        for path in (project.root / folder).rglob("*.py")
        if "__pycache__" not in path.parts
    }
    sites = []
    for path in sorted(python_files | by_file.keys()):
        site = _site(project, path, by_file.get(path, []))
        if site:
            sites.append(site)
    return sites


def _site(project: Project, path: str, findings: list[Finding]) -> Site | None:
    algorithms = {f.algorithm for f in findings}
    roles = {CATEGORY_ROLE[f.category] for f in findings if f.category in CATEGORY_ROLE}
    if not path.endswith(".py"):
        return Site(path, _ordered(findings), sorted(algorithms), sorted(roles)) if findings else None

    source = (project.root / path).read_text(encoding="utf-8")
    try:
        uses, seen_roles = codeview.read(source)
    except SyntaxError:
        return Site(path, _ordered(findings), sorted(algorithms), sorted(roles)) if findings else None

    lines = source.splitlines()
    reported = {f.line for f in findings}
    for use in uses:
        decides_role = (use.module, use.name) in codeview.NAME_ROLE or use.name == "PKCS1v15"
        if use.line in reported or not use.called or not decides_role:
            continue
        findings.append(
            Finding(
                file=path, line=use.line, rule="pqshift-padding-or-curve-use", algorithm=use.family,
                category="signature" if codeview.SIGNS in seen_roles else "kem", severity="high",
                message=f"Uses {use.name} with a classical {use.family} key.",
                snippet=lines[use.line - 1].strip(),
            )
        )
        reported.add(use.line)
    if not findings:
        return None
    if uses:
        algorithms = {use.family for use in uses}
    legacy_only = all(codeview.is_legacy(codeview.scope_at(source, f.line)) for f in findings)
    return Site(
        path, _ordered(findings), sorted(algorithms), sorted(seen_roles or roles),
        legacy_only=legacy_only, draftable=not legacy_only,
    )


def _ordered(findings: list[Finding]) -> list[Finding]:
    return sorted(findings, key=lambda f: (f.line, f.rule))
