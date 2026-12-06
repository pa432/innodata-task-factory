import click
from click.testing import CliRunner


def test_redact_default_false_and_preserves_info_dict():
    opt = click.Option(["--name"], default="alice")
    assert opt.redact is False
    info = opt.to_info_dict()
    assert "redact" not in info
    assert info["default"] == "alice"


def test_redact_preserves_parsed_value_for_callback():
    @click.command()
    @click.option("--token", redact=True)
    def cli(token):
        click.echo(f"got={token}")

    res = CliRunner().invoke(cli, ["--token", "s3cr3t-value"])
    assert res.exit_code == 0
    assert res.output.strip() == "got=s3cr3t-value"


def test_redact_masks_bad_parameter_type_error():
    @click.command()
    @click.option("--pin", type=int, redact=True)
    def cli(pin):
        click.echo(pin)

    res = CliRunner().invoke(cli, ["--pin", "hunter2"])
    assert res.exit_code == 2
    assert "hunter2" not in res.output
    assert "***" in res.output


def test_redact_masks_callback_bad_parameter_and_choice():
    def validate_key(ctx, param, value):
        if value and not value.startswith("sk-"):
            raise click.BadParameter(f"bad key {value!r}", ctx=ctx, param=param)
        return value

    @click.command()
    @click.option("--api-key", redact=True, callback=validate_key)
    @click.option("--env", type=click.Choice(["dev", "prod"]), redact=True)
    def cli(api_key, env):
        click.echo(f"{api_key}:{env}")

    runner = CliRunner()
    res1 = runner.invoke(cli, ["--api-key", "leaked-token-99"])
    assert res1.exit_code == 2
    assert "leaked-token-99" not in res1.output
    assert "***" in res1.output

    res2 = runner.invoke(cli, ["--env", "secret_stage"])
    assert res2.exit_code == 2
    assert "secret_stage" not in res2.output
    assert "***" in res2.output


def test_redact_masks_help_default_and_info_dict():
    @click.command()
    @click.option("--secret", default="top-secret-default", show_default=True, redact=True)
    def cli(secret):
        pass

    runner = CliRunner()
    res = runner.invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "top-secret-default" not in res.output
    assert "[default: ***]" in res.output

    opt = cli.params[0]
    info = opt.to_info_dict()
    assert info["redact"] is True
    assert info["default"] == "***"


def test_redact_argument_and_missing_parameter():
    @click.command()
    @click.argument("secret_arg", type=int, redact=True)
    def cli(secret_arg):
        click.echo(secret_arg)

    runner = CliRunner()
    res_missing = runner.invoke(cli, [])
    assert res_missing.exit_code == 2
    assert "Missing argument" in res_missing.output

    res_bad = runner.invoke(cli, ["not_an_int_secret"])
    assert res_bad.exit_code == 2
    assert "not_an_int_secret" not in res_bad.output
    assert "***" in res_bad.output
