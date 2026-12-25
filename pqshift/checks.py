"""Checks a drafted file before anyone is asked to approve it.

Everything runs against a temporary copy of the project. The static checks come first,
because the last ones execute code that a model wrote.
"""

import ast
import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from pqshift import codeview
from pqshift.config import Project
from pqshift.scanner import ScanError, Site, run_qscan

TEST_TIMEOUT = 180
SKIP = shutil.ignore_patterns(".git", ".venv", "node_modules", "__pycache__", ".pytest_cache", ".pqshift")
SAFE_IMPORTS = {"base64", "hashlib", "hmac", "json", "secrets", "struct", "typing", "collections", "dataclasses"}
BANNED_CALLS = {"eval", "exec", "compile", "__import__", "open", "getattr", "setattr", "globals", "vars"}
PQC_CLASSES = {
    "ML-KEM-768": "MLKEM768PrivateKey", "ML-KEM-1024": "MLKEM1024PrivateKey",
    "ML-DSA-65": "MLDSA65PrivateKey", "ML-DSA-87": "MLDSA87PrivateKey",
}
# The only environment variables the tests get. API keys and other secrets stay out.
KEEP_ENV = {"PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR", "HOME", "LANG"}


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool
    detail: str


def _interface(source: str) -> dict[str, str]:
    """Public functions, classes and constants that other files may rely on."""
    found = {}

    def add(node, prefix=""):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not node.name.startswith("_") or node.name == "__init__":
                found[prefix + node.name] = ast.unparse(node.args)
        elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
            found[prefix + node.name] = "class"
            for child in node.body:
                add(child, f"{prefix}{node.name}.")
        elif isinstance(node, ast.Assign) and not prefix:
            for target in node.targets:
                if isinstance(target, ast.Name) and not target.id.startswith("_"):
                    found[target.id] = "constant"

    for node in ast.parse(source).body:
        add(node)
    return found


def check_interface(before: str, after: str) -> Check:
    name = "Other code can still call it"
    old, new = _interface(before), _interface(after)
    broken = [f"{key}({value})" for key, value in old.items() if new.get(key) != value]
    if broken:
        return Check(name, False, "Changed or removed: " + ", ".join(broken))
    return Check(name, True, f"All {len(old)} public names keep the same signature.")


def _imports(tree: ast.AST) -> set[str]:
    modules = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules |= {item.name for item in node.names}
        elif isinstance(node, ast.ImportFrom):
            modules.add("." * node.level + (node.module or ""))
    return modules


def check_safe(before: str, after: str) -> Check:
    """Refuse code that reaches for files, processes or packages the original didn't use."""
    name = "No unexpected imports or calls"
    tree = ast.parse(after)
    allowed = _imports(ast.parse(before))
    problems = []
    for module in sorted(_imports(tree) - allowed):
        if module == "os" or module.split(".")[0] in SAFE_IMPORTS | {"cryptography"}:
            continue
        problems.append(f"imports {module}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
            if f"{node.func.id}(" not in before:
                problems.append(f"calls {node.func.id}() on line {node.lineno}")
        if isinstance(node, ast.Import):
            # `import os as x` would hide later uses of os from the check below.
            problems += [f"renames os on line {node.lineno}" for i in node.names if i.name == "os" and i.asname]
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            problems += [f"imports os.{i.name}" for i in node.names if i.name != "urandom"]
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) == "os" and node.attr != "urandom":
            if f"os.{node.attr}" not in before:
                problems.append(f"uses os.{node.attr} on line {node.lineno}")
        if isinstance(node, ast.Attribute) and node.attr.startswith("__") and f".{node.attr}" not in before:
            problems.append(f"uses {node.attr} on line {node.lineno}")
    if problems:
        return Check(name, False, "; ".join(problems))
    return Check(name, True, "Only the original imports, the cryptography package and basic helpers.")


