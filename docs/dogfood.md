# Field test: SuoPack 0.2.0

SuoCheck was used on [SuoPack](https://github.com/LittleSuo2026/SuoPack),
a separate, usable file-integrity CLI. This is one small real-project
validation, not a claim of effectiveness on all repositories.

This historical test predates the merger of SuoPack into SuoCheck 0.2.0.
The original [SuoPack rule configuration](evidence/suopack-rules.json)
is retained alongside the captured reports for context.

## Real change

SuoPack 0.1.0 (`9b149b89dc1d86af35532126228bb16513864c34`) creates and verifies
SHA-256 manifests. Version 0.2.0 (`154ee72233f6edf757146139d03417c701841de4`)
adds offline `compare OLD_MANIFEST NEW_MANIFEST [--json]` so people can
compare two deliverables even when their original files are not available.

During implementation, package and runtime versions were updated to 0.2.0
while the README and CHANGELOG were deliberately left at 0.1.0. That
temporary mismatch was never published as a released state. The checker
found exactly two confirmed mismatches and one advisory change-impact item.

| Stage | Confirmed mismatch | Needs review | Strict exit |
| --- | ---: | ---: | ---: |
| Baseline, 0.1.0 | 0 | 0 | 0 |
| 0.2.0 implementation, stale docs | 2 | 1 | 1 |
| Documentation synchronized | 0 | 0 | 0 |
| Final committed 0.1.0 → 0.2.0 | 0 | 0 | 0 |

The [captured before report](evidence/suopack-before.json) lists the README
and changelog version mismatches along with the missing companion changes.
The [captured after report](evidence/suopack-after.json) is clean. At the time
of this test, SuoCheck passed 15 CLI integration tests, and SuoPack 0.2.0
passed 16 CLI tests on Linux/Python 3.12. Windows/macOS were not run.

## Reproduce independently

Work in a disposable clone so that no existing checkout is modified:

```sh
git clone https://github.com/LittleSuo2026/SuoCheck.git
git clone https://github.com/LittleSuo2026/SuoPack.git
cd SuoPack
git checkout v0.2.0
git restore --source v0.1.0 -- README.md CHANGELOG.md
cd ../SuoCheck
python -m suocheck --root ../SuoPack --base v0.1.0 --strict --format json
# Expected: two mismatches, one review item, exit 1.
cd ../SuoPack
git restore --source HEAD -- README.md CHANGELOG.md
cd ../SuoCheck
python -m suocheck --root ../SuoPack --base v0.1.0 --head v0.2.0 --strict --format json
# Expected: zero findings, exit 0.
```

This detects declared relationships only. It does not prove whether arbitrary
undocumented behavior changed, or automatically fix documentation.
