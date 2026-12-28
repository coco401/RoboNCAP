"""Audit tracked/staged files or a tracked-files ZIP without reading Git history."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import zipfile

ALLOWED = {".py", ".md", ".txt", ".json", ".csv", ".toml"}
FORBIDDEN_NAMES = {"groups.csv", "conditions.csv", "pi05.csv", "cases.jsonl", "diagnostics.jsonl", "staged_drawer.jsonl"}
PATTERNS = {
    "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "service credential": re.compile(r"\b(?:hf_[A-Za-z0-9]{30,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})\b"),
    "personal Windows path": re.compile(r"[A-Za-z]:[/\\]Users[/\\]", re.I),
    "internal home path": re.compile("/" + "home" + "/[A-Za-z0-9_-]+/"),
    "internal host": re.compile(r"[A-Za-z0-9.-]+\." + "bosch" + r"\.com", re.I),
}


def audit(files):
    issues = []
    total = 0
    for name, data in files:
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or ".git" in path.parts:
            issues.append([name,"unsafe path"])
        if path.name in FORBIDDEN_NAMES or (path.suffix not in ALLOWED and name not in {".gitignore", "LICENSE"}):
            issues.append([name,"non-curated file type/name"])
        if len(data) > 512_000:
            issues.append([name,"oversized text file"])
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            issues.append([name,"binary/non-UTF8 content"])
            continue
        for label, pattern in PATTERNS.items():
            if pattern.search(text):
                issues.append([name,label])
        total += 1
    return dict(files=total, issues=issues, passed=not issues)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--staged", action="store_true")
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args()
    if args.zip:
        with zipfile.ZipFile(args.zip) as archive:
            result = audit((n,archive.read(n)) for n in archive.namelist() if not n.endswith("/"))
        result["zip_sha256"] = hashlib.sha256(args.zip.read_bytes()).hexdigest()
    else:
        names = subprocess.check_output(["git","-C",str(args.repo),"ls-files","-z"]).decode().split("\0")
        files = []
        for name in filter(None,names):
            if args.staged:
                data = subprocess.check_output(["git","-C",str(args.repo),"show",":"+name])
            else:
                data = (args.repo/name).read_bytes()
            files.append((name,data))
        result = audit(files)
    print(json.dumps(result,indent=2))
    if not result["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
