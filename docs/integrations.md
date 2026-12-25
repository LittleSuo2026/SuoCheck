# Integrations: reuse existing tooling

SuoCheck owns explicit cross-file consistency rules and portable artifact
inventories. It is not a hook manager, generic schema validator, or link
crawler. The integrations below preserve the offline, dependency-free CLI.

## Git hooks with pre-commit

[pre-commit](https://github.com/pre-commit/pre-commit) (MIT) provides hook
installation, isolation, caching, and execution; its
[release history](https://github.com/pre-commit/pre-commit/releases) includes
v4.6.2. SuoCheck provides a standard hook manifest rather than implementing
those features. No third-party source code is copied.

If pre-commit is already available, add this to your repository's
`.pre-commit-config.yaml` after SuoCheck v0.3.0 is published:

```yaml
repos:
  - repo: https://github.com/LittleSuo2026/SuoCheck
    rev: v0.3.0
    hooks:
      - id: suocheck
        verbose: true
```

Pre-commit needs initial network access for the remote hook and isolated
installation. For an already installed offline SuoCheck CLI, use instead:

```yaml
repos:
  - repo: local
    hooks:
      - id: suocheck
        name: SuoCheck project consistency
        entry: suocheck --staged
        language: system
        pass_filenames: false
        always_run: true
        stages: [pre-commit]
        verbose: true
```

Run `pre-commit install` once, after reviewing your hook configuration.
Use normal explicit `git add` followed by `git commit`. SuoCheck reads
the regular staged index, not filenames passed by the hook. It requires an
initial commit and a staged `suocheck.json`. Alternate indexes (including
some pathspec or partial-commit modes) fail closed when supplied through
`GIT_INDEX_FILE`; they are not silently used or read. For CI comparing
commits, use `suocheck --base BASE --head HEAD` directly, not the staged hook.

Advisory review items do not block commits by default; show their output via
`verbose: true`. Opt into stricter policy by adding `args: [--strict]` to
the remote hook, or appending `--strict` to the local entry. Hooks are a
local convenience, not enforcement against someone able to skip them.

The hook manifest uses the documented
[pre-commit hook configuration](https://pre-commit.com/#creating-new-hooks).
The underlying staged CLI has been exercised with real changes. The
pre-commit framework itself was not installed or executed in the offline
development environment.

## Configuration validation through JSON Schema

The root [suocheck.schema.json](../suocheck.schema.json) is a Draft 2020-12
schema for the rule-file structure. Use it with existing schema-capable
editors, or a standard validator such as
[check-jsonschema](https://github.com/python-jsonschema/check-jsonschema)
(Apache-2.0; [release history](https://github.com/python-jsonschema/check-jsonschema/releases)
includes 0.37.4). It can validate a local document using a local schema:

```sh
check-jsonschema --schemafile suocheck.schema.json suocheck.json
```

An alternative is the MIT-licensed
[jsonschema](https://github.com/python-jsonschema/jsonschema) library, which
implements standard schema validation. For local development, optionally
install the independently released
[v4.26.0](https://github.com/python-jsonschema/jsonschema/releases/tag/v4.26.0)
and run the optional schema tests:

```sh
python -m pip install '.[schema-test]'
python -m unittest discover -s tests -p 'test_schema.py' -v
```

No remote reference is needed to validate this schema; its internal
references target local definitions. The schema gives structural feedback,
not a replacement for the authoritative SuoCheck CLI. Duplicate JSON keys,
IDs duplicated across rules, Python-specific regex validity and capture
counts, strict integer representation and repository path safety still
belong to the runtime. The CLI remains dependency-free.

## Other mature tools to compose, not rewrite

[lychee](https://github.com/lycheeverse/lychee) (dual MIT/Apache-2.0) has
cross-platform binaries and link checking for documents and sites; its
[release history](https://github.com/lycheeverse/lychee/releases) includes
v0.24.2. Use it separately when broken links are your problem. Automatically
checking remote links is a distinct network-capable workflow, not part of
offline consistency checks. We do not bundle or invoke lychee.

For generic JSON/YAML schemas, use check-jsonschema. That tool validates
document shape; SuoCheck evaluates project-defined relationships across
files and separates advisory impact from confirmed invariants. The combined
workflow is complementary, not an attempt to replace mature tools.
