"""The lab contract: contract.json, contract.schema.json and CONTRACT.md agree with each other
and with the code, and after `make ci-lab` everything the contract names is really there.

The tests marked stack run `make ci-lab` (twice) and `make append`, so they replace the data
the lab holds. CI's stack job runs them through `make test-stack`.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import boto3
import pytest
import requests

from checks.compute import TPCH_SCALE_FACTORS
from checks.run_engine import DEFAULT_DSN
from datagen import contract as lab_contract
from datagen.bootstrap import warehouse_request
from datagen.catalog import open_catalog
from datagen.contract import ContractError
from datagen.generate import PROFILES
from datagen.settings import REQUIRED, Settings
from datagen.tpch import TABLES as TPCH_TABLES
from datagen.tpch import namespace_for, parse_scale_factor

ROOT = Path(__file__).resolve().parents[1]
READY = "iceblink-lab ready: contract v1"
FAKE = {"ICEBLINK_LAB_S3_ACCESS_KEY": "a", "ICEBLINK_LAB_S3_SECRET_KEY": "s"}


def contract() -> dict[str, Any]:
    return lab_contract.load_contract()


def schema() -> dict[str, Any]:
    return lab_contract.load_json(lab_contract.SCHEMA_PATH)


def env_example() -> dict[str, str]:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    return dict(re.findall(r"^([A-Z][A-Z0-9_]*)=(.*)$", text, re.MULTILINE))


def schema_fields(node: dict[str, Any], prefix: str = "") -> set[str]:
    """Every field path the schema allows, as CONTRACT.md writes them."""
    if "$ref" in node:
        node = schema()["$defs"][node["$ref"].rsplit("/", 1)[-1]]
    fields: set[str] = set()
    for name, child in node.get("properties", {}).items():
        path = f"{prefix}.{name}" if prefix else name
        fields |= {path} | schema_fields(child, path)
    extra = node.get("additionalProperties")
    if isinstance(extra, dict):
        names = node["propertyNames"]
        if "$ref" in names:
            names = schema()["$defs"][names["$ref"].rsplit("/", 1)[-1]]
        path = f"{prefix}.<{names['title']}>"
        fields |= {path} | schema_fields(extra, path)
    if node.get("type") == "array":
        fields |= {f"{prefix}[]"} | schema_fields(node["items"], f"{prefix}[]")
    return fields


def documented_fields() -> set[str]:
    text = (ROOT / "CONTRACT.md").read_text(encoding="utf-8")
    fields_section = text.split("## Fields", 1)[1]
    return set(re.findall(r"^\| `([^`]+)` \|", fields_section, re.MULTILINE))


def make_targets_with_help() -> set[str]:
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    return set(re.findall(r"^([a-z][a-z-]*):.*## ", text, re.MULTILINE))


def all_paths(data: dict[str, Any]) -> list[str]:
    files = data["files"]
    paths = [files["engine_config"], files["queries"]]
    for group in ("profiles", "tpch"):
        for entry in files[group].values():
            paths += entry.values()
    return paths


# Hermetic: no Docker, no network.


def test_contract_matches_its_schema() -> None:
    assert contract()["version"] == 1


@pytest.mark.parametrize(
    ("change", "where"),
    [
        (lambda c: c.update(version=2), "version"),
        (lambda c: c.update(extra=True), "(top level)"),
        (lambda c: c["endpoints"].update(s3_url="http://0.0.0.0:9000"), "endpoints/s3_url"),
        (lambda c: c["files"].update(queries="checks\\queries"), "files/queries"),
        (lambda c: c["files"].update(queries="../outside"), "files/queries"),
        (lambda c: c["storage"]["credential_env"].update(access_key_id="a"), "storage"),
        (lambda c: c["test_user"].pop("password_env"), "test_user"),
    ],
)
def test_schema_rejects_contracts_that_break_its_rules(change: Any, where: str) -> None:
    broken = copy.deepcopy(contract())
    change(broken)
    with pytest.raises(ContractError, match=re.escape(where)):
        lab_contract.validate(broken, schema())


def test_contract_md_documents_exactly_the_schemas_fields() -> None:
    assert documented_fields() == schema_fields(schema())


def test_contract_agrees_with_the_lab_settings() -> None:
    settings, data = Settings.from_env(FAKE), contract()
    assert data["endpoints"]["s3_url"] == settings.s3_endpoint == settings.warehouse_endpoint
    assert data["endpoints"]["catalog_url"] == settings.rest_catalog_url
    assert data["endpoints"]["warehouse"] == settings.warehouse
    assert data["storage"]["bucket"] == settings.bucket
    assert data["storage"]["key_prefix"] == settings.key_prefix
    profile = warehouse_request(settings)["storage-profile"]
    assert data["storage"]["path_style"] is profile["path-style-access"]
    assert tuple(data["storage"]["credential_env"].values()) == REQUIRED


def test_postgres_endpoint_is_where_check_engine_connects() -> None:
    postgres = contract()["endpoints"]["postgres"]
    assert f"postgresql://{postgres['address']}/{postgres['database']}" == DEFAULT_DSN


def test_tables_are_what_the_generator_writes() -> None:
    tables = contract()["tables"]
    for name in PROFILES:
        assert tables[name] == {
            "written_by": f"make data PROFILE={name}",
            "tables": [{"namespace": "sales", "table": "orders"}],
        }
    for sf in TPCH_SCALE_FACTORS:
        namespace = namespace_for(parse_scale_factor(sf))
        assert tables[f"tpch-sf{sf}"] == {
            "written_by": f"make data-tpch SF={sf}",
            "tables": [{"namespace": namespace, "table": t} for t in TPCH_TABLES],
        }
    assert len(tables) == len(PROFILES) + len(TPCH_SCALE_FACTORS)


def test_every_make_target_exists_with_a_description() -> None:
    assert set(contract()["make_targets"]) <= make_targets_with_help()


def test_profiles_with_files_are_profiles_with_expected_answers() -> None:
    files = contract()["files"]
    expected = {p.name for p in (ROOT / "checks" / "expected").iterdir() if p.is_dir()}
    assert set(files["profiles"]) == expected & set(PROFILES)
    assert {f"sf{sf}" for sf in TPCH_SCALE_FACTORS} == set(files["tpch"])


def test_committed_paths_exist() -> None:
    committed = [p for p in all_paths(contract()) if not p.startswith("data/")]
    assert [p for p in committed if not (ROOT / p).exists()] == []


def test_engine_config_is_what_the_contract_renders() -> None:
    committed = (ROOT / contract()["files"]["engine_config"]).read_text(encoding="utf-8")
    assert committed == lab_contract.render_engine_config(contract())
    config = tomllib.loads(committed)
    assert config["storage"]["allowed_prefixes"] == ["s3://iceblink-lab/warehouse/"]
    assert config["server"]["pg_listen"] == "127.0.0.1:5432"


def test_engine_env_exports_the_fake_keys_under_the_aws_names() -> None:
    env = env_example()
    allowed = lab_contract.env_example_names((ROOT / ".env.example").read_text("utf-8"))
    exported = lab_contract.engine_env(contract(), env, allowed)
    assert exported == {
        "AWS_ACCESS_KEY_ID": env["ICEBLINK_LAB_S3_ACCESS_KEY"],
        "AWS_SECRET_ACCESS_KEY": env["ICEBLINK_LAB_S3_SECRET_KEY"],
        "ICEBLINK_LAB_TEST_USER_PASSWORD": env["ICEBLINK_LAB_TEST_USER_PASSWORD"],
    }
    assert set(exported) <= allowed


def test_engine_env_refuses_a_name_env_example_never_mentions() -> None:
    allowed = {"AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"}
    with pytest.raises(ContractError, match="ICEBLINK_LAB_TEST_USER_PASSWORD"):
        lab_contract.engine_env(contract(), env_example(), allowed)


def test_test_user_password_is_obviously_fake() -> None:
    password = env_example()[contract()["test_user"]["password_env"]]
    assert password.startswith("iceblink-lab-")


# Stack: need Docker. They run make ci-lab twice and make append ROWS=n.


def make(*args: str) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("make")
    assert executable, "make not found on PATH"
    result = subprocess.run(
        [executable, *args], cwd=ROOT, capture_output=True, text=True, timeout=900, check=False
    )
    if result.returncode != 0:
        print(result.stdout, result.stderr)
    return result


@pytest.fixture(scope="module")
def ci_lab_runs() -> list[subprocess.CompletedProcess[str]]:
    return [make("ci-lab"), make("ci-lab")]


def last_line(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout.strip().splitlines()[-1]


def manifest_rows() -> int:
    path = ROOT / contract()["files"]["profiles"]["ci"]["manifest"]
    rows: int = json.loads(path.read_text(encoding="utf-8"))["total_rows"]
    return rows


def pyiceberg_rows() -> int:
    table = open_catalog(Settings.from_env(), "lab").load_table(("sales", "orders"))
    rows: int = table.scan(selected_fields=("order_id",)).to_arrow().num_rows
    return rows


@pytest.mark.stack
def test_ci_lab_prints_the_ready_line_on_every_run(
    ci_lab_runs: list[subprocess.CompletedProcess[str]],
) -> None:
    assert [r.returncode for r in ci_lab_runs] == [0, 0]
    assert [last_line(r) for r in ci_lab_runs] == [READY, READY]


@pytest.mark.stack
def test_every_lab_endpoint_answers(ci_lab_runs: list[subprocess.CompletedProcess[str]]) -> None:
    assert ci_lab_runs[-1].returncode == 0
    data, settings = contract(), Settings.from_env()
    endpoints = data["endpoints"]
    config = requests.get(
        f"{endpoints['catalog_url']}/v1/config",
        params={"warehouse": endpoints["warehouse"]},
        timeout=30,
    )
    assert config.status_code == 200, config.text
    s3 = boto3.client(
        "s3",
        endpoint_url=endpoints["s3_url"],
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
    )
    listing = s3.list_objects_v2(
        Bucket=data["storage"]["bucket"], Prefix=data["storage"]["key_prefix"], MaxKeys=1
    )
    assert listing["KeyCount"] == 1


@pytest.mark.stack
def test_lab_leaves_the_postgres_port_to_iceblink() -> None:
    """endpoints.postgres is where Iceblink listens, so no lab container may publish it."""
    port = contract()["endpoints"]["postgres"]["address"].rsplit(":", 1)[1]
    docker = shutil.which("docker")
    assert docker, "docker not found on PATH"
    result = subprocess.run(
        [docker, "compose", "--env-file", ".env.example", "config", "--format", "json"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    services = json.loads(result.stdout)["services"].values()
    published = {p.get("published") for s in services for p in s.get("ports", [])}
    assert port not in published


@pytest.mark.stack
def test_every_ci_table_loads_with_pyiceberg(
    ci_lab_runs: list[subprocess.CompletedProcess[str]],
) -> None:
    assert ci_lab_runs[-1].returncode == 0
    catalog = open_catalog(Settings.from_env(), "lab")
    for entry in contract()["tables"]["ci"]["tables"]:
        table = catalog.load_table((entry["namespace"], entry["table"]))
        assert table.current_snapshot() is not None


@pytest.mark.stack
def test_every_path_exists_after_ci_lab(
    ci_lab_runs: list[subprocess.CompletedProcess[str]],
) -> None:
    """Paths under data/ exist once their profile is written; ci-lab writes only ci."""
    assert ci_lab_runs[-1].returncode == 0
    files = contract()["files"]["profiles"]
    other_manifests = {entry["manifest"] for name, entry in files.items() if name != "ci"}
    paths = [p for p in all_paths(contract()) if p not in other_manifests]
    assert [p for p in paths if not (ROOT / p).exists()] == []


@pytest.mark.stack
def test_manifest_rows_match_pyiceberg_before_and_after_append(
    ci_lab_runs: list[subprocess.CompletedProcess[str]],
) -> None:
    assert ci_lab_runs[-1].returncode == 0
    before = manifest_rows()
    assert before == pyiceberg_rows() == PROFILES["ci"].total_rows
    assert make("append", "ROWS=214380").returncode == 0
    assert manifest_rows() == pyiceberg_rows() == before + 214_380


@pytest.mark.stack
def test_make_engine_env_prints_only_names_in_env_example() -> None:
    result = make("-s", "engine-env")
    assert result.returncode == 0
    names = re.findall(r"^export ([A-Z][A-Z0-9_]*)=", result.stdout, re.MULTILINE)
    lines = result.stdout.strip().splitlines()
    assert len(names) == len(lines) == 3
    allowed = lab_contract.env_example_names((ROOT / ".env.example").read_text("utf-8"))
    assert set(names) <= allowed
