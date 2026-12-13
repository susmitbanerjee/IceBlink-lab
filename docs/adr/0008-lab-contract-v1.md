# 0008: The lab contract, version 1

- Status: proposed
- Date: 2026-12-13

## Context

Iceblink's lab tests and its planned `make e2e` need to know where the lab's services are, how
its storage is laid out, which tables and files exist and which `make` targets they may call.
Today they hard-code these, and they have drifted: Iceblink's ADR 0014 found its lab tests
reading files the lab no longer writes, and its ADR 0024 (branch docs/e2e-lab-contract) stopped
`make e2e` because there was no contract.json, no `ci-lab`, `engine-config` or `engine-env`
target and no ready line. ADR 0024 lists what the e2e check needs from the lab.

This ADR is 0008, not 0006: 0006 and 0007 are taken by AWS lab and bench work in progress
on another branch.

## Decision

- **contract.json** at the repository root describes what exists, with `"version": 1`:
  endpoints, storage (credentials only as variable names), the tables each profile writes,
  the files per profile, the make targets Iceblink may call and the fake test user.
  **contract.schema.json** (JSON Schema 2020-12) checks its shape, and **CONTRACT.md**
  explains every field. `tests/test_contract.py` fails if the three disagree, or if the
  contract disagrees with the code: `datagen.settings`, the warehouse request, the generator's
  profiles and TPC-H tables, the Makefile and `.env.example`.
- **Breaking changes bump `version`.** Removing, renaming or changing the meaning of a field,
  moving a path, or removing a table or make target is breaking. A breaking change bumps
  `version` and lands with a matching iceblink pull request, which reads the new version.
  Adding a field, profile or target is not breaking. Iceblink refuses versions it does not know.
- **New targets.** `engine-config` writes `iceblink.lab.toml` from the contract and checks it
  with `$(ENGINE)/target/release/iceblink config check` when that binary exists. `engine-env`
  prints export lines for `eval "$(make -s engine-env)"`. `ci-lab` runs up, data, check and
  engine-config for `PROFILE=ci` and ends with `iceblink-lab ready: contract v1`. A failing
  step prints `ci-lab: step failed: <step>` and exits non-zero.
- **jsonschema** (MIT, maintained by the python-jsonschema project, pure Python with a
  `rpds-py` wheel through `referencing`) validates the contract, in `make ci-lab` and the tests.
  `types-jsonschema` gives mypy its types.

## Where the repository differs from the brief

The repository won in each case; the brief's intent is kept.

1. **The manifest already exists.** `make data` and `make append` have written
   `data/manifest-<profile>.json` since the data commit, rebuilt from the table's own
   snapshot summaries (`datagen.write.build_manifest`), with every field the brief asks for
   (snapshot IDs, data files, rows and bytes per day, totals, tool versions). Nothing was
   added. The stack tests already compared its total rows with a pyiceberg scan before and
   after `make append`; `test_contract.py` repeats that check on the data `ci-lab` writes.
2. **`ci-lab` does not run `make check` into the committed folder.** `make check` writes
   `checks/expected/<profile>/`, which is committed, and its PROVENANCE.json changes on every
   rebuild (snapshot IDs, table UUID). So `ci-lab` runs `make check PROFILE=ci
   EXPECTED=data/expected-ci` (a new knob; the default is unchanged) and then
   `python -m checks.compute diff`, which applies verify's rules to that folder. A clean
   checkout stays clean, and the step fails if the ci answers changed. `make verify` adds the
   TPC-H answers, which need DuckDB's tpch extension; CI runs it after `ci-lab`.
3. **`data PROFILE=ci` runs with `FORCE=1` inside `ci-lab`.** `make data` refuses when the
   table exists, so a second `ci-lab` would fail. With `FORCE=1` it rebuilds the table, so each
   run gives the same rows and files with new snapshot IDs.
4. **engine-env prints the AWS chain's names.** Iceblink reads the store's keys only from the
   AWS credential chain, so the export lines must be `AWS_ACCESS_KEY_ID` and
   `AWS_SECRET_ACCESS_KEY`, with the values of `ICEBLINK_LAB_S3_ACCESS_KEY` and
   `ICEBLINK_LAB_S3_SECRET_KEY`. `.env.example` names them in commented-out lines: set in `.env`,
   `uv run --env-file .env` would hand the fake keys to `make data CATALOG=glue` and the AWS
   targets and override the caller's own AWS profile. engine-env refuses to print any name
   `.env.example` does not mention, set or commented out. It also prints the test user's
   password variable.
5. **Endpoints.** The contract's endpoints are the four the brief names. Studio's address and
   the metrics endpoint are Iceblink's own settings, not the lab's, so they stay out of the
   contract. The Postgres address is where Iceblink listens when it runs against the lab, which
   is also `make check-engine`'s default DSN; a test keeps the two equal, and another checks
   that no lab container publishes that port.
6. **Profiles with files.** `files.profiles` lists every profile with committed expected answers:
   unit, ci and small (bench has none). A profile's manifest exists only after
   `make data PROFILE=<name>`; `ci-lab` writes only ci's.
7. **Engine region.** `iceblink.lab.toml` sets `region = "us-east-1"`. Iceblink accepts only
   AWS region names, and RustFS does not check the region requests are signed for; the lab's
   own `local-01` would fail Iceblink's config check.
8. **Windows.** The brief's portability rule makes WSL2 the supported Windows route, and the
   README says so. Git Bash with GNU make and uv still works for the targets above; it was used
   to run them for this change.

## Consequences

- Iceblink can replace its hard-coded lab paths with the contract (its ADR 0014 and 0024).
- Every new field, path or target now needs three edits (contract, schema, CONTRACT.md), and
  the test says which one is missing.
- A breaking change needs two coordinated pull requests. Revisit if that slows work down.
