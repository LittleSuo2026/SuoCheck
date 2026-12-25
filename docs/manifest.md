# Artifact manifests

Part of SuoCheck 0.2.0

A small, local CLI for building deterministic SHA-256 manifests of a directory
and checking whether an artifact handoff, backup, or asset folder still
matches its original inventory. No server, AI API, or runtime dependencies.

Hash tools are already mature; this manifest module (formerly SuoPack) is deliberately narrower. Its output is
a stable, portable JSON inventory with relative paths, sizes, and hashes, plus
an actionable verification report separating additions, missing files, and
changed contents.

## Quick start

Python 3.11+. From the SuoCheck source checkout, using an environment with
setuptools 77+ and a wheel builder already installed:

```sh
python -m pip install --no-build-isolation .
suocheck --version
suocheck manifest scan artifacts
suocheck manifest verify artifacts
```

Without installation, run `python -m suocheck manifest --help` from the
SuoCheck checkout. Git is not required for manifest commands.

The default manifest is `artifacts/suopack-manifest.json`. An explicit
destination is relative to the current directory, and can be kept outside the
scanned tree:

```sh
suocheck manifest scan artifacts -o handoff.json
suocheck manifest verify artifacts -m handoff.json --json
```

For a release-to-release diff, compare two manifests without the original
directories or their file contents:

```sh
suocheck manifest compare old-handoff.json new-handoff.json
suocheck manifest compare old-handoff.json new-handoff.json --json
```

The first manifest is the baseline. Added files exist only in the new
manifest; missing files exist only in the baseline. Changed files share a
path but have different size or SHA-256. Record order does not affect
comparison. This comparison audits the recorded inventories, not the current
contents of any directories.

`create` is an alias of `scan`. The scan replaces the specified regular
manifest file atomically. Keep a trusted copy of the original manifest; a
manifest created by an untrusted party is not an authenticity guarantee.

## Migration from standalone SuoPack

Existing `suopack-manifest` JSON documents, SHA-256 records, default filename
`suopack-manifest.json`, command flags, exit codes and the `create` alias stay
compatible. An old manifest can be verified or compared with the unified
command, without rescanning or rewriting it.

The canonical interface is now `suocheck manifest`. For existing scripts,
`suopack` and `python -m suopack` remain compatibility entry points included
in the **suocheck** Python distribution. If both Python distributions are
installed in one environment, their files and console scripts can conflict.
Prefer a fresh virtual environment, or remove the standalone SuoPack
distribution from that environment before installing the unified distribution.
Do not uninstall the old distribution after installing the unified one there;
doing so could remove files used by the newer install.

See the [historical SuoPack changelog](suopack-changelog.md) for changes before
the merge.

## Scope and behavior

- Each ordinary file has a case-sensitive, slash-separated relative path,
  byte size, and lower-case SHA-256 hash.
- Records are sorted by path; timestamps, absolute paths, and platform-specific
  metadata are deliberately omitted. The same tree and exclusions yield the
  same JSON bytes.
- The chosen manifest itself and VCS/cache entries named `.git`, `.hg`,
  `.svn`, or `__pycache__` are excluded. Symbolic links are not followed or
  represented. A symbolic-link root or manifest is rejected.
- Unreadable files, special files, changes detected during hashing, and
  malformed manifests produce explicit errors. Relative path traversal,
  absolute paths, backslashes, drive-letter syntax, duplicate JSON keys, and
  duplicate manifest file paths are rejected.
- Run on a stable directory with no concurrent writers; this is an inventory
  and integrity helper, not a hardened OS sandbox, archival format, backup
  scheduler, or cryptographic signature system.

### Exit status

| Code | Meaning |
| --- | --- |
| 0 | Scan completed, verification matched, or manifests matched |
| 1 | Verification or comparison found at least one difference |
| 2 | Invalid arguments, invalid manifest, or filesystem/scan error |

Verification and comparison report additions, missing files, and changes; an unchanged count includes
only matching records. JSON report output is suitable for scripts and CI.

MIT licensed.

## Testing

From the unified checkout:

```sh
python -m unittest discover -s tests -v
```

The original manifest tests remain, and [the combined CLI tests](../tests/test_unified.py)
exercise scan, verify, compare, and compatibility against real temporary files.
The [historical field test](dogfood.md) records how the previously separate
SuoPack project was used to validate SuoCheck's consistency checker.
