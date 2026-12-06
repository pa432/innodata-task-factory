import pytest

import click
from click.testing import CliRunner


def test_group_aliases_dispatch_and_help():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["co", "chk"])
    @click.argument("branch")
    def checkout(branch):
        """Switch branches."""
        click.echo(f"checked out {branch}")

    @cli.command()
    def status():
        """Show status."""
        click.echo("clean")

    runner = CliRunner()
    assert runner.invoke(cli, ["checkout", "main"]).output.strip() == "checked out main"
    assert runner.invoke(cli, ["co", "dev"]).output.strip() == "checked out dev"
    assert runner.invoke(cli, ["chk", "fix"]).output.strip() == "checked out fix"

    help_res = runner.invoke(cli, ["--help"])
    assert help_res.exit_code == 0
    assert "checkout (co, chk)" in help_res.output


def test_group_aliases_add_command_and_nested_group():
    @click.group()
    def cli():
        pass

    @click.group()
    def config():
        pass

    @config.command(aliases=["ls"])
    def list_keys():
        click.echo("keys")

    cli.add_command(config, aliases=["cfg"])
    res = CliRunner().invoke(cli, ["cfg", "ls"])
    assert res.exit_code == 0
    assert res.output.strip() == "keys"


def test_group_aliases_validation_and_collisions():
    @click.group()
    def cli():
        pass

    @click.command()
    def build():
        pass

    with pytest.raises(TypeError):
        cli.add_command(build, aliases=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        cli.add_command(build, aliases="   ")
    with pytest.raises(ValueError):
        cli.add_command(build, aliases=["build"])

    cli.add_command(build, aliases=["b"])

    @click.command()
    def b():
        pass

    with pytest.raises(ValueError):
        cli.add_command(b)

    @click.command()
    def test():
        pass

    with pytest.raises(ValueError):
        cli.add_command(test, aliases=["build"])
    with pytest.raises(ValueError):
        cli.add_command(test, aliases=["b"])


def test_group_aliases_suggestions_and_completion():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["checkout-branch"])
    def checkout():
        """Checkout a branch."""

    res = CliRunner().invoke(cli, ["checkout-brnch"])
    assert res.exit_code == 2
    assert "checkout-branch" in res.output

    with click.Context(cli) as ctx:
        completions = [c.value for c in cli.shell_complete(ctx, "check")]
        assert "checkout" in completions
        assert "checkout-branch" in completions


def test_group_aliases_info_dict_compatibility():
    plain_grp = click.Group("cli", [click.Command("run")])
    with click.Context(plain_grp) as ctx:
        assert "aliases" not in plain_grp.to_info_dict(ctx)

    alias_grp = click.Group("cli")
    alias_grp.add_command(click.Command("run"), aliases=["r"])
    with click.Context(alias_grp) as ctx:
        info = alias_grp.to_info_dict(ctx)
        assert info["aliases"] == {"run": ["r"]}


def test_group_aliases_subcommand_help_works():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["rm"])
    def remove():
        """Remove item."""

    res = CliRunner().invoke(cli, ["rm", "--help"])
    assert res.exit_code == 0
    assert "Remove item." in res.output
