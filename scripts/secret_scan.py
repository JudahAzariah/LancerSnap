"""Secret scan for LancerSnap (LS-24; SDD §5.7, POLICY secret handling).

Looks for credentials in:

* every file tracked by git (the current tree);
* the whole git history (every added line of every commit), so a secret that
  was committed and later removed is still found;
* optionally, a built app bundle directory (`--bundle DIR`, for example the
  output of `npx expo export --platform web`), which is what users download.

It prints only where a finding is and what kind it is, never the value.
Exit code 1 if anything is found.

Expected and not secret: the Supabase project URL and the publishable
(anon) key, which the mobile app must ship (they only allow what row-level
security allows); and the throwaway test database URL
`postgresql://postgres:postgres@127.0.0.1...`.

Usage: python scripts/secret_scan.py [--bundle DIR]
"""

import argparse
import base64
import json
import re
import subprocess
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATTERNS: dict[str, re.Pattern[str]] = {
    "Anthropic API key": re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}"),
    "Supabase secret key": re.compile(r"sb_secret_[A-Za-z0-9_\-]{10,}"),
    "Private key block": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |)PRIVATE KEY-----"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Database URL with password": re.compile(r"postgres(?:ql)?://[^:\s/'\"]+:[^@\s'\"]+@[^\s'\"]+"),
    "JWT secret assignment": re.compile(r"SUPABASE_JWT_SECRET\s*=\s*['\"]?[A-Za-z0-9+/=_\-]{16,}"),
}
JWT = re.compile(r"eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}")

ALLOWED_DATABASE_URLS = re.compile(
    r"postgres(?:ql)?://(?:postgres:postgres@127\.0\.0\.1|user:password@|USER:PASSWORD@"
    r"|postgres\.<ref>:<password>@|postgres:<password>@|<user>:<password>@)"
)


def _jwt_role(token: str) -> str | None:
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return str(json.loads(base64.urlsafe_b64decode(payload)).get("role"))
    except (ValueError, IndexError, json.JSONDecodeError):
        return None


def findings_in(text: str) -> Iterator[str]:
    """Kinds of secret found in one line or file of text."""
    for kind, pattern in PATTERNS.items():
        for match in pattern.finditer(text):
            if kind == "Database URL with password" and ALLOWED_DATABASE_URLS.match(match.group(0)):
                continue
            yield kind
    for match in JWT.finditer(text):
        # An anon/publishable token is meant to be public; a service-role one is not.
        if _jwt_role(match.group(0)) == "service_role":
            yield "Supabase service-role JWT"


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout


def scan_tracked_files() -> list[str]:
    results = []
    for name in _git("ls-files").splitlines():
        path = ROOT / name
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # binary files (images, fonts)
        for number, line in enumerate(text.splitlines(), start=1):
            for kind in findings_in(line):
                results.append(f"{name}:{number}: {kind}")
    return results


def scan_history() -> list[str]:
    results = []
    commit = ""
    path = ""
    for line in _git("log", "--all", "-p", "--no-color", "--format=commit %H").splitlines():
        if line.startswith("commit "):
            commit = line.split()[1][:8]
        elif line.startswith("+++ b/"):
            path = line[6:]
        elif line.startswith("+") and not line.startswith("+++"):
            for kind in findings_in(line):
                results.append(f"commit {commit} {path}: {kind}")
    return results


def scan_directory(directory: Path) -> list[str]:
    results = []
    files: Iterable[Path] = (p for p in directory.rglob("*") if p.is_file())
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for kind in findings_in(text):
            results.append(f"{path.relative_to(directory)}: {kind}")
    return results


def check_env_files_are_ignored() -> list[str]:
    tracked = [n for n in _git("ls-files").splitlines() if Path(n).name.startswith(".env")]
    return [
        f"{n}: environment file is tracked by git" for n in tracked if not n.endswith(".example")
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--bundle", type=Path, help="a built app directory to scan as well")
    args = parser.parse_args()

    sections = {
        "Tracked files": scan_tracked_files(),
        "Git history (all commits)": scan_history(),
        "Environment files": check_env_files_are_ignored(),
    }
    if args.bundle:
        sections[f"App bundle ({args.bundle.name})"] = scan_directory(args.bundle)

    total = 0
    for title, results in sections.items():
        print(f"{title}: {'clean' if not results else f'{len(results)} finding(s)'}")
        for result in results:
            print(f"  {result}")
        total += len(results)
    return 1 if total else 0


if __name__ == "__main__":
    sys.exit(main())
