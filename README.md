# pqshift

pqshift scans repositories for quantum-vulnerable cryptography and unprotected TLS runtimes, ranks what to fix first, and uses AI to draft replacements. It checks every draft on a temporary copy, and writes nothing to your source files until a named reviewer approves it.

The repository includes `sample_bank`, a 10-module Python bank app with RSA and ECC wired into passports, card numbers, payments, statements, partner keys, the audit log, and login tokens.

## Set it up

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), Node.js 20 or newer, and Git if you scan GitHub URLs.

```
uv sync
```

On the first scan, pqshift installs the pinned `@quantakrypto/qscan` package from [pqshift/qscan/package-lock.json](pqshift/qscan/package-lock.json) into `~/.pqshift` using `npm ci --ignore-scripts`.

AI reads flagged files during triage and writes replacement drafts. By default, pqshift uses the official Antigravity ACP runtime with your Google Account, and downloads the binary from the official ACP registry with SHA-256 verification on first setup if `agy` or T3 Code's cache is not already present:

```
uv run pqshift login
```

To use Claude, install [Claude Code](https://claude.com/claude-code) and run `uv run pqshift login --claude`, or set `ANTHROPIC_API_KEY`.

Open **Settings** on the page to sign in to either one and to choose which goes first. Antigravity goes first until you choose Claude. The choice is saved in `~/.pqshift/settings.json`. If the one you chose isn't signed in, pqshift uses the other and says so.

On the command line, `--ai antigravity` or `--ai claude` uses only that one, `--ai api` or `--ai claude-code` picks how to reach Claude, and `--ai off` only scans. Override the model with `--model` or `PQSHIFT_MODEL`. Every draft and decision records which AI and model wrote the code.

## Run in Docker

Run pqshift inside an isolated, read-only container with `qscan`, Node 24, Antigravity, and Claude Code pre-installed:

```
docker compose up --build
```

Without `PQSHIFT_WORKSPACE`, the container seeds an isolated copy of `sample_bank` inside a container-only `/workspace` volume so nothing on your host changes. Point at a real host repository when ready:

```
PQSHIFT_WORKSPACE=/path/to/repo docker compose up --build
```

For completely ephemeral testing with memory-only `/data` and `/workspace` storage, or to run the full `pytest` suite completely inside Docker:

```
docker compose --profile sandbox run --rm --service-ports sandbox
docker compose --profile test run --rm test
```

Open `http://127.0.0.1:8420`, open **Settings**, choose **Sign in to Antigravity** or **Sign in to Claude**, open the link in your own browser, sign in, and paste the code back into the page. The `pqshift-data` volume keeps both logins, your choice of AI, cloned GitHub repositories, and logs when the container is rebuilt. You can also sign in from a terminal with `docker compose exec pqshift pqshift login --no-browser`, or `pqshift login --claude`.

When approving edits on a bind-mounted Linux repository under `/workspace` where your host user ID differs from `1000`, pass matching build arguments so both `/data` and `/workspace` stay writable:

```
UID=$(id -u) GID=$(id -g) docker compose up --build
```

## Use it

Point pqshift at a local folder or a GitHub URL to open the review page at `http://127.0.0.1:8420`:

```
uv run pqshift sample_bank
uv run pqshift https://github.com/owner/project
```

The page shows one thing at a time, in four places:

- **For you**: your decisions, one question per screen. A number shows how many files wait for you. Answer each point, then approve the change or send it back to AI with an instruction.
- **For AI**: the next most important file, and one button that starts AI. While AI works, **Show the steps** opens each step as it happens: the files it reads, its thinking, the code it writes, and each check. The steps stay with the draft, so a reviewer can see how it was made.
- **Status**: how many files are safe, all the files, the tasks before the release, the dates and the record of decisions.
- **Settings**: the AI, the project, and the project tests.

**Do this later** moves a file to a separate list and changes nothing: the file still counts as not upgraded, your browser remembers it, and you can put it back.

The text on the page follows the rules of ASD-STE100 Simplified Technical English. `tests/test_page_text.py` checks sentence length, contractions, verb forms and some frequent words. It does not check the full STE dictionary. The AI gets the same rules for its notes, but its raw thinking and the output of other programs appear unchanged.

The same workflow runs in a terminal:

```
uv run pqshift setup
uv run pqshift login
uv run pqshift keygen --name "Your name"
uv run pqshift scan <target>
uv run pqshift scan <target> --fail-on fix-now
uv run pqshift export <target> --format cyclonedx --ai off -o cbom.json
uv run pqshift export <target> --format sarif --ai off -o pqshift.sarif
uv run pqshift plan <target> -o plan.md
uv run pqshift draft <target> --top 3 --run-tests
uv run pqshift migrate-draft <target> --file <path>
uv run pqshift show <target> <draft-id>
uv run pqshift approve <target> <draft-id> --by "Your name"
uv run pqshift reject <target> <draft-id> --by "Your name" --reason "Why"
uv run pqshift diff <target>
uv run pqshift reset <target>
uv run pqshift log <target>
```

For GitHub targets, pqshift clones into `~/.pqshift/repos` and stores state outside the clone so target repositories cannot ship pre-approved drafts or tamper with the log.

## Run in GitHub Actions

```yaml
name: pqshift
on: [pull_request]
jobs:
  pqc-gate:
    runs-on: ubuntu-latest
    permissions:
      security-events: write
      contents: read
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v5
      - run: uv sync
      - run: uv run pqshift export . --format sarif --ai off -o pqshift.sarif
      - uses: github/codeql-action/upload-sarif@v3
        if: always()
        with:
          sarif_file: pqshift.sarif
      - run: uv run pqshift scan . --ai off --fail-on fix-now
```

## How it works

**The scan.** [qScan](https://github.com/quantakrypto/pqc-tools) scans the tree while pqshift runs a second pass for patterns qScan misses, such as OpenPGP, Bouncy Castle, PyCryptodome, `@noble/curves`, `dalek`, and C Ed25519 calls, and filters out false DSA alarms on `ML-DSA`. For Python, an AST pass separates encryption, key agreement, and signing. For projects that rely on TLS, [platform.py](pqshift/platform.py) inspects `go.mod`, `Dockerfile`, Compose files, `package.json`, `pom.xml`, `build.gradle`, `Cargo.lock`, and `.csproj` files.

**Triage and ranking.** Each file gets a score out of 100 based on four factors:

| Points | What they measure |
| --- | --- |
| 40 | How sensitive the data is |
| 35 | Whether secrecy must outlast the break year, capped at 20 for signatures |
| 15 | Who can reach the endpoint |
| 10 | Severity of the worst finding |

You can override guesses in `pqshift.toml`. Undescribed files without filename clues default to restricted sensitivity so nothing drops to the bottom silently. The default break year is 2035, matching [NIST IR 8547](https://nvlpubs.nist.gov/nistpubs/ir/2026/NIST.IR.8547.pdf). When AI is enabled, it reads up to the 120 highest-risk files to describe what they protect and move third-party dependencies into the waiting list.

**Proposed RBI milestone tracking.** `pqshift scan`, `pqshift plan`, and the web review page also show progress against the RBI expert panel consultation proposals (December 2026): high-priority systems (`Fix now`) by `2028-12-31` and wider adoption (all other items) by `2029-12-31`. These dates are proposals, not final rules, and you can override them in `pqshift.toml` under `[milestones]` (`priority_deadline` and `final_deadline` in `YYYY-MM-DD`). Each milestone is marked `Done`, `On track`, `At risk`, or `Overdue` based on `policy.migration_years`.

**The draft and checks.** The model receives the target file, nearby callers and callees, and build files, with zero filesystem or shell tools enabled, then returns a replacement file and optional build dependency edits. Before anyone can approve a draft, pqshift runs automated checks in order:

1. Syntax validation, using AST for Python or language tools like `node`, `gofmt`, `javac`, `rustfmt`, `php`, and `ruby` when installed.
2. Public interface preservation so callers keep working.
3. Safety checks blocking unexpected imports, network or process calls, and unsafe build-file edits.
4. Replacement checks ensuring new data uses ML-KEM or ML-DSA and any remaining RSA or ECC code sits in legacy-only decryption or verification helpers.
5. A clean rescan of the file outside legacy helpers.
6. The project's own tests on a temporary copy, off by default unless you pass `--run-tests` or turn them on in **Settings** on the page.

**The approval.** Approval verifies that neither the draft nor the source file changed after review, re-runs the checks, writes atomically, and appends to a hash-chained `log.jsonl`. If you create an ML-DSA-65 reviewer key with `pqshift keygen --name "Your name"` (saved under `$PQSHIFT_HOME/reviewers/` with `0600` permissions on POSIX), approvals and rejections also carry the public key and an ML-DSA-65 signature over the entry's canonical JSON. Set `require_signed_approval = true` under `[policy]` in `pqshift.toml` to reject unsigned approvals.

## Limits to know before running on real bank code

- **Old records stay vulnerable.** Legacy readers keep RSA and ECC working for existing ciphertexts until you re-encrypt stored data. For already-upgraded Python files with `stored = true` in `pqshift.toml`, `pqshift migrate-draft <target> --file <path>` asks AI to draft a standalone migration script, runs static safety checks, and writes approved scripts under `<state>/migrations/` (never into your project source tree). pqshift never reads, writes, or runs migrations against your real stored data; you run the approved script yourself, starting with its default dry run.
- **Single-file drafting.** pqshift edits one source file plus build files per draft. Coupled files that share typed classical keys across modules still need coordinated changes noted in `before_release`.
- **Checks are not a sandbox.** Enabling `--run-tests` runs the target project's test suite and AI-written code on your machine. Run untrusted repositories inside an isolated VM or container.
- **Code goes to your AI provider.** Target files and related project files are sent to Google Antigravity or Anthropic unless you pass `--ai off`.
- **Approval signatures and log limits.** Without a key, anyone at the keyboard can enter any reviewer name. With an ML-DSA-65 key, a signature shows that the holder of the key approved, not who the person is, and deleting the last log entries is not detected unless the latest log hash is published somewhere else.

## Run the tests

```
uv run pytest
uv run --directory sample_bank --project .. python -m pytest
```

To print scanner precision, recall, and role accuracy across the 44 labelled samples in `tests/accuracy/`:

```
uv run python tests/accuracy/run.py
uv run pytest tests/test_accuracy.py
```

## Keys in the test data

`sample_bank/tests/fixtures/legacy_records.json` holds five test private keys generated for the sample app so tests can verify legacy decryption and signature verification. They protect nothing real.

## License

[MIT](LICENSE). qScan is licensed under Apache-2.0.
