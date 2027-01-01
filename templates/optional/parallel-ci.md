# Optional performance pattern: prepare, fan out, join

For projects where measured serial jobs dominate elapsed PR CI:
- Build the immutable inputs once on a preparation job. Record source
  revision, package/dependency lock, individual file digests and exact file
  inventory; upload as an artifact scoped to this workflow run.
- Fan out independent unit, integration, installer or VM jobs. Each job
  downloads and checks the expected input and works in a fresh environment.
  Do not share mutable test state, a booted disk or a warmed target directory
  between independent reproducibility builds.
- Retain the previous required check as a fail-closed join, with all former
  checks as prerequisites. Use the original final artifact name only after
  the complete gate succeeds. Keep deployment manual and repository-local.

For a copyable language-independent inventory helper, copy
`artifact_manifest.py` into your own repository. Example:

```sh
python artifact_manifest.py seal build-inputs --revision "$(git rev-parse HEAD)" --manifest inputs.json
# Upload both build-inputs/ and inputs.json as an artifact of this run.
# Each consumer independently knows its checked-out revision:
python artifact_manifest.py verify build-inputs --revision "$(git rev-parse HEAD)" --manifest inputs.json
```

Byte integrity does not authenticate a producer or turn arbitrary input into
trusted code. Never download an untrusted artifact into a privileged job;
verify provenance and the expected source revision before use. Keep package
locks and independently required reproducibility comparisons.

A copyable join pattern (adapt job IDs and retain the existing check name):

```yaml
bootstrap:
  needs: [prepare, unit, integration, native]
  if: ${{ always() }}
  runs-on: ubuntu-latest
  steps:
    - name: Require all checks
      env:
        PREPARE: ${{ needs.prepare.result }}
        UNIT: ${{ needs.unit.result }}
        INTEGRATION: ${{ needs.integration.result }}
        NATIVE: ${{ needs.native.result }}
      run: |
        set -euo pipefail
        test "$PREPARE" = success
        test "$UNIT" = success
        test "$INTEGRATION" = success
        test "$NATIVE" = success
```

Measure before and after, using the same test inventory. See the CI Base
`ci_timing.py` helper, which summarizes timestamps but does not infer
unrecorded dependency or queue causality. For VM labs, prepare a pristine
unbooted base in parallel and materialize separate verified copies.
Select KVM only after confirming availability; retain TCG fallback before
tests start, never after a failing actual test. VM-specific implementation
and privileges belong to the consumer, not CI Base.
