# SuoCheck

**Version: 0.3.0** · MIT · Python 3.11+ (Git required for consistency checks)

One small, offline verification toolkit for two related problems:

- **Project consistency:** check project-specific documentation and code
  relationships, separating confirmed mismatches from review items.
- **Artifact integrity:** create a deterministic SHA-256 file manifest,
  verify a current directory against it, and compare two inventories without
  access to the original directories.

A changed source file without a companion documentation change is a reason
to review the docs, not proof that the docs are incorrect. An explicitly checked
version mismatch or missing required path is a definite violation. The checker
is read-only. Manifest scan writes only its requested manifest; verify and
compare are read-only. SuoCheck does not generate or rewrite documentation,
send data to a service, run model inference, or execute arbitrary commands
from its configuration.

The artifact-integrity commands were merged from the standalone SuoPack
project in v0.2.0. Existing manifests and command options still work;
the canonical interface is now `suocheck manifest`, with `suopack` retained
as a compatibility alias. See [manifest usage and migration](docs/manifest.md)
and the [changelog](CHANGELOG.md).

## Start

From a checkout of this project:

```sh
python -m suocheck --help
python -m suocheck --root /path/to/project
python -m suocheck manifest scan artifacts
python -m suocheck manifest verify artifacts
```

Or install locally with a Python packaging environment that already has
setuptools 77+ and a wheel builder:

```sh
python -m pip install --no-build-isolation .
suocheck --root /path/to/project
suocheck manifest --help
```

No third-party runtime packages or network access are needed.

Integrate with existing tools rather than writing custom hook infrastructure:
SuoCheck ships a pre-commit hook and a rule-file JSON Schema. See
[optional integrations](docs/integrations.md) for staged hooks, editor/CI
validation, and their limitations.

## Project consistency

For consistency checks the target repository must have an initial Git
commit and a rule file. Put the following
example in its root as `suocheck.json` and customize the paths and patterns:

```json
{
  "version": 1,
  "impact": [
    {
      "id": "code-docs",
      "watch": ["src/**"],
      "require": ["README.md", "docs/**/*.md"],
      "message": "Review whether the source change needs documentation updates."
    }
  ],
  "equal": [
    {
      "id": "version",
      "left": {
        "file": "pyproject.toml",
        "pattern": "^version = \"([^\"]+)\"$"
      },
      "right": {
        "file": "README.md",
        "pattern": "^Version: ([0-9.]+)$"
      }
    }
  ],
  "exists": [
    { "id": "license-present", "path": "LICENSE" }
  ]
}
```

You can choose a different rule file with `--config` (still relative to the
repository root). All three rule arrays are optional. IDs must be unique across
arrays; unknown keys are rejected rather than silently ignored.

## Rules

| Kind | Input | Result |
| --- | --- | --- |
| `impact` | One or more watched file globs, plus one or more companion globs and a message | If any watched file changes, every companion glob needs at least one changed path still present in the destination snapshot. A missing companion is a **review item**. |
| `equal` | Two UTF-8 files and an explicit regex extractor for each | The regexes run with multiline semantics and must each have exactly one capture group, matching exactly once. Different captured values are a **mismatch**. Missing/ambiguous values are **review items**, because equality could not be established. |
| `exists` | A repository-relative file or directory path | Absence from the selected snapshot is a **mismatch**. |

Relative globs are case-sensitive, use forward slashes, and are matched against the
whole path. `*` matches within one segment, `?` matches one non-slash character,
and `**` can cross directories. `**/` can also match zero directory levels.
Other characters (including bracket syntax) are literal. Every `require` entry
is a separate obligation; if either of two files can satisfy one obligation,
use a shared glob. A deletion alone does not satisfy a companion obligation.
Rule evaluation is deterministic and findings include paths and line numbers
where available. Captured values themselves are never printed.

## Select the exact snapshot

```sh
# Compare HEAD vs current working tree, including untracked nonignored files.
python -m suocheck --root /repo

# Pre-commit check: compare HEAD vs the index and read staged file contents.
python -m suocheck --root /repo --staged --strict

# Review branch changes against an earlier commit; evaluate committed contents.
python -m suocheck --root /repo --base main --head feature-branch --format json

# Compare an earlier commit against the current working tree.
python -m suocheck --root /repo --base HEAD~1
```

By default, the selected Git snapshot supplies both rules and file contents.
Commit-to-commit checks read Git blobs, not your checkout. Rename detection is
disabled so renames are represented as deletion plus addition. Git ignore
rules determine which untracked working-tree files are considered changed.

Exit status:

- **0:** no confirmed mismatches (review items can still exist).
- **1:** one or more confirmed mismatches, or any review item with `--strict`.
- **2:** invalid configuration, unsupported file, or Git execution error.

For use as an opt-in merge gate, enable `--strict`. For AI-assisted review,
the default allows potential documentation staleness to remain advisory.
`--format json` supplies versioned machine-readable results with
`summary.mismatch`, `summary.needs_review`, `findings`, and changed paths.
Operational errors also produce a JSON error object when requested (CLI usage
errors are emitted by argparse on stderr).

## Test

```sh
python -m unittest discover -s tests -v
```

The consistency tests run the actual CLI against newly initialized temporary
Git repositories. Coverage includes clean and drifted reviews, staged versus
working-tree content, committed snapshots, deletion, missing and ambiguous
matches, incorrect configuration, traversal and symlink rejection, and
output formats. The manifest tests operate on real temporary directories and
cover deterministic hashes, modified/missing/added files, offline comparison,
unsafe manifest rejection, and compatibility across the two command names.

## Limitations and safety

The consistency checker is intentionally narrower than a semantic documentation analyzer.
It only checks the relationships you declare; detecting no issues is not proof
that an entire project is truthful or complete. Changes can be relevant without
requiring documentation edits. Explicit rules themselves require review as
projects evolve. Python regex is powerful but can be expensive; use trusted
rules, and do not run arbitrary PR-provided configurations in a privileged
workflow. UTF-8 file reads are bounded to 2 MiB. Paths are relative to the
Git root; traversal, .git metadata, symlinks, and special files are rejected.
The checker neither follows URLs nor fetches remote resources. Avoid concurrently
mutating the checkout during a run, especially on platforms without POSIX
directory descriptors.

Similar open-source projects include [docdiff](https://github.com/StevenBock/docdiff)
(file/document relationships) and [paths-filter](https://github.com/dorny/paths-filter)
(changed-file filtering). SuoCheck is not a claim to have invented documentation
drift detection. Its focus is small, explicit project-level invariants together
with a review-only change-impact checklist in one offline command.

## 简介

SuoCheck（求索检查）现在包含项目一致性检查与文件完整性检查两部分。
一致性检查可发现代码、版本、配置与项目文档之间的同步遗漏；可疑变更仅列为
待复核，明确违反规则才确认为不一致。使用 `suocheck manifest` 可以生成
SHA-256 文件清单、核验实际目录并离线比较两个清单。工具不依赖模型 API，
不会自动改写文档，并可在本地或现有 CI 运行。

## Real-project validation

SuoCheck was dogfooded during development of
[SuoPack](https://github.com/LittleSuo2026/SuoPack), a then-standalone file-integrity
tool (now integrated into SuoCheck). See the [reproducible version-change test](docs/dogfood.md), including
actual before/after reports: two confirmed version mismatches and one review
item when docs were stale, zero findings after synchronizing them.
