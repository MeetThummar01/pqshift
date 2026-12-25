# pqshift

pqshift scans repositories for quantum-vulnerable cryptography and unprotected TLS runtimes, ranks what to fix first, and uses Claude to draft replacements. It checks every draft on a temporary copy, and writes nothing to your source files until a named reviewer approves it.

The repository includes `sample_bank`, a seven-file Python bank app with RSA and ECC wired into passports, card numbers, payments, statements, partner keys, the audit log, and login tokens.

## Set it up

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), Node.js 20 or newer, and Git if you scan GitHub URLs.

```
uv sync
```

On the first scan, pqshift installs the pinned `@quantakrypto/qscan` package from [pqshift/qscan/package-lock.json](pqshift/qscan/package-lock.json) into `~/.pqshift` using `npm ci --ignore-scripts`.

Claude reads flagged files during triage and writes replacement drafts. If `ANTHROPIC_API_KEY` or `ANTHROPIC_AUTH_TOKEN` is set, pqshift calls the Anthropic API. Otherwise, if Claude Code is installed, it uses that login. You can pick `--ai api`, `--ai claude-code`, or `--ai off` for scan and ranking without AI, and override the model with `--model` or `PQSHIFT_MODEL`.

## Use it

Point pqshift at a local folder or a GitHub URL to open the review page at `http://127.0.0.1:8420`:

```
uv run pqshift sample_bank
uv run pqshift https://github.com/owner/project
```

The same workflow runs in a terminal:

```
uv run pqshift scan <target>
uv run pqshift plan <target> -o plan.md
uv run pqshift draft <target> --top 3 --run-tests
uv run pqshift show <target> <draft-id>
uv run pqshift approve <target> <draft-id> --by "Your name"
uv run pqshift reject <target> <draft-id> --by "Your name" --reason "Why"
uv run pqshift diff <target>
uv run pqshift reset <target>
uv run pqshift log <target>
```

For GitHub targets, pqshift clones into `~/.pqshift/repos` and stores state outside the clone so target repositories cannot ship pre-approved drafts or tamper with the log.

## How it works

**The scan.** [qScan](https://github.com/quantakrypto/pqc-tools) scans the tree while pqshift runs a second pass for patterns qScan misses, such as OpenPGP, Bouncy Castle, PyCryptodome, `@noble/curves`, `dalek`, and C Ed25519 calls, and filters out false DSA alarms on `ML-DSA`. For Python, an AST pass separates encryption, key agreement, and signing. For projects that rely on TLS, [platform.py](pqshift/platform.py) inspects `go.mod`, `Dockerfile`, Compose files, `package.json`, `pom.xml`, `build.gradle`, `Cargo.lock`, and `.csproj` files.

**Triage and ranking.** Each file gets a score out of 100 based on four factors:

| Points | What they measure |
| --- | --- |
| 40 | How sensitive the data is |
| 35 | Whether secrecy must outlast the break year, capped at 20 for signatures |
| 15 | Who can reach the endpoint |
| 10 | Severity of the worst finding |

You can override guesses in `pqshift.toml`. Undescribed files without filename clues default to restricted sensitivity so nothing drops to the bottom silently. The default break year is 2035, matching [NIST IR 8547](https://nvlpubs.nist.gov/nistpubs/ir/2026/NIST.IR.8547.pdf). When AI is enabled, Claude reads up to the 120 highest-risk files to describe what they protect and move third-party dependencies into the waiting list.

**The draft and checks.** Claude receives the target file, nearby callers and callees, and build files, then returns a replacement file and optional build dependency edits. Before anyone can approve a draft, pqshift runs automated checks in order:

1. Syntax validation, using AST for Python or language tools like `node`, `gofmt`, `javac`, `rustfmt`, `php`, and `ruby` when installed.
2. Public interface preservation so callers keep working.
3. Safety checks blocking unexpected imports, network or process calls, and unsafe build-file edits.
4. Replacement checks ensuring new data uses ML-KEM or ML-DSA and any remaining RSA or ECC code sits in legacy-only decryption or verification helpers.
5. A clean rescan of the file outside legacy helpers.
6. The project's own tests on a temporary copy, off by default unless you pass `--run-tests` or tick the box in the web UI.

**The approval.** Approval verifies that neither the draft nor the source file changed after review, re-runs the checks, writes atomically, and appends to a hash-chained `log.jsonl`.

## Limits to know before running on real bank code

- **Old records stay vulnerable.** Legacy readers keep RSA and ECC working for existing ciphertexts until you re-encrypt stored data.
- **Single-file drafting.** pqshift edits one source file plus build files per draft. Coupled files that share typed classical keys across modules still need coordinated changes noted in `before_release`.
- **Checks are not a sandbox.** Enabling `--run-tests` runs the target project's test suite and AI-written code on your machine. Run untrusted repositories inside an isolated VM or container.
- **Code goes to Anthropic.** Target files and related project files are sent to Claude unless you pass `--ai off`.
- **Reviewer names are unverified.** Anyone at the keyboard can enter any name, and anyone with disk write access can rewrite `log.jsonl`.

## Run the tests

```
uv run pytest
uv run --directory sample_bank --project .. python -m pytest
```

## Keys in the test data

`sample_bank/tests/fixtures/legacy_records.json` holds five test private keys generated for the sample app so tests can verify legacy decryption and signature verification. They protect nothing real.

## License

[MIT](LICENSE). qScan is licensed under Apache-2.0.
