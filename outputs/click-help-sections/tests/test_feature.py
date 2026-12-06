import pytest

import click
from click.testing import CliRunner


def test_help_section_validation():
    cmd = click.Command("run")
    assert cmd.help_section is None
    opt = click.Option(["--flag"], help_section="  Output Options  ")
    assert opt.help_section == "Output Options"

    with pytest.raises(TypeError):
        click.Command("bad", help_section=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        click.Command("empty", help_section="   ")
    with pytest.raises(ValueError):
        click.Option(["--bad"], help_section="")


def test_option_help_sections_ordering_and_hidden():
    @click.command()
    @click.option("--format", "fmt", help="Output format.", help_section="Output Options")
    @click.option("--quiet", is_flag=True, help="Quiet mode.")
    @click.option("--color", is_flag=True, help="Colorize.", help_section="Output Options")
    @click.option("--secret", hidden=True, help="Hidden.", help_section="Secret Options")
    def cli(fmt, quiet, color, secret):
        pass

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    out = res.output
    assert "Output Options:" in out
    assert "Options:" in out
    assert "Secret Options:" not in out
    assert out.index("Output Options:") < out.index("Options:")
    assert out.index("--format") < out.index("--quiet")
    assert out.index("--color") < out.index("--quiet")


def test_group_command_help_sections_and_hidden():
    @click.group()
    def cli():
        pass

    @cli.command(help_section="Core Commands")
    def init():
        """Initialize project."""

    @cli.command()
    def status():
        """Show status."""

    @cli.command(help_section="Admin Commands", hidden=True)
    def purge():
        """Hidden admin command."""

    @cli.command(help_section="Core Commands")
    def build():
        """Build artifacts."""

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    out = res.output
    assert "Core Commands:" in out
    assert "Commands:" in out
    assert "Admin Commands:" not in out
    assert out.index("Core Commands:") < out.index("Commands:")
    assert "init" in out and "build" in out and "status" in out


def test_help_section_info_dict_compatibility():
    plain_cmd = click.Command("plain")
    plain_opt = click.Option(["--plain"])
    assert "help_section" not in plain_opt.to_info_dict()
    with click.Context(plain_cmd) as ctx:
        assert "help_section" not in plain_cmd.to_info_dict(ctx)

    sec_opt = click.Option(["--fmt"], help_section="Output")
    sec_cmd = click.Command("sec", params=[sec_opt], help_section="Core")
    assert sec_opt.to_info_dict()["help_section"] == "Output"
    with click.Context(sec_cmd) as ctx:
        assert sec_cmd.to_info_dict(ctx)["help_section"] == "Core"


def test_help_section_preserves_execution():
    @click.group()
    def cli():
        pass

    @cli.command(help_section="Work")
    @click.option("--name", default="world", help_section="Inputs")
    def greet(name):
        click.echo(f"hello {name}")

    res = CliRunner().invoke(cli, ["greet", "--name", "click"])
    assert res.exit_code == 0
    assert res.output.strip() == "hello click"


def test_help_section_argument_info_dict():
    arg = click.Argument(["target"], help_section="Positional")
    assert arg.help_section == "Positional"
    assert arg.to_info_dict()["help_section"] == "Positional"
