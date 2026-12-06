import pytest

import click
from click.testing import CliRunner


def test_mutually_exclusive_normalization_and_validation():
    opt_none = click.Option(["--a"])
    assert opt_none.mutually_exclusive == ()

    opt_str = click.Option(["--b"], mutually_exclusive="format")
    assert opt_str.mutually_exclusive == ("format",)

    opt_seq = click.Option(["--c"], mutually_exclusive=["alpha", " beta ", "alpha"])
    assert opt_seq.mutually_exclusive == ("alpha", "beta")

    with pytest.raises(TypeError):
        click.Option(["--bad-type"], mutually_exclusive=123)  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        click.Option(["--bad-bytes"], mutually_exclusive=b"format")  # type: ignore[arg-type]

    with pytest.raises(TypeError):
        click.Option(["--bad-item"], mutually_exclusive=["ok", 42])  # type: ignore[list-item]

    with pytest.raises(ValueError):
        click.Option(["--empty"], mutually_exclusive="")

    with pytest.raises(ValueError):
        click.Option(["--blank"], mutually_exclusive=["valid", "   "])


def test_mutually_exclusive_cli_basic():
    @click.command()
    @click.option("--json", "as_json", is_flag=True, mutually_exclusive="format")
    @click.option("--yaml", "as_yaml", is_flag=True, mutually_exclusive="format")
    def cli(as_json, as_yaml):
        click.echo(f"json={as_json},yaml={as_yaml}")

    runner = CliRunner()

    res_none = runner.invoke(cli, [])
    assert res_none.exit_code == 0
    assert res_none.output.strip() == "json=False,yaml=False"

    res_json = runner.invoke(cli, ["--json"])
    assert res_json.exit_code == 0
    assert res_json.output.strip() == "json=True,yaml=False"

    res_yaml = runner.invoke(cli, ["--yaml"])
    assert res_yaml.exit_code == 0
    assert res_yaml.output.strip() == "json=False,yaml=True"

    res_both = runner.invoke(cli, ["--json", "--yaml"])
    assert res_both.exit_code == 2
    assert "--json" in res_both.output
    assert "--yaml" in res_both.output
    assert "mutually exclusive" in res_both.output.lower()
    assert "format" in res_both.output


def test_mutually_exclusive_three_options_and_multiple_groups():
    @click.command()
    @click.option("--a", is_flag=True, mutually_exclusive="g1")
    @click.option("--b", is_flag=True, mutually_exclusive=["g1", "g2"])
    @click.option("--c", is_flag=True, mutually_exclusive="g1")
    @click.option("--d", is_flag=True, mutually_exclusive="g2")
    def cli(a, b, c, d):
        click.echo(f"{a},{b},{c},{d}")

    runner = CliRunner()

    # Different groups do not conflict
    assert runner.invoke(cli, ["--a", "--d"]).exit_code == 0

    # Shared g2 conflict
    res_bd = runner.invoke(cli, ["--b", "--d"])
    assert res_bd.exit_code == 2
    assert "--b" in res_bd.output
    assert "--d" in res_bd.output

    # Three conflicting options in g1
    res_abc = runner.invoke(cli, ["--a", "--b", "--c"])
    assert res_abc.exit_code == 2
    assert "--a" in res_abc.output
    assert "--b" in res_abc.output
    assert "--c" in res_abc.output


def test_mutually_exclusive_defaults_and_default_map_do_not_conflict():
    @click.command()
    @click.option("--mode-a", default="fast", mutually_exclusive="mode")
    @click.option("--mode-b", default="slow", mutually_exclusive="mode")
    @click.option("-v", "--verbose", count=True, mutually_exclusive="verbosity")
    @click.option("-q", "--quiet", is_flag=True, default=False, mutually_exclusive="verbosity")
    def cli(mode_a, mode_b, verbose, quiet):
        click.echo(f"{mode_a}:{mode_b}:{verbose}:{quiet}")

    runner = CliRunner()

    assert runner.invoke(cli, []).exit_code == 0
    assert runner.invoke(cli, ["--mode-a", "x"]).exit_code == 0
    assert runner.invoke(cli, ["-vv"]).exit_code == 0
    assert runner.invoke(cli, [], default_map={"mode_a": "mapped"}).exit_code == 0
    assert runner.invoke(cli, ["--mode-b", "y"], default_map={"mode_a": "mapped"}).exit_code == 0

    assert runner.invoke(cli, ["--mode-a", "x", "--mode-b", "y"]).exit_code == 2
    assert runner.invoke(cli, ["-v", "--quiet"]).exit_code == 2


