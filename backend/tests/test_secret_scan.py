"""The secret scanner really finds secrets (LS-24).

Fake secrets are assembled at run time, so none appears in the repository.
"""

import base64
import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "secret_scan.py"
_spec = importlib.util.spec_from_file_location("secret_scan", SCRIPT)
assert _spec and _spec.loader
secret_scan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(secret_scan)


def _jwt(role: str) -> str:
    def part(data: dict[str, str]) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")

    return f"{part({'alg': 'HS256', 'typ': 'JWT'})}.{part({'role': role, 'iss': 'x'})}.{'s' * 30}"


def kinds(text: str) -> list[str]:
    return list(secret_scan.findings_in(text))


def test_finds_each_kind_of_secret() -> None:
    samples = {
        "Anthropic API key": "key = " + "sk-" + "ant-" + "a1" * 20,
        "Supabase secret key": "SUPABASE_SECRET_KEY=" + "sb_" + "secret_" + "z9" * 10,
        "Private key block": "-----BEGIN " + "PRIVATE KEY-----",
        "AWS access key": "AKIA" + "ABCDEFGHIJKLMNOP",
        "Database URL with password": "postgresql://" + "app:hunter2" + "@db.example.com:5432/x",
        "JWT secret assignment": "SUPABASE_JWT_SECRET=" + "q" * 32,
        "Supabase service-role JWT": "token " + _jwt("service_role"),
    }
    for kind, text in samples.items():
        assert kinds(text) == [kind], kind


def test_ignores_what_is_meant_to_be_public() -> None:
    assert kinds(_jwt("anon")) == []  # the publishable key the app ships
    assert kinds("postgresql://postgres:postgres@127.0.0.1:5432/postgres") == []
    assert kinds("DATABASE_URL=postgresql://postgres.<ref>:<password>@host/db") == []
    assert kinds("ANTHROPIC_API_KEY=") == []


def test_the_scan_never_prints_the_secret(tmp_path: Path, capsys: object) -> None:
    value = "sk-" + "ant-" + "b2" * 20
    (tmp_path / "bundle.js").write_text(f"const k = '{value}';", encoding="utf-8")
    results = secret_scan.scan_directory(tmp_path)
    assert results == ["bundle.js: Anthropic API key"]
    assert value not in "".join(results)
