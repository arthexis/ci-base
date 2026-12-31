"""Read public workflow blobs as data. Only CI Base supplies the policy."""
import base64
import hashlib
import http.client
import json
import os
import re
from urllib.parse import quote

import yaml

from check_triggers import EXCEPTIONS, allowed_keys, check

# Public, non-fork, unarchived arthexis repositories pushed since 2026-12-01.
# Frozen scope. Update by reviewed PR, never by dispatch input.
ACTIVE = (
    "Melquisedec",
    "aeon-mud",
    "aeon-pitch",
    "aeon-score-core",
    "ansibler",
    "arthexis",
    "c-intercal",
    "ci-base",
    "gway-agent-ops",
    "gway-android",
    "gway-android-ops",
    "gway-ap-kiosk",
    "gway-bastion",
    "gway-box",
    "gway-box-rust",
    "gway-lcd-sound",
    "gway-remote",
    "gway-remote-rust",
    "gway-repo",
    "gway-rfid",
    "gway-tabletop",
    "gway-webos-tv",
    "imago-engine",
    "intercaller",
    "kindle-postbox",
    "ocpp-blood",
    "ocpp-controller-public",
    "ocpp-csms",
    "ocpp-reports",
    "ocpp-simulator",
    "odoo-remote",
    "zerubabbel",
)


def get(path):
    conn = http.client.HTTPSConnection("api.github.com", timeout=15)
    try:
        conn.request("GET", "/repos/arthexis/" + path, headers={
            "User-Agent": "ci-base-trigger-audit",
            "Authorization": "Bearer " + os.environ["GH_TOKEN"],
        })
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"HTTP {response.status}")
        data = response.read(2_000_001)
        if len(data) > 2_000_000:
            raise ValueError("large response")
        return json.loads(data)
    finally:
        conn.close()


def read_source(name, entry, fetch):
    digest = entry["sha"]
    if (entry["mode"] not in ("100644", "100755") or entry["type"] != "blob"
            or not re.fullmatch("[0-9a-f]{40}", digest) or entry["size"] > 1_000_000):
        raise ValueError("unsafe entry")
    blob = fetch(f"{name}/git/blobs/{digest}")
    if blob["encoding"] != "base64":
        raise ValueError("encoding")
    raw = base64.b64decode(blob["content"].replace("\n", ""), validate=True)
    header = f"blob {len(raw)}\0".encode()
    if len(raw) != entry["size"] or hashlib.sha1(header + raw).hexdigest() != digest:
        raise ValueError("blob mismatch")
    return raw.decode("utf-8")


def audit(name, allowed, fetch=get):
    repo = "arthexis/" + name
    sha = "-"
    count = 0
    issues = []
    try:
        meta = fetch(name)
        if meta["full_name"] != repo or meta["private"] or meta["archived"] or meta["fork"]:
            raise ValueError("scope changed")
        branch = meta["default_branch"]
        if not branch:
            raise ValueError("missing branch")
        head = fetch(f"{name}/git/ref/heads/{quote(branch, safe='/')}")["object"]["sha"]
        if not re.fullmatch("[0-9a-f]{40}", head):
            raise ValueError("missing head")
        sha = head
        tree = fetch(f"{name}/git/trees/{sha}?recursive=1")
        if tree["truncated"] is not False:
            raise ValueError("partial listing")
        for entry in tree["tree"]:
            path = entry["path"]
            if not re.fullmatch(r"\.github/workflows/[^/]+\.ya?ml", path):
                continue
            count += 1
            label = quote(path.split("/")[-1], safe="")
            try:
                source = read_source(name, entry, fetch)
                for target in sorted({"main", branch}):
                    reason = check(source, repo, path, target, allowed)
                    if reason:
                        issues.append(label + " push " + quote(target, safe=""))
            except (ValueError, KeyError, TypeError, RecursionError, yaml.YAMLError,
                    OSError, http.client.HTTPException) as exc:
                issues.append(f"{label} unverified ({type(exc).__name__})")
        if not count:
            issues.append("unverified (no workflows)")
    except (ValueError, KeyError, TypeError, RecursionError, OSError, http.client.HTTPException) as exc:
        issues.append(f"unverified ({type(exc).__name__})")
    return f"| {repo} | {sha} | {count} | {' / '.join(issues) or 'pass'} |", bool(issues)


def main():
    allowed = allowed_keys(EXCEPTIONS)
    failed = False
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
        print("| Repository | Commit | Files | Trigger findings |\n|---|---|---|---|", file=out)
        for name in ACTIVE:
            row, problem = audit(name, allowed)
            print(row, file=out, flush=True)
            failed |= problem
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
