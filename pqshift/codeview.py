"""Reads Python source to see how RSA and ECC keys are used.

qScan finds the lines. It can't always tell what a key is for: it reports every RSA
key as an encryption key, even one that only signs. That matters for ranking, because
encrypted data can be copied today and decrypted later, while a signature can't be
forged until the quantum computer exists. This module settles the question.
"""

import ast
from dataclasses import dataclass

ENCRYPTS, AGREES, SIGNS = "encryption", "key agreement", "signature"

ASYMMETRIC = "cryptography.hazmat.primitives.asymmetric"
CLASSICAL_MODULES = {"rsa", "ec", "dsa", "dh", "x25519", "x448", "ed25519", "ed448", "padding"}
FAMILY = {
    "rsa": "RSA", "padding": "RSA", "ec": "ECC", "dsa": "DSA", "dh": "Diffie-Hellman",
    "x25519": "X25519", "x448": "X448", "ed25519": "Ed25519", "ed448": "Ed448",
}
MODULE_ROLE = {
    "dsa": SIGNS, "ed25519": SIGNS, "ed448": SIGNS, "dh": AGREES, "x25519": AGREES, "x448": AGREES,
}
NAME_ROLE = {
    ("padding", "OAEP"): ENCRYPTS, ("padding", "PSS"): SIGNS,
    ("ec", "ECDSA"): SIGNS, ("ec", "ECDH"): AGREES,
}


@dataclass(frozen=True)
class Use:
    """One mention of a classical algorithm."""

    line: int
    module: str
    name: str
    scope: str  # dotted name of the function or class around it, or "" at the top level
    called: bool = False  # False for a type hint such as `-> padding.OAEP`

    @property
    def family(self) -> str:
        return FAMILY[self.module]


class _Reader(ast.NodeVisitor):
    def __init__(self):
        self.modules: dict[str, str] = {}
        self.names: dict[str, tuple[str, str]] = {}
        self.uses: list[Use] = []
        self.roles: set[str] = set()
        self.scope: list[str] = []
        self.calls: set[int] = set()

    def visit_ImportFrom(self, node):
        for item in node.names:
            local = item.asname or item.name
            if node.module == ASYMMETRIC and item.name in CLASSICAL_MODULES:
                self.modules[local] = item.name
            elif node.module and node.module.startswith(ASYMMETRIC + "."):
                module = node.module.removeprefix(ASYMMETRIC + ".")
                if module in CLASSICAL_MODULES:
                    self.names[local] = (module, item.name)

    def visit_Import(self, node):
        for item in node.names:
            module = item.name.removeprefix(ASYMMETRIC + ".")
            if module in CLASSICAL_MODULES and item.asname:
                self.modules[item.asname] = module

    def _scoped(self, node):
        self.scope.append(node.name)
        self.generic_visit(node)
        self.scope.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = _scoped

    def _resolve(self, node) -> tuple[str, str] | None:
        if isinstance(node, ast.Name):
            return self.names.get(node.id)
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in self.modules:
                return self.modules[node.value.id], node.attr
            full = ast.unparse(node)
            if full.startswith(ASYMMETRIC + "."):
                parts = full.removeprefix(ASYMMETRIC + ".").split(".")
                if len(parts) == 2 and parts[0] in CLASSICAL_MODULES:
                    return parts[0], parts[1]
        return None

    def _record(self, node):
        found = self._resolve(node)
        if found:
            self.uses.append(Use(node.lineno, *found, ".".join(self.scope), id(node) in self.calls))
            role = NAME_ROLE.get(found) or MODULE_ROLE.get(found[0])
            if role:
                self.roles.add(role)
        return found

    def visit_Name(self, node):
        self._record(node)

    def visit_Attribute(self, node):
        if not self._record(node):
            self.generic_visit(node)

    def visit_Call(self, node):
        self.calls.add(id(node.func))
        # PKCS#1 v1.5 padding is used for both jobs, so the method it is passed to decides.
        if isinstance(node.func, ast.Attribute):
            role = {"sign": SIGNS, "verify": SIGNS, "encrypt": ENCRYPTS, "decrypt": ENCRYPTS}.get(
                node.func.attr
            )
            arguments = [*node.args, *(k.value for k in node.keywords)]
            for part in (p for a in arguments for p in ast.walk(a)):
                if role and self._resolve(part) == ("padding", "PKCS1v15"):
                    self.roles.add(role)
        self.generic_visit(node)


def read(source: str) -> tuple[list[Use], set[str]]:
    """Return every use of a classical algorithm in the source, and what the keys do."""
    reader = _Reader()
    tree = ast.parse(source)
    # Imports first, so a use inside a function above a late import still resolves.
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            reader.visit_ImportFrom(node)
        elif isinstance(node, ast.Import):
            reader.visit_Import(node)
    reader.visit(tree)
    unique = {(u.line, u.module, u.name): u for u in reader.uses}
    return sorted(unique.values(), key=lambda u: u.line), reader.roles


def scope_at(source: str, line: int) -> str:
    """Return the dotted function or class name around a line, or the name assigned at top level."""
    best: list[str] = []

    def walk(node, names):
        nonlocal best
        for child in ast.iter_child_nodes(node):
            if not hasattr(child, "lineno") or not child.lineno <= line <= child.end_lineno:
                continue
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                best = [*names, child.name]
                walk(child, best)
            elif isinstance(child, ast.Assign) and not names and isinstance(child.targets[0], ast.Name):
                best = [child.targets[0].id]
            else:
                walk(child, names)

    walk(ast.parse(source), [])
    return ".".join(best)


def is_legacy(scope: str) -> bool:
    """True for code set aside to read old records: `_legacy_...`, `LEGACY_...` or `_Legacy...`."""
    return any(part.lstrip("_").lower().startswith("legacy") for part in scope.split(".") if part)
