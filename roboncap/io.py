"""Strict input, content identities and atomic output helpers."""
import hashlib
import json
import math
from pathlib import Path


def read_json(path):
    def bad(value):
        raise ValueError("Non-finite JSON constant: " + value)
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), parse_constant=bad)


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".part")
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def vector(values, length=None):
    if not isinstance(values, (list, tuple)) or (length is not None and len(values) != length):
        raise ValueError("Unexpected vector length")
    if not all(type(v) in (int, float) and math.isfinite(v) for v in values):
        raise ValueError("Expected a finite numeric vector")
    return list(values)


def safe_file(root, relative):
    root = Path(root).resolve()
    candidate = root / relative
    if candidate.is_symlink() or not candidate.resolve().is_relative_to(root):
        raise ValueError("Unsafe file path: " + str(relative))
    # Reject symlinked intermediate directories as well.
    if any(p.is_symlink() for p in candidate.parents if p != root and p.is_relative_to(root)):
        raise ValueError("Symlinked asset directory")
    if not candidate.is_file():
        raise ValueError("Missing required file: " + str(relative))
    return candidate
