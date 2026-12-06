# Add Mutually Exclusive Option Groups (`mutually_exclusive`)

Implement support for declaring mutually exclusive option groups on `click.Option` (and via `@click.option`).

## Requirements

### 1. Option Parameter & Validation
- Add an optional keyword parameter `mutually_exclusive: Sequence[str] | str | None = None` to `click.Option.__init__` (which is also forwarded by `@click.option`).
- Store the normalized value on `option.mutually_exclusive` as a `tuple[str, ...]`:
  - `None` or an empty sequence normalizes to `()`.
  - A single `str` is treated as a single group name.
  - A sequence of strings (excluding `bytes` / `bytearray`) preserves order while stripping leading/trailing whitespace from each group name and removing duplicates.
  - Passing a value that is not `None`, `str`, or a sequence of strings (including `bytes` / `bytearray` or sequences containing non-strings) must raise `TypeError`.
  - Any empty or whitespace-only group name must raise `ValueError`.

### 2. Parsing & Conflict Detection
- During `Command.parse_args`, enforce that at most one option per mutual-exclusion group is explicitly provided in a single invocation.
- An option counts as provided only when its `ParameterSource` is one of:
  - `ParameterSource.COMMANDLINE`
  - `ParameterSource.ENVIRONMENT` (non-empty environment variable)
  - `ParameterSource.PROMPT`
- Options whose values come from `ParameterSource.DEFAULT` (including implicit defaults on boolean flags or `count=True` options), `ParameterSource.DEFAULT_MAP`, or that remain unset must **not** trigger a mutual-exclusion conflict.
- When two or more distinct options sharing a mutual-exclusion group are provided, raise `click.UsageError` (associated with the `Context`) whose message:
  - indicates the options are mutually exclusive (contains `"mutually exclusive"`),
  - includes the mutual-exclusion group name, and
  - includes each conflicting option's error hint (e.g., `'--json'`, `'--yaml'`).
- Options in different mutual-exclusion groups must not conflict with one another. An option belonging to multiple groups participates in each group independently.
- Mutual-exclusion validation must not interfere with `--help` (so passing conflicting options alongside `--help` still prints help and exits cleanly) and must be skipped when `ctx.resilient_parsing` is `True`.
- `click.Group` and its subcommands must validate their own options independently (the same group name on a parent group and a subcommand must not cross-collide).

### 3. Help Output & Introspection
- Update `click.types.OptionHelpExtra` and `Option.get_help_extra(ctx)` so that when `self.mutually_exclusive` is non-empty, `extra["mutually_exclusive"]` is set to `self.mutually_exclusive`. When `mutually_exclusive` is empty, do not add the key.
- In `Option.get_help_record(ctx)` (and `--help` output), when `"mutually_exclusive"` is present in `get_help_extra(ctx)`, append `mutually exclusive: <group1>, <group2>` to the bracketed option metadata.
- In `Option.to_info_dict()`, when `self.mutually_exclusive` is non-empty, include `"mutually_exclusive": list(self.mutually_exclusive)`. When empty, omit the key so existing info dicts remain unchanged.

## Working Environment
- Repository root: `/app` (`pallets/click`, editable-installed in the Python environment).
- Run `pytest` from `/app` to verify all existing tests continue to pass alongside your changes.
