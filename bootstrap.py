#!/usr/bin/env python3
"""Generate a standalone Python repository from ci-base's vendored templates."""
from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = re.compile(r"^[a-z][a-z0-9]*(?:-[a-z0-9]+)*$")
PYTHON_MINOR = re.compile(r"3\.[1-9][0-9]*")
DEFAULT_PYTHON_VERSION = "3.12"
DEFAULT_TEST_PYTHON_VERSIONS = ("3.11", "3.12")


def _validate_python_versions(python_version: str, test_python_versions: tuple[str, ...]) -> None:
    if not test_python_versions:
        raise ValueError("at least one required test Python version is needed")
    for version in (python_version, *test_python_versions):
        if not PYTHON_MINOR.fullmatch(version) or int(version.split(".")[1]) < 11:
            raise ValueError("Python versions must be minor versions >= 3.11 for the generated project")
    if len(set(test_python_versions)) != len(test_python_versions):
        raise ValueError("required test Python versions must be unique")


def initialize(
    target: Path,
    name: str,
    *,
    ansible: bool = False,
    profile: str | None = None,
    python_version: str = DEFAULT_PYTHON_VERSION,
    test_python_versions: tuple[str, ...] = DEFAULT_TEST_PYTHON_VERSIONS,
) -> None:
    _validate_python_versions(python_version, test_python_versions)
    if profile is not None:
        if profile not in ('python-library', 'python-service', 'ansible-service'):
            raise ValueError('unsupported profile')
        ansible = profile == 'ansible-service'
    if not NAME.fullmatch(name):
        raise ValueError("project name must be lowercase kebab-case")
    if target.exists() and any(target.iterdir()):
        raise ValueError("target directory must be empty")
    target.mkdir(parents=True, exist_ok=True)
    package = name.replace("-", "_")
    (target / "src" / package).mkdir(parents=True)
    (target / "src" / package / "__init__.py").write_text('__version__ = "0.1.0"\n')
    (target / "tests").mkdir()
    (target / "tests" / "test_smoke.py").write_text(
        f"from {package} import __version__\n\ndef test_version():\n    assert __version__\n"
    )
    (target / "pyproject.toml").write_text(
        '[build-system]\nrequires = ["setuptools>=68"]\nbuild-backend = "setuptools.build_meta"\n\n'
        f'[project]\nname = "{name}"\nversion = "0.1.0"\nrequires-python = ">=3.11"\n\n'
        '[tool.setuptools.packages.find]\nwhere = ["src"]\n\n'
        '[tool.ruff]\nline-length = 100\n'
    )
    (target / "README.md").write_text(
        f"# {name}\n\nGenerated from ci-base. Customize the application and CI commands.\n"
    )
    (target / ".gitignore").write_text(".venv/\n__pycache__/\n.pytest_cache/\n*.egg-info/\ndist/\nbuild/\n")
    workflows = target / ".github" / "workflows"
    workflows.mkdir(parents=True)
    for workflow in sorted((ROOT / "templates" / "workflows").glob("*.yml")):
        if workflow.name == "ansible.yml" and not ansible:
            continue
        source = workflow.read_text(encoding="utf-8")
        source = source.replace(
            f"python-version: '{DEFAULT_PYTHON_VERSION}'", f"python-version: '{python_version}'"
        )
        if workflow.name == "python-compatibility.yml":
            source = source.replace(
                f"python-version: {list(DEFAULT_TEST_PYTHON_VERSIONS)}",
                f"python-version: {list(test_python_versions)}",
            )
        (workflows / workflow.name).write_text(source, encoding="utf-8")
    if profile in ("python-service", "ansible-service"):
        service = target / "src" / package / "__main__.py"
        service.write_text('def main():\n    print("Service starter: replace with application entrypoint")\n\nif __name__ == "__main__":\n    main()\n')
    if ansible:
        source = ROOT / "templates" / "deployment"
        shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("README.md", ".gitignore"))
        defaults = target / "ansible" / "roles" / "app" / "defaults" / "main.yml"
        defaults.write_text(defaults.read_text().replace("example-app", name))
        deploy = target / "deploy.sh"
        deploy.chmod(deploy.stat().st_mode | 0o111)
        (target / "README.md").write_text(
            (target / "README.md").read_text()
            + "\nDeployment scaffold is included but must be adapted before production use.\n"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", help="lowercase kebab-case project name")
    parser.add_argument("--output", type=Path, help="output directory (default: ./<name>)")
    parser.add_argument("--ansible", action="store_true", help="legacy alias for --profile ansible-service")
    parser.add_argument("--profile", choices=("python-library", "python-service", "ansible-service"), default=None)
    parser.add_argument(
        "--python-version", default=DEFAULT_PYTHON_VERSION, help="tooling Python minor version"
    )
    parser.add_argument(
        "--test-python-versions", nargs="+", default=DEFAULT_TEST_PYTHON_VERSIONS,
        help="required test Python minor versions (default: 3.11 3.12)",
    )
    args = parser.parse_args(argv)
    try:
        initialize(
            (args.output or Path(args.name)).resolve(),
            args.name,
            ansible=args.ansible,
            profile=args.profile,
            python_version=args.python_version,
            test_python_versions=tuple(args.test_python_versions),
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Created {args.name} in {(args.output or Path(args.name)).resolve()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
