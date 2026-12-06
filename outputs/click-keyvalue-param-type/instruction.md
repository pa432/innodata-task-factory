# Structured `KeyValue` `ParamType`

Add a `KeyValue` parameter type (`click.types.KeyValue`, exported as `click.KeyValue`) for parsing and validating key-value pairs such as `KEY=VALUE`.

## Requirements

### 1. `KeyValue` Class & Constructor
- Implement `KeyValue(ParamType[tuple[t.Any, t.Any]])` in `src/click/types.py` and re-export `KeyValue` in `src/click/__init__.py`.
- Constructor signature:
  `KeyValue(separator: str = "=", key_type: ParamType[t.Any] | t.Any | None = None, value_type: ParamType[t.Any] | t.Any | None = None, on_duplicate: t.Literal["error", "last", "list"] = "error")`
- Validation in `__init__`:
  - `separator` must be a non-empty `str`; otherwise raise `ValueError`.
  - `on_duplicate` must be `"error"`, `"last"`, or `"list"`; otherwise raise `ValueError`.
  - `key_type` and `value_type` are converted via `convert_type(...)` (defaulting to `STRING` when `None`).
- Set `name = "key_value"` and implement `get_metavar(self, param, ctx=None)` returning `f"KEY{self.separator}VALUE"`.

### 2. Parsing & Validation (`convert`)
- When `convert(value, param, ctx)` receives a `str`:
  - Split once (`value.split(self.separator, 1)`). If `self.separator` is not present or the key portion is empty, call `self.fail(...)` (raising `BadParameter`).
  - Convert the key via `self.key_type(raw_key, param=param, ctx=ctx)` and the value via `self.value_type(raw_val, param=param, ctx=ctx)`, returning `(key, val)`.
  - Values containing additional separator characters (e.g. `url=https://a?x=1`) must preserve the remainder in `raw_val`.
- When `convert` receives a 2-tuple `(raw_key, raw_val)`, validate both elements through `key_type` and `value_type` and return `(key, val)`.
- For any other non-`None` input, call `self.fail(...)`.

### 3. `multiple=True` Dictionary Merging & Introspection
- When a `Parameter` uses `type=click.KeyValue(...)` and `multiple=True`:
  - `Parameter.type_cast_value` must merge the converted `(key, val)` pairs into a `dict` according to `on_duplicate`:
    - `"error"`: raise `click.BadParameter` mentioning the duplicate key if a key appears more than once.
    - `"last"`: overwrite earlier values with the latest value.
    - `"list"`: collect values per key in a `list` (preserving order).
  - If no values are supplied (`value is None`), return `{}`.
- Implement `KeyValue.to_info_dict()` returning:
  `{"param_type": "KeyValue", "name": self.name, "separator": self.separator, "on_duplicate": self.on_duplicate, "key_type": self.key_type.to_info_dict(), "value_type": self.value_type.to_info_dict()}`.

## Working Environment
- Repository root: `/app` (`pallets/click`, editable-installed in the Python environment).
- Run `pytest` from `/app` to verify all existing tests continue to pass alongside your changes.
