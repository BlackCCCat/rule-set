"""Download a rule source, falling back to the last successful build's copy."""

import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile


class SourceUnavailable(Exception):
    pass


def has_rules(data):
    if data.lstrip().startswith(b"<"):
        return False
    for line in data.splitlines():
        line = line.strip()
        if line and not line.startswith((b"#", b";", b"//")) and line not in (b"payload:", b"payload: []"):
            return True
    return False


def download(url):
    cache = Path(os.environ.get("RULE_SOURCE_CACHE", ".rule-sources"))
    cache.mkdir(parents=True, exist_ok=True)
    saved = cache / hashlib.sha256(url.encode()).hexdigest()
    with tempfile.TemporaryDirectory(dir=cache) as directory:
        path = Path(directory) / "response"
        result = subprocess.run(
            ["curl", "-fsSL", "--retry", "2", "--max-time", "60", "-o", str(path), url],
            stderr=subprocess.PIPE, text=True,
        )
        if result.returncode:
            errors = result.stderr.strip().splitlines()
            reason = errors[-1] if errors else f"curl exit {result.returncode}"
        else:
            data = path.read_bytes()
            if has_rules(data):
                path.replace(saved)
                return data
            reason = "empty source or HTML response"

    if saved.is_file() and saved.stat().st_size:
        print(f"::warning::{url} ({reason}). Using cached source.", file=sys.stderr)
        return saved.read_bytes()
    raise SourceUnavailable(f"{url} ({reason}). No cached source available.")


if __name__ == "__main__":
    try:
        Path(sys.argv[2]).write_bytes(download(sys.argv[1]))
    except SourceUnavailable as error:
        print(f"::warning::{error}", file=sys.stderr)
        sys.exit(75)
