"""Static event policy for CI Base. Never import or execute checkout code."""

import argparse
import fnmatch
import re
from datetime import date
from pathlib import Path
from typing import NamedTuple

import yaml


class ExceptionV1(NamedTuple):
    repo: str
    path: str
    name: str
    event: str
    branch: str
    reason: str
    review: str
    expires: date


# Central policy. Only reviewed releases of this checker can grant exceptions.
EXCEPTIONS: tuple[ExceptionV1, ...] = ()


def allowed_keys(entries):
    keys = set()
    for item in entries:
        if not (
            re.fullmatch(r"[\w.-]+/[\w.-]+", item.repo)
            and re.fullmatch(r"\.github/workflows/[\w.-]+\.ya?ml", item.path)
            and item.name.strip() and not set("*?[]$").intersection(item.name)
            and item.event == "push" and re.fullmatch(r"[\w./-]+", item.branch)
            and item.reason.strip()
            and re.fullmatch(r"https://github.com/arthexis/ci-base/pull/[1-9]\d*", item.review)
            and item.expires > date.today() and item[:5] not in keys
        ):
            raise ValueError("invalid, duplicate or expired central exception")
        keys.add(item[:5])
    return keys


class Loader(yaml.BaseLoader):
    """All scalars stay strings (including on). No object constructors."""

    def compose_node(self, parent, index):
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent) or event.tag:
            raise ValueError("unsupported alias or explicit tag")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value) or "<<" in result:
            raise ValueError("duplicate or merged keys")
        return result


def reaches(filters, branch):
    if filters in ("", {}):
        return True
    if not isinstance(filters, dict) or set(filters) - {
        "branches", "branches-ignore", "paths", "paths-ignore", "tags", "tags-ignore"
    }:
        raise ValueError("unsupported push filters")
    for key, values in filters.items():
        if not isinstance(values, list) or not values or not all(
            isinstance(v, str) and v and "$" not in v for v in values
        ) or key + "-ignore" in filters:
            raise ValueError("unresolved or conflicting push filters")
    # Any path may change. Tag-only subscriptions exclude branch pushes.
    ignore = "branches-ignore" in filters
    patterns = filters.get("branches-ignore" if ignore else "branches")
    if patterns is None:
        return not ({"tags", "tags-ignore"} & filters.keys())
    selected = ignore
    if not ignore and all(p.startswith("!") for p in patterns):
        raise ValueError("missing positive branch pattern")
    for pattern in patterns:
        negative = pattern.startswith("!")
        glob = pattern.removeprefix("!")
        if (negative and ignore) or not re.fullmatch(r"[\w./*-]+", glob):
            raise ValueError("unsupported branch glob")
        # Only simple globs on single-component branches can use fnmatch.
        if "/" in branch or "**/" in glob or "/**" in glob:
            raise ValueError("multi-component glob needs review")
        if fnmatch.fnmatchcase(branch, glob):
            selected = not (ignore or negative)
    return selected


def check(source, repo, path, branch, allowed):
    doc = yaml.load(source, Loader=Loader)
    if not isinstance(doc, dict) or "on" not in doc:
        raise ValueError("missing on")
    events = doc["on"]
    if isinstance(events, str):
        events = [events]
    if isinstance(events, list) and all(isinstance(e, str) for e in events):
        events = dict.fromkeys(events, "")
    if not isinstance(events, dict) or not events:
        raise ValueError("invalid events")
    # Reject the entry point including all jobs, needs edges and reusable
    # calls downstream. Job conditions cannot undo a workflow trigger.
    unknown = set(events) - {
        "pull_request", "pull_request_target", "workflow_call", "workflow_dispatch", "push"
    }
    if unknown:
        raise ValueError("unverified event or indirect trigger: " + str(sorted(unknown)))
    if "push" in events and reaches(events["push"], branch):
        if (repo, path, doc.get("name"), "push", branch) not in allowed:
            return f"push can trigger on {branch}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--default-branch", default="main")
    parser.add_argument("--templates", action="store_true")
    args = parser.parse_args()
    allowed = allowed_keys(EXCEPTIONS)
    directories = [".github/workflows"]
    if args.templates:
        directories.append("templates/workflows")
    failed = False
    for directory in directories:
        folder = args.root / directory
        files = sorted(p for p in folder.glob("*") if p.suffix in {".yaml", ".yml"})
        if not files or folder.is_symlink() or folder.parent.is_symlink():
            print(f"{directory}: missing or unsafe workflow directory")
            failed = True
            continue
        for file in files:
            path = file.relative_to(args.root).as_posix()
            try:
                if file.is_symlink() or not file.is_file() or file.stat().st_size > 1_000_000:
                    raise ValueError("unsafe or oversized file")
                source = file.read_text(encoding="utf-8")
                for branch in sorted({"main", args.default_branch}):
                    issue = check(source, args.repo, path, branch, allowed)
                    if issue:
                        print(f"{path}: {issue}")
                        failed = True
            except (OSError, ValueError, TypeError, RecursionError, yaml.YAMLError) as exc:
                print(f"{path}: unverified ({type(exc).__name__})")
                failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
