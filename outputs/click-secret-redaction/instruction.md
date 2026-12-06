# Redacted Secret Parameter Masking (`redact=True`)

Add support for `redact: bool = False` on `click.Parameter` (and therefore `click.Option` and `click.Argument`) so sensitive parameter values are masked in error messages, help output, and introspection dictionaries.

## Requirements

### 1. Parameter Attribute
- Add an optional keyword parameter `redact: bool = False` to `click.Parameter.__init__` and store `self.redact = bool(redact)`.
- `click.Option` and `click.Argument` inherit this parameter automatically (so `@click.option(..., redact=True)` and `@click.argument(..., redact=True)` work).

### 2. Error Message Redaction
- When `Parameter.process_value(ctx, value)` raises `click.BadParameter` (including subclasses/type conversion failures or callback validation errors) on a parameter where `self.redact` is `True`:
  - Replace occurrences of the offending value (both `repr(value)` and `str(value)`, for non-empty non-`None`/`UNSET` values; for sequences/tuples, also redact each element's `repr`/`str`) in `exc.message` with `"***"` before re-raising.
  - Ensure `MissingParameter` is unaffected (no value was supplied).
- The actual parsed value returned to the command callback must **not** be altered or masked.

### 3. Help Output & Introspection
- In `Option.get_help_extra(ctx)`, when `self.redact` is `True` and `"default"` is present in `extra`, replace `extra["default"]` with `"***"` (so `--help` with `show_default=True` displays `[default: ***]`).
- In `Parameter.to_info_dict()` and `Option.to_info_dict()`:
  - When `self.redact` is `True`, include `"redact": True` in the returned dictionary, and if `"default"` is not `None`, replace `"default"` with `"***"`.
  - When `self.redact` is `False`, do **not** add a `"redact"` key so existing `to_info_dict()` outputs remain unchanged.

## Working Environment
- Repository root: `/app` (`pallets/click`, editable-installed in the Python environment).
- Run `pytest` from `/app` to verify all existing tests continue to pass alongside your changes.
