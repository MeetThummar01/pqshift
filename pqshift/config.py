"""Reads pqshift.toml, which says what each file protects and which algorithms to use."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

SENSITIVITIES = ("restricted", "confidential", "internal", "public")
EXPOSURES = ("external", "partner", "internal")
ENCRYPTION = ("ML-KEM-768", "ML-KEM-1024")
SIGNATURES = ("ML-DSA-65", "ML-DSA-87")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Asset:
    path: str
    data: str
    sensitivity: str
    protect_years: int
    exposure: str
    stored: bool
    owner: str
    declared: bool = True


@dataclass(frozen=True)
class Policy:
    encryption: str = "ML-KEM-768"
    signatures: str = "ML-DSA-65"
    quantum_year: int = 2035
    migration_years: int = 2


@dataclass(frozen=True)
class Project:
    root: Path
    source: tuple[str, ...]
    test_command: tuple[str, ...]
    policy: Policy
    assets: dict[str, Asset]

    @property
    def state_dir(self) -> Path:
        return self.root / ".pqshift"

    def asset(self, path: str) -> Asset:
        """Return what a file protects. Unlisted files count as the most sensitive kind."""
        return self.assets.get(path) or Asset(
            path=path,
            data="Not described in pqshift.toml",
            sensitivity="restricted",
            protect_years=10,
            exposure="external",
            stored=True,
            owner="Unassigned",
            declared=False,
        )


def _one_of(value, allowed, where: str):
    if value not in allowed:
        raise ConfigError(f"{where} is {value!r}. Use one of: {', '.join(allowed)}.")
    return value


def _asset(entry: dict) -> Asset:
    path = entry.get("path")
    if not path:
        raise ConfigError("Every [[asset]] needs a path.")
    years = entry.get("protect_years")
    if type(years) is not int or years < 0:
        raise ConfigError(f"protect_years for {path} must be a whole number, 0 or more.")
    if type(entry.get("stored", True)) is not bool:
        raise ConfigError(f"stored for {path} must be true or false.")
    return Asset(
        path=path,
        data=entry.get("data", path),
        sensitivity=_one_of(entry.get("sensitivity"), SENSITIVITIES, f"sensitivity for {path}"),
        protect_years=years,
        exposure=_one_of(entry.get("exposure"), EXPOSURES, f"exposure for {path}"),
        stored=entry.get("stored", True),
        owner=entry.get("owner", "Unassigned"),
    )


def load(root: Path | str) -> Project:
    root = Path(root).resolve()
    path = root / "pqshift.toml"
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"No pqshift.toml in {root}.") from None
    except tomllib.TOMLDecodeError as error:
        raise ConfigError(f"{path} is not valid TOML: {error}") from None

    project = raw.get("project", {})
    if not project.get("source") or not project.get("test_command"):
        raise ConfigError("[project] needs both source and test_command.")
    try:
        policy = Policy(**raw.get("policy", {}))
    except TypeError as error:
        raise ConfigError(f"Unknown setting in [policy]: {error}") from None
    _one_of(policy.encryption, ENCRYPTION, "policy.encryption")
    _one_of(policy.signatures, SIGNATURES, "policy.signatures")
    assets = [_asset(entry) for entry in raw.get("asset", [])]
    return Project(
        root=root,
        source=tuple(project["source"]),
        test_command=tuple(project["test_command"]),
        policy=policy,
        assets={asset.path: asset for asset in assets},
    )
