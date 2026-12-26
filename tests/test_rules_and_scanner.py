from pqshift import codeview, config, rules, scanner


def test_combine_keeps_extra_rules_when_qscan_also_finds_something():
    qscan_hit = scanner.Finding("Pay.java", 2, "java-rsa", "RSA", "kem", "high", "RSA", "KeyPairGenerator.getInstance(\"RSA\")")
    extra_hit = scanner.Finding("Pay.java", 10, "pqshift-algorithm-name", "Classical signature", "signature", "medium", "Sig", '"SHA256withRSA"')
    combined = scanner._combine([qscan_hit], [extra_hit], "code")
    assert [f.rule for f in combined] == ["java-rsa", "pqshift-algorithm-name"]


def test_pqc_name_and_block_comments_do_not_false_positive(tmp_path):
    (tmp_path / "app.js").write_text("/* ML-KEM-768 */\nconst xml_dsa = 1;\n")
    read = scanner._read(tmp_path, "app.js", 40)
    assert read.pqc is None
    assert rules.PQC_NAME.search("xml_dsa") is None
    assert rules.PQC_NAME.search("ML-DSA-65") is not None
    assert rules.PQC_NAME.search("X25519MLKEM768") is not None
    assert rules.PQC_NAME.search("SecP256r1MLKEM768") is not None
    assert rules.PQC_NAME.search("x25519_mlkem768") is not None


def test_single_file_source_walks_and_scans_asymmetric_import(tmp_path):
    (tmp_path / "app").mkdir()
    target_file = tmp_path / "app/seal.py"
    target_file.write_text(
        "from cryptography.hazmat.primitives import asymmetric\n"
        "def sign(key, data, h):\n"
        "    return key.sign(data, asymmetric.padding.PSS(asymmetric.padding.MGF1(h), 32), h)\n"
    )
    proj = config.Project(tmp_path, ("app/seal.py",), (), config.Policy(), {}, name="single")
    report = scanner.survey(proj)
    assert report.files == 1
    assert len(report.sites) == 1 and report.sites[0].draftable and report.sites[0].roles == [rules.SIGNS]


def test_extra_ignores_block_comments(tmp_path):
    code = "/*\nimport java.security.interfaces.RSAPublicKey;\n*/\nclass Safe {}\n"
    assert scanner._extra("Safe.java", code) == []


def test_codeview_handles_asymmetric_module_import():
    source = (
        "from cryptography.hazmat.primitives import asymmetric\n"
        "def sign(d, h):\n"
        "    k = asymmetric.rsa.generate_private_key(65537, 2048)\n"
        "    return k.sign(d, asymmetric.padding.PSS(asymmetric.padding.MGF1(h), 32), h)\n"
    )
    uses, roles = codeview.read(source)
    assert uses and roles == {rules.SIGNS}


def test_python_site_respects_wait_and_key_actions():
    source = (
        "from cryptography.hazmat.primitives.asymmetric import rsa\n"
        "def _legacy_hint(x: rsa.RSAPublicKey | None = None):\n    pass\n"
    )
    finding = scanner.Finding("x.py", 5, "pem-private-key", "RSA", "kem", "high", "Private key", "BEGIN RSA PRIVATE KEY")
    site = scanner._python_site("x.py", [finding], source)
    assert site is not None and site.action == rules.KEY and not site.draftable


def test_rescan_cleans_stale_done_and_connection_sites(tmp_path):
    (tmp_path / "app.go").write_text('package main\nimport "net/http"\nfunc f() { http.Get("https://x") }\n')
    (tmp_path / "go.mod").write_text("module x\n\ngo 1.21\n")
    project = config.load(tmp_path)
    report = scanner.survey(project)
    assert any(s.path == "go.mod" and s.connection for s in report.sites)

    (tmp_path / "go.mod").write_text("module x\n\ngo 1.24\n")
    scanner.rescan(project, report, "go.mod")
    assert not any(s.path == "go.mod" for s in report.sites)
    assert any(f.file == "go.mod" and f.rule == "runtime-go" for f in report.done)


def test_scanner_preserves_glob_strings_and_ignores_inline_pqc_comments(tmp_path):
    (tmp_path / "glob_and_rsa.js").write_text(
        'const a = "src/**/*.js";\n'
        'const b = require("crypto");\n'
        'const c = "test/**/*.js";\n'
        'import { ed25519 } from "@noble/curves/ed25519"; // migrate to ML-KEM-768 later\n'
    )
    read = scanner._read(tmp_path, "glob_and_rsa.js", 500)
    assert read.pqc is None
    assert any(f.rule == "pqshift-noble-curves" for f in read.extra)

    (tmp_path / "doc.py").write_text('"""Mention ML-KEM-768 in docstring only."""\nfrom Crypto.PublicKey import RSA\n')
    py_read = scanner._read(tmp_path, "doc.py", 200)
    assert py_read.pqc is None
    assert any(f.rule == "pqshift-pycryptodome" for f in py_read.extra)


def test_codeview_annassign_and_rust_impl_legacy():
    src = "LEGACY_KEY: bytes = b'123'\n"
    assert codeview.scope_at(src, 1) == "LEGACY_KEY"
    assert codeview.in_legacy(["impl LegacySigner {", "    fn verify(&self) {}", "}"], 2)
