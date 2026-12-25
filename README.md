# pqshift

pqshift finds RSA and elliptic-curve encryption in banking code, ranks what to fix first, and has Claude draft the replacement. It tests each draft on a copy of the project. Nothing reaches your source files until a named person approves it.

The repo comes with a made-up bank to try it on. The bank has seven files with RSA or ECC written straight into them.

## Set it up

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), and Node.js 20 or newer.

```
npm ci --ignore-scripts
uv sync
```

Claude writes the drafts, and pqshift reaches it in one of two ways. If `ANTHROPIC_API_KEY` is set, it uses the API. Otherwise, if you have Claude Code installed, it uses that login. You can force one with `--ai api` or `--ai claude-code`. The API option also works with a browser sign-in:

```
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
```

## Use it

```
uv run pqshift web
```

Open http://127.0.0.1:8420. Pick a file, read why it ranks where it does, and ask for a draft. A draft usually takes a minute or two. Then read the diff and approve or reject it. If you reject it, your reason goes into the next draft.

The same steps work from a terminal:

```
uv run pqshift scan
uv run pqshift draft bank/kyc.py
uv run pqshift show <draft id>
uv run pqshift approve <draft id> --by "Your name"
uv run pqshift log
```

## How it works

**The scan.** [qScan](https://github.com/quantakrypto/pqc-tools), the scanner in pqc-tools, finds the lines. In version 0.12.0 it reports every Python RSA key as an encryption key and misses RSA-PSS signing, so pqshift reads the Python itself to work out what each key does. That changes the ranking. Someone can copy encrypted data today and decrypt it in ten years. Nobody can forge a signature until the quantum computer exists.

**The ranking.** Each file gets a score out of 100.

| Points | What they measure |
| --- | --- |
| 40 | How sensitive the data is |
| 35 | Whether the data must stay protected past the year RSA and ECC are expected to break. Signatures get 20 at most |
| 15 | Who can reach it |
| 10 | How serious qScan says the weakness is |

The weights are my judgement, not a standard. The sensitivity, years and reach come from `sample_bank/pqshift.toml`, which you write. A file you haven't described counts as restricted, so it can't slip to the bottom unnoticed. The default break year is 2035. [NIST IR 8547](https://nvlpubs.nist.gov/nistpubs/ir/2026/NIST.IR.8547.pdf), final since October 2026, deprecates RSA and ECC after 2030 and disallows them after 2035. That is a compliance date. Nobody knows when a quantum computer will actually break them, so set `quantum_year` earlier if you want more margin.

**The draft.** Claude gets the file, the scan results and the project files it imports. It has no tools and returns only text. The defaults are ML-KEM-768 for encryption and ML-DSA-65 for signatures. If you must meet CNSA 2.0, change them to ML-KEM-1024 and ML-DSA-87 in `pqshift.toml`.

**The checks.** A draft must pass all six, in this order. If one fails, Claude sees the error and tries again, up to three times.

1. It is valid Python.
2. Every public name keeps its signature, so other files can still call it.
3. It has no unexpected imports, and no file or process access.
4. New data uses the approved algorithms. RSA and ECC survive only in `_legacy_` functions that decrypt or verify.
5. qScan finds nothing outside those functions.
6. The project's own tests pass.

**The approval.** pqshift refuses if the source file or the draft changed after you read it. It then runs all six checks again and writes the file. Each decision goes into `.pqshift/log.jsonl`, where every line carries a hash of the one before it.

## Before you use this on real code

- **Old data stays exposed.** An upgraded file still reads old records with RSA. Those records are only safe once you re-encrypt them, and re-encrypting does nothing for copies someone already took.
- **The checks aren't a sandbox.** The tests run code that a model wrote, on your machine, as you. The checks block the obvious risks and hide your environment variables. For real code, run pqshift in a container or VM with no network.
- **Your code goes to Anthropic.** The file and the project files it imports are sent to Claude. Clear that with your bank first. Claude Opus 5.6 also requires 30-day data retention.
- **Reviewer names aren't verified.** Anyone at the keyboard can type any name. Someone who can write to the log can also rebuild its hashes. Connect both to your own sign-in and logging before you rely on them.
- **Good drafts need good tests.** The sample bank's tests cover tampering, wrong keys and old records. If your tests don't, a passing draft proves much less.
- **It drafts Python only.** The scan covers other languages, but you fix those by hand.
- **It doesn't do hybrid encryption.** Some European regulators prefer ML-KEM combined with a classical exchange. pqshift uses ML-KEM alone.

## Run the tests

```
uv run pytest
cd sample_bank && uv run --project .. python -m pytest
```

To start the demo over, delete `sample_bank/.pqshift` and run `git restore sample_bank/bank`.

## The keys in the test data

`sample_bank/tests/fixtures/legacy_records.json` contains private keys on purpose. I generated them for the made-up bank so the tests can open records saved before an upgrade. They protect nothing real. Never reuse them.

## License

[MIT](LICENSE). qScan is a separate package under Apache-2.0, and `npm ci` downloads it.
