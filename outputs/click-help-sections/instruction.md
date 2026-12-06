# Categorized Help Sections (`help_section`)

Add support for organizing subcommands and options into named help sections via `help_section: str | None = None` on `click.Command` and `click.Parameter` (inherited by `Option` and `Group`, and forwarded by `@click.command`, `@click.group`, and `@click.option`).

## Requirements

### 1. Attribute & Validation
- Add `help_section: str | None = None` to `Command.__init__` and `Parameter.__init__`.
- If `help_section` is `None`, store `None`.
- If `help_section` is provided:
  - Must be a `str` (otherwise raise `TypeError`).
  - Strip surrounding whitespace; if empty after stripping, raise `ValueError`.
  - Store the normalized string on `self.help_section`.

### 2. Help Formatting
- In `Command.format_options(ctx, formatter)`:
  - Group non-`Argument` options with visible help records (`param.get_help_record(ctx) is not None`) by `param.help_section or "Options"` in first-seen section order.
  - Emit each non-empty section using `with formatter.section(section_name): formatter.write_dl(opts)`.
  - Sections whose options are all `hidden=True` must not be emitted.
- In `Group.format_commands(ctx, formatter)`:
  - Group visible subcommands (`cmd is not None and not cmd.hidden`) by `cmd.help_section or "Commands"` in first-seen section order.
  - Compute the help width limit consistently across visible commands and emit each non-empty section via `with formatter.section(section_name): formatter.write_dl(rows)`.
  - Sections whose commands are all `hidden=True` must not be emitted.
- When `help_section` is `None` on all commands/options, `--help` output must remain identical to standard Click output.

### 3. Introspection (`to_info_dict`)
- In `Command.to_info_dict()`, `Parameter.to_info_dict()`, and `Option.to_info_dict()`:
  - Include `"help_section": self.help_section` **only** when `self.help_section is not None`.
  - When `help_section` is `None`, omit the key so existing `to_info_dict()` outputs remain unchanged.

## Working Environment
- Repository root: `/app` (`pallets/click`, editable-installed in the Python environment).
- Run `pytest` from `/app` to verify all existing tests continue to pass alongside your changes.
