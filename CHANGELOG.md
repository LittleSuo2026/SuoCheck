# Changelog

## [0.2.0]

- Merge the standalone SuoPack 0.2.0 implementation into SuoCheck.
- Add `suocheck manifest scan`, `verify`, and `compare` for deterministic
  SHA-256 artifact inventory creation, verification, and offline comparison.
- Preserve the `create` alias, standalone `suopack` CLI and module compatibility,
  manifest schema, default filename, flags, and exit codes.
- Preserve the project consistency checker command line, rule format, snapshot
  modes, and distinction between confirmed mismatches and review items.
- Include both original test suites and unified command integration tests.
- Preserve [SuoPack's standalone changelog](docs/suopack-changelog.md) and the
  prior [real-project dogfooding report](docs/dogfood.md).

## [0.1.0]

- Initial project consistency checker supporting explicit impact, equality,
  and existence rules.
- Read-only working-tree, staged, and committed Git snapshot evaluation.
- Advisory review items, confirmed mismatches, text/JSON reports, and strict
  mode, with no third-party runtime dependencies.
