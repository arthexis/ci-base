from datetime import date

import pytest
import yaml

import check_triggers as policy

REPO = "arthexis/example"
PATH = ".github/workflows/ci.yml"


def scan(events, allowed=(), repo=REPO, path=PATH, name="CI", branch="main"):
    return policy.check(f"name: {name}\non: {events}\n", repo, path, branch, allowed)


@pytest.mark.parametrize("event", [
    "push", "[push, pull_request]", "{push: {}}", "{push: {branches: [main]}}",
    "{push: {branches: ['m*']}}", "{push: {branches-ignore: [other]}}",
    "{push: {branches: ['**', '!main', main]}}", "{push: {paths: ['docs/**']}}",
    "{push: {paths-ignore: ['src/**']}}",
    "push\njobs:\n  build:\n    if: false\n    uses: ./.github/workflows/test.yml"
    "\n  deploy:\n    needs: build\n    uses: ./.github/workflows/deploy.yml",
])
def test_forbidden(event):
    assert scan(event)


@pytest.mark.parametrize("event", [
    "[pull_request, workflow_dispatch]", "workflow_call", "pull_request_target",
    "{push: {branches-ignore: [main]}}", "{push: {branches: ['**', '!main']}}",
    "{push: {branches: [develop]}}", "{push: {tags: ['v*']}}",
])
def test_safe(event):
    assert scan(event) is None


@pytest.mark.parametrize("event", [
    "workflow_run", "repository_dispatch", "!!python/object:object {}",
    "{push: {branches: ['$dynamic']}}", "{push: {branches: ['m[ai]in']}}",
    "{push: {}, push: {branches: [other]}}", "push\non: pull_request",
    "&events [push, *events]", "[", "{}", "{push: {branches: [], branches-ignore: []}}",
])
def test_unverified(event):
    with pytest.raises((ValueError, yaml.YAMLError)):
        scan(event)


def test_exception_is_exact_and_central():
    assert not policy.EXCEPTIONS
    entry = policy.ExceptionV1(REPO, PATH, "CI", "push", "main", "fixture",
                               "https://github.com/arthexis/ci-base/pull/1", date.max)
    keys = policy.allowed_keys([entry])
    assert scan("push", keys) is None
    assert scan("push", keys, name="Other")
    assert scan("push", keys, repo="arthexis/other")
    assert scan("push", keys, path=".github/workflows/other.yml")
    assert scan("push", keys, branch="stable")
    for change in (dict(repo="arthexis/*"), dict(name="*"), dict(branch="*"),
                   dict(event="workflow_run"), dict(reason=""), dict(review=""),
                   dict(path=".github/workflows/*.yml"), dict(expires=date.min)):
        with pytest.raises(ValueError):
            policy.allowed_keys([entry._replace(**change)])
