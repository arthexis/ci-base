from pathlib import Path
from tempfile import TemporaryDirectory

from bootstrap import initialize, main


def test_python_starter():
    with TemporaryDirectory() as temp:
        target = Path(temp) / "my-app"
        initialize(target, "my-app", ansible=False)
        assert (target / "pyproject.toml").exists()
        assert (target / ".github/workflows/quality.yml").exists()
        assert not (target / "deploy.sh").exists()
        assert not (target / "templates").exists()


def test_ansible_starter():
    with TemporaryDirectory() as temp:
        target = Path(temp) / "my-app"
        initialize(target, "my-app", ansible=True)
        assert (target / "deploy.sh").stat().st_mode & 0o111
        assert (target / "ansible/playbooks/install.yml").exists()
        assert (target / ".github/workflows/ansible.yml").exists()
        assert "my-app" in (target / "ansible/roles/app/defaults/main.yml").read_text()
        assert not (target / "templates").exists()


def test_runtime_defaults():
    with TemporaryDirectory() as temp:
        target = Path(temp) / "default-app"
        initialize(target, "default-app")
        workflows = target / ".github" / "workflows"
        for name in ("quality.yml", "package.yml", "clean-install.yml", "python-compatibility.yml"):
            assert "python-version: '3.12'" in (workflows / name).read_text()
        required = (workflows / "python-compatibility.yml").read_text()
        assert "python-version: ['3.11', '3.12']" in required
        assert "'3.13'" not in required and "'3.14'" not in required
        optional = (workflows / "python-forward-compatibility.yml").read_text()
        assert "workflow_dispatch:" in optional
        assert "pull_request:" not in optional and "push:" not in optional
        assert "python-version: ['3.14']" in optional
        assert "'3.13'" not in optional


def test_runtime_override():
    with TemporaryDirectory() as temp:
        target = Path(temp) / "appliance"
        assert main([
            "appliance", "--output", str(target),
            "--python-version", "3.11", "--test-python-versions", "3.11",
        ]) == 0
        workflows = target / ".github" / "workflows"
        for name in ("quality.yml", "package.yml", "clean-install.yml", "python-compatibility.yml"):
            assert "python-version: '3.11'" in (workflows / name).read_text()
        assert "python-version: ['3.11']" in (workflows / "python-compatibility.yml").read_text()
        assert "requires-python = \">=3.11\"" in (target / "pyproject.toml").read_text()
        assert "python-version: ['3.14']" in (workflows / "python-forward-compatibility.yml").read_text()


def test_invalid_runtime_policy_does_not_create_project():
    cases = [
        ("3.10", ("3.11",)),
        ("3.12", ()),
        ("3.12", ("3.11", "3.11")),
        ("3.12", ("latest",)),
        ("3.12.1", ("3.11",)),
    ]
    for tooling, required in cases:
        with TemporaryDirectory() as temp:
            target = Path(temp) / "invalid-app"
            try:
                initialize(target, "invalid-app", python_version=tooling, test_python_versions=required)
            except ValueError:
                assert not target.exists()
            else:
                raise AssertionError(f"invalid runtime policy accepted: {tooling}, {required}")
