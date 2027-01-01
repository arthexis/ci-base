#!/usr/bin/env python3
"""Seal or verify a local CI artifact inventory bound to one source revision.

This checks bytes and exact inventory, not identity or trust of the manifest
producer. Keep the manifest outside the artifact tree and supply the expected
revision from the trusted checkout or build policy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import stat
from pathlib import Path
from typing import Any

HEX = re.compile(r"[0-9a-f]{64}")
REVISION = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
MAX_FILES = 10000
MAX_MANIFEST = 8 * 1024 * 1024


def file_digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inventory(root: Path) -> list[dict]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("artifact root must be a regular directory")
    entries = []
    for path in sorted(root.rglob("*")):
        mode = path.lstat().st_mode
        if stat.S_ISDIR(mode):
            continue
        if not stat.S_ISREG(mode) or path.is_symlink():
            raise ValueError("artifact contains a non-regular entry")
        if len(entries) >= MAX_FILES:
            raise ValueError("artifact inventory exceeds limit")
        name = path.relative_to(root).as_posix()
        if any(ord(c) < 32 or ord(c) >= 127 for c in name) or "\\" in name:
            raise ValueError("artifact path must be portable ASCII")
        entries.append({"path": name, "sha256": file_digest(path), "bytes": path.stat().st_size})
    if not entries:
        raise ValueError("artifact tree is empty")
    return entries


def seal(root: Path, revision: str) -> dict:
    if not REVISION.fullmatch(revision):
        raise ValueError("expected canonical Git revision")
    return {"version": 1, "revision": revision, "files": inventory(root)}


def unique(items: list[tuple[str, Any]]) -> dict:
    result = dict(items)
    if len(items) != len(result):
        raise ValueError("duplicate manifest key")
    return result


def verify(root: Path, revision: str, encoded: bytes) -> None:
    if not 0 < len(encoded) <= MAX_MANIFEST:
        raise ValueError("invalid manifest size")
    data = json.loads(encoded, object_pairs_hook=unique)
    if not isinstance(data, dict) or type(data.get("version")) is not int:
        raise ValueError("invalid manifest schema")
    files = data.get("files")
    if not isinstance(files, list):
        raise ValueError("invalid manifest files")
    for entry in files:
        if not isinstance(entry, dict) or type(entry.get("bytes")) is not int:
            raise ValueError("invalid manifest entry")
        if not isinstance(entry.get("sha256"), str) or not HEX.fullmatch(entry["sha256"]):
            raise ValueError("invalid digest")
    if data != seal(root, revision):
        raise ValueError("artifact inventory, digest or revision mismatch")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("seal", "verify"))
    parser.add_argument("root", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.manifest.resolve().is_relative_to(args.root.resolve()):
            raise ValueError("manifest must be outside artifact tree")
        if args.operation == "seal":
            data = json.dumps(seal(args.root, args.revision), indent=2, sort_keys=True) + "\n"
            if len(data.encode()) > MAX_MANIFEST:
                raise ValueError("manifest exceeds size limit")
            with args.manifest.open("x", encoding="utf-8") as stream:
                stream.write(data)
        else:
            with args.manifest.open("rb") as stream:
                verify(args.root, args.revision, stream.read(MAX_MANIFEST + 1))
            print("Verified artifact inventory and revision")
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(2, f"Artifact refused: {exc}\n")


if __name__ == "__main__":
    main()