def test_mutually_exclusive_envvar_and_prompt():
    @click.command()
    @click.option("--token", envvar="APP_TOKEN", mutually_exclusive="auth")
    @click.option("--user", envvar="APP_USER", mutually_exclusive="auth")
    def cli_env(token, user):
        click.echo(f"{token}:{user}")

    runner = CliRunner()

    # Empty envvar should not count as provided
    res_empty_env = runner.invoke(cli_env, ["--token", "t1"], env={"APP_USER": ""})
    assert res_empty_env.exit_code == 0

    # Envvar + CLI conflict
    res_env_cli = runner.invoke(cli_env, ["--token", "t1"], env={"APP_USER": "alice"})
    assert res_env_cli.exit_code == 2
    assert "--token" in res_env_cli.output
    assert "--user" in res_env_cli.output

    # Envvar + Envvar conflict
    res_env_env = runner.invoke(cli_env, [], env={"APP_TOKEN": "t1", "APP_USER": "alice"})
    assert res_env_env.exit_code == 2

    # Auto envvar prefix conflict
    @click.command()
    @click.option("--alpha", mutually_exclusive="pair")
    @click.option("--beta", mutually_exclusive="pair")
    def cli_auto(alpha, beta):
        click.echo(f"{alpha}:{beta}")

    res_auto = runner.invoke(
        cli_auto, ["--alpha", "1"], env={"MYAPP_BETA": "2"}, auto_envvar_prefix="MYAPP"
    )
    assert res_auto.exit_code == 2

    # Prompt + CLI conflict
    @click.command()
    @click.option("--secret", prompt=True, prompt_required=False, mutually_exclusive="creds")
    @click.option("--keyfile", mutually_exclusive="creds")
    def cli_prompt(secret, keyfile):
        click.echo(f"{secret}:{keyfile}")

    res_prompt = runner.invoke(cli_prompt, ["--secret", "--keyfile", "k.pem"], input="s3cr3t\n")
    assert res_prompt.exit_code == 2


def test_mutually_exclusive_groups_and_subcommands():
    @click.group()
    @click.option("--verbose", is_flag=True, mutually_exclusive="out")
    @click.option("--quiet", is_flag=True, mutually_exclusive="out")
    def cli(verbose, quiet):
        pass

    @cli.command()
    @click.option("--fast", is_flag=True, mutually_exclusive="out")
    @click.option("--thorough", is_flag=True, mutually_exclusive="out")
    def run(fast, thorough):
        click.echo(f"fast={fast},thorough={thorough}")

    runner = CliRunner()

    # Same group name "out" on parent group and subcommand must not cross-collide
    res_ok = runner.invoke(cli, ["--verbose", "run", "--fast"])
    assert res_ok.exit_code == 0
    assert res_ok.output.strip() == "fast=True,thorough=False"

    # Conflict on parent group
    res_grp = runner.invoke(cli, ["--verbose", "--quiet", "run"])
    assert res_grp.exit_code == 2

    # Conflict on subcommand
    res_sub = runner.invoke(cli, ["run", "--fast", "--thorough"])
    assert res_sub.exit_code == 2


def test_mutually_exclusive_help_and_resilient_parsing():
    @click.command()
    @click.option("--json", is_flag=True, help="JSON output.", mutually_exclusive="format")
    @click.option("--yaml", is_flag=True, help="YAML output.", mutually_exclusive="format")
    def cli(json, yaml):
        pass

    runner = CliRunner()

    # --help should still succeed even if conflicting options appear
    res_help = runner.invoke(cli, ["--json", "--yaml", "--help"])
    assert res_help.exit_code == 0
    assert "mutually exclusive: format" in res_help.output

    # resilient_parsing should not raise UsageError
    with click.Context(cli, resilient_parsing=True) as ctx:
        cli.parse_args(ctx, ["--json", "--yaml"])
        assert ctx.params["json"] is True
        assert ctx.params["yaml"] is True


def test_mutually_exclusive_info_dict_and_help_extra():
    opt_plain = click.Option(["--plain"])
    assert "mutually_exclusive" not in opt_plain.to_info_dict()

    opt_mutex = click.Option(["--json"], mutually_exclusive=["format", "output"])
    info = opt_mutex.to_info_dict()
    assert info["mutually_exclusive"] == ["format", "output"]

    cmd = click.Command("cmd", params=[opt_mutex])
    with click.Context(cmd) as ctx:
        assert opt_mutex.get_help_extra(ctx)["mutually_exclusive"] == ("format", "output")
