"""The lab contract (contract.json, CONTRACT.md) and the files Iceblink starts from.

    python -m datagen.contract engine-config --out iceblink.lab.toml
    python -m datagen.contract engine-env
    python -m datagen.contract ready

engine-config writes Iceblink's config for the lab from the contract. engine-env prints export
lines for the lab's fake credentials under the names Iceblink reads, refusing any name that
.env.example does not mention. ready checks the contract against its schema and prints the line
`make ci-lab` ends with.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import jsonschema

ROOT = Path(__file__).resolve().parents[3]
CONTRACT_PATH = ROOT / "contract.json"
SCHEMA_PATH = ROOT / "contract.schema.json"
ENV_EXAMPLE_PATH = ROOT / ".env.example"

# Iceblink takes the store's keys only from the AWS credential chain, so engine-env exports
# them under the chain's names. Each maps to a field of storage.credential_env.
ENGINE_CREDENTIALS = {
    "AWS_ACCESS_KEY_ID": "access_key_id",
    "AWS_SECRET_ACCESS_KEY": "secret_access_key",
}
# Iceblink accepts only AWS region names. RustFS does not check the region a request is signed
# for, so any valid name works; the lab's own region (local-01) is not one.
ENGINE_REGION = "us-east-1"
ENV_NAME = re.compile(r"^#?\s*([A-Z][A-Z0-9_]*)=", re.MULTILINE)


class ContractError(RuntimeError):
    """contract.json is missing, unreadable or does not match its schema."""


def load_json(path: Path) -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ContractError(f"cannot read {path.name}: {exc}") from exc
    return data


def load_contract() -> dict[str, Any]:
    """contract.json, checked against contract.schema.json."""
    contract = load_json(CONTRACT_PATH)
    validate(contract, load_json(SCHEMA_PATH))
    return contract


def validate(contract: Mapping[str, Any], schema: Mapping[str, Any]) -> None:
    validator = jsonschema.Draft202012Validator(schema)
    errors = sorted(validator.iter_errors(contract), key=lambda e: list(e.absolute_path))
    if errors:
        where = "/".join(str(p) for p in errors[0].absolute_path) or "(top level)"
        raise ContractError(
            f"contract.json does not match contract.schema.json at {where}: "
            f"{errors[0].message}. Fix contract.json, or change the schema and CONTRACT.md too."
        )


def toml_string(value: str) -> str:
    # JSON string escapes are valid TOML basic-string escapes.
    return json.dumps(value)


def render_engine_config(contract: Mapping[str, Any]) -> str:
    """iceblink.lab.toml for this contract. Holds no secrets."""
    endpoints, storage = contract["endpoints"], contract["storage"]
    prefix = f"s3://{storage['bucket']}/{storage['key_prefix']}"
    lines = [
        "# iceblink.lab.toml: Iceblink's config for the local lab (make up). Written by",
        "# make engine-config from contract.json: change the contract, not this file.",
        "#",
        "# Iceblink takes the store's keys only from the AWS chain, never from this file.",
        '# eval "$(make -s engine-env)" exports the lab\'s fake keys as AWS_ACCESS_KEY_ID and',
        "# AWS_SECRET_ACCESS_KEY.",
        "",
        "[server]",
        f"pg_listen = {toml_string(endpoints['postgres']['address'])}",
        "",
        "[catalog]",
        "# Lakekeeper, published on this host (ADR 0005).",
        f"uri = {toml_string(endpoints['catalog_url'])}",
        f"warehouse = {toml_string(endpoints['warehouse'])}",
        "",
        "[storage]",
        "# Iceblink accepts only AWS region names, so not the lab's local-01. RustFS does not",
        "# check the region requests are signed for.",
        f"region = {toml_string(ENGINE_REGION)}",
        f"endpoint = {toml_string(endpoints['s3_url'])}",
        f"path_style = {'true' if storage['path_style'] else 'false'}",
        "# The bucket's warehouse prefix: Iceblink reads nothing outside it.",
        f"allowed_prefixes = [{toml_string(prefix)}]",
        "allow_local_files = false",
    ]
    return "\n".join(lines) + "\n"


def env_example_names(text: str) -> set[str]:
    """Variable names .env.example mentions, set or commented out (# NAME=value)."""
    return set(ENV_NAME.findall(text))


def engine_env(
    contract: Mapping[str, Any], env: Mapping[str, str], allowed: set[str]
) -> dict[str, str]:
    """The variables engine-env exports, with their values from the environment (.env)."""
    sources = {
        name: contract["storage"]["credential_env"][field]
        for name, field in ENGINE_CREDENTIALS.items()
    }
    password = contract["test_user"]["password_env"]
    sources[password] = password
    exported = {}
    for name, source in sources.items():
        if name not in allowed:
            raise ContractError(f"engine-env would print {name}, which .env.example never names")
        value = env.get(source)
        if not value:
            raise ContractError(
                f"{source} is not set in .env; copy its line from .env.example, "
                "or delete .env and let make create it again"
            )
        exported[name] = value
    return exported


def write_engine_config(out: Path) -> None:
    out.write_text(render_engine_config(load_contract()), encoding="utf-8", newline="\n")
    print(f"engine-config: wrote {out}")


def print_engine_env() -> None:
    allowed = env_example_names(ENV_EXAMPLE_PATH.read_text(encoding="utf-8"))
    for name, value in engine_env(load_contract(), os.environ, allowed).items():
        print(f"export {name}={shlex.quote(value)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m datagen.contract", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    config = sub.add_parser("engine-config", help="write Iceblink's config for the lab")
    config.add_argument("--out", type=Path, required=True)
    sub.add_parser("engine-env", help="print export lines for the lab's fake credentials")
    sub.add_parser("ready", help="check the contract and print the ready line")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        if args.command == "engine-config":
            write_engine_config(args.out)
        elif args.command == "engine-env":
            print_engine_env()
        else:
            print(f"iceblink-lab ready: contract v{load_contract()['version']}")
    except ContractError as exc:
        print(f"{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
