import json
import pytest

import click
from click.testing import CliRunner


def test_keyvalue_init_validation_and_info_dict():
    with pytest.raises(ValueError):
        click.KeyValue(separator="")
    with pytest.raises(ValueError):
        click.KeyValue(on_duplicate="ignore")  # type: ignore[arg-type]

    kv = click.KeyValue(separator=":", key_type=str, value_type=int, on_duplicate="last")
    assert kv.get_metavar(click.Option(["--pair"])) == "KEY:VALUE"
    info = kv.to_info_dict()
    assert info["param_type"] == "KeyValue"
    assert info["separator"] == ":"
    assert info["on_duplicate"] == "last"
    assert info["value_type"]["param_type"] == "Int"


def test_keyvalue_single_and_embedded_separator():
    @click.command()
    @click.option("--set", "kv", type=click.KeyValue())
    def cli(kv):
        click.echo(json.dumps({"k": kv[0], "v": kv[1]} if kv else None))

    runner = CliRunner()
    res = runner.invoke(cli, ["--set", "url=https://example.com?a=1&b=2"])
    assert res.exit_code == 0
    assert json.loads(res.output) == {"k": "url", "v": "https://example.com?a=1&b=2"}

    assert runner.invoke(cli, ["--set", "missing_eq"]).exit_code == 2
    assert runner.invoke(cli, ["--set", "=nokey"]).exit_code == 2


def test_keyvalue_subtypes():
    @click.command()
    @click.option("--port", type=click.KeyValue(key_type=click.Choice(["http", "https"]), value_type=int))
    def cli(port):
        click.echo(f"{port[0]}:{port[1] + 1}")

    runner = CliRunner()
    res = runner.invoke(cli, ["--port", "http=80"])
    assert res.exit_code == 0
    assert res.output.strip() == "http:81"
    assert runner.invoke(cli, ["--port", "ftp=21"]).exit_code == 2
    assert runner.invoke(cli, ["--port", "http=abc"]).exit_code == 2


def test_keyvalue_multiple_duplicate_error():
    @click.command()
    @click.option("-D", "defines", multiple=True, type=click.KeyValue(on_duplicate="error"))
    def cli(defines):
        click.echo(json.dumps(defines, sort_keys=True))

    runner = CliRunner()
    res_empty = runner.invoke(cli, [])
    assert res_empty.exit_code == 0
    assert json.loads(res_empty.output) == {}

    res_ok = runner.invoke(cli, ["-D", "a=1", "-D", "b=2"])
    assert res_ok.exit_code == 0
    assert json.loads(res_ok.output) == {"a": "1", "b": "2"}

    res_dup = runner.invoke(cli, ["-D", "a=1", "-D", "a=2"])
    assert res_dup.exit_code == 2
    assert "duplicate" in res_dup.output.lower()


def test_keyvalue_multiple_last_and_list():
    @click.command()
    @click.option("--last", multiple=True, type=click.KeyValue(value_type=int, on_duplicate="last"))
    @click.option("--all", "all_vals", multiple=True, type=click.KeyValue(value_type=int, on_duplicate="list"))
    def cli(last, all_vals):
        click.echo(json.dumps({"last": last, "all": all_vals}, sort_keys=True))

    res = CliRunner().invoke(
        cli, ["--last", "x=1", "--last", "x=2", "--all", "y=10", "--all", "y=20"]
    )
    assert res.exit_code == 0
    assert json.loads(res.output) == {"last": {"x": 2}, "all": {"y": [10, 20]}}


def test_keyvalue_tuple_and_help_metavar():
    kv = click.KeyValue(separator=":")
    assert kv.convert(("host", "localhost"), None, None) == ("host", "localhost")

    @click.command()
    @click.option("--map", "m", type=click.KeyValue(separator=":"))
    def cli(m):
        pass

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "KEY:VALUE" in res.output
