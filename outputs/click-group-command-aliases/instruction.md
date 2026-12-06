# Group Subcommand Aliases (`aliases`)

Add support for registering subcommand aliases on `click.Group` via `Group.add_command(..., aliases=...)` and `@group.command(aliases=...)` (as well as `@group.group(aliases=...)`).

## Requirements

### 1. Alias Registration & Validation
- Update `Group.add_command(self, cmd: Command, name: str | None = None, aliases: Sequence[str] | str | None = None)` to accept optional `aliases`.
- Update `Group.command` (and `Group.group`, which delegates to `Group.command` / `add_command`) to forward `aliases` when registering the subcommand.
- Normalize `aliases`:
  - `None` or empty sequence -> `()`.
  - Single `str` -> 1-tuple after stripping whitespace.
  - Sequence of `str` (excluding `bytes`/`bytearray`) -> stripped, deduplicated preserving order.
  - Non-string / `bytes` / invalid type raises `TypeError`; empty or whitespace-only alias raises `ValueError`.
- Collision rules (raise `ValueError` in `add_command`):
  - An alias cannot equal the command's own canonical `name`.
  - An alias cannot collide with any existing command name or existing alias on the group.
  - A new command's canonical `name` cannot collide with an existing alias on the group.

### 2. Command Resolution, Help, Suggestions, and Completion
- `Group.get_command(ctx, cmd_name)` must resolve both canonical command names and registered aliases to the target `Command`.
- `Group.resolve_command(ctx, args)` must dispatch registered aliases and include registered aliases in `NoSuchCommand(..., possibilities=...)` so mistyped aliases produce close-match suggestions.
- `Group.format_commands(ctx, formatter)` must display registered aliases next to the command name as `<name> (<alias1>, <alias2>)` in `--help` output (leaving commands without aliases unchanged).
- `Group.shell_complete(ctx, incomplete)` must include matching aliases for non-hidden commands.
- `Group.to_info_dict(ctx)` must include `"aliases": {cmd_name: list(aliases), ...}` **only** when at least one alias is registered on the group (omitting `"aliases"` otherwise so existing info dicts remain unchanged).

## Working Environment
- Repository root: `/app` (`pallets/click`, editable-installed in the Python environment).
- Run `pytest` from `/app` to verify all existing tests continue to pass alongside your changes.