def check_replacement(project: Project, site: Site, after: str) -> Check:
    """New data must use the approved algorithms. RSA and ECC may only read old records."""
    name = "RSA and ECC no longer protect new data"
    uses, _ = codeview.read(after)
    problems = [
        f"line {use.line} still uses {use.module}.{use.name} outside a _legacy_ function"
        for use in uses
        if not codeview.is_legacy(use.scope)
    ]
    tree = ast.parse(after)
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and codeview.is_legacy(node.name):
            for call in ast.walk(node):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute):
                    if call.func.attr in {"sign", "encrypt", "generate_private_key", "generate", "generate_key"}:
                        problems.append(
                            f"{node.name} calls {call.func.attr}() on line {call.lineno}, "
                            "but legacy code may only decrypt or verify"
                        )

    # Look at real attribute and name nodes, so mentioning ML-KEM in a comment doesn't count.
    names = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    names |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    needed = []
    if site.harvestable:
        needed.append(project.policy.encryption)
        problems += [f"never calls {m}()" for m in ("encapsulate", "decapsulate") if m not in names]
    if codeview.SIGNS in site.roles:
        needed.append(project.policy.signatures)
    problems += [f"does not generate a {alg} key" for alg in needed if PQC_CLASSES[alg] not in names]
    if problems:
        return Check(name, False, "; ".join(problems))
    kept = sorted({use.family for use in uses})
    tail = f" {' and '.join(kept)} remains only to read old records." if kept else " No RSA or ECC is left."
    return Check(name, True, f"New data uses {' and '.join(needed)}.{tail}")


def check_rescan(copy: Path, project: Project, site: Site, after: str) -> Check:
    name = "qScan agrees"
    try:
        findings = [f for f in run_qscan(copy, project.source) if f.file == site.path]
    except ScanError as error:
        return Check(name, False, str(error))
    left = [f for f in findings if not codeview.is_legacy(codeview.scope_at(after, f.line))]
    if left:
        return Check(name, False, "; ".join(f"line {f.line}: {f.message}" for f in left))
    if findings:
        lines = ", ".join(str(f.line) for f in findings)
        return Check(name, True, f"What it still finds is in code that reads old records, at line {lines}.")
    return Check(name, True, "No findings left in this file.")


def check_tests(copy: Path, project: Project) -> Check:
    name = "The project's tests pass"
    command = [part.replace("{python}", sys.executable) for part in project.test_command]
    env = {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV}
    env |= {"PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        result = subprocess.run(
            command, cwd=copy, env=env, stdin=subprocess.DEVNULL, capture_output=True,
            text=True, encoding="utf-8", errors="replace", timeout=TEST_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        return Check(name, False, f"The tests did not finish within {TEST_TIMEOUT} seconds.")
    except OSError as error:
        return Check(name, False, f"Could not start the tests: {error}")
    output = (result.stdout + result.stderr).strip()
    if result.returncode:
        return Check(name, False, output[-6000:] or f"Exit code {result.returncode}")
    return Check(name, True, output.splitlines()[-1] if output else "Exit code 0")


def run_original_tests(project: Project) -> Check:
    """Run the tests on an unchanged copy, so a draft isn't blamed for an old failure."""
    with tempfile.TemporaryDirectory(prefix="pqshift-", ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / "project"
        shutil.copytree(project.root, copy, ignore=SKIP)
        return check_tests(copy, project)


def run_all(project: Project, site: Site, before: str, after: str) -> list[Check]:
    """Run every check in order and stop at the first failure."""
    try:
        ast.parse(after)
    except (SyntaxError, ValueError) as error:
        return [Check("It is valid Python", False, str(error))]
    results = [Check("It is valid Python", True, "Parsed without errors.")]
    for check in (
        lambda: check_interface(before, after),
        lambda: check_safe(before, after),
        lambda: check_replacement(project, site, after),
    ):
        results.append(check())
        if not results[-1].passed:
            return results

    with tempfile.TemporaryDirectory(prefix="pqshift-", ignore_cleanup_errors=True) as folder:
        copy = Path(folder) / "project"
        shutil.copytree(project.root, copy, ignore=SKIP)
        (copy / site.path).write_text(after, encoding="utf-8", newline="")
        results.append(check_rescan(copy, project, site, after))
        if results[-1].passed:
            results.append(check_tests(copy, project))
    return results
