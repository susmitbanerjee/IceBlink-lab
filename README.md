# iceblink-lab

iceblink-lab is the test bench for Iceblink: it brings up a local storage and
catalog stack, generates deterministic data with known answers, checks Iceblink's query results
against those answers, and runs benchmarks, all from a clean checkout and all through `make`.
It is not a product; anything that does not help test Iceblink does not belong here. See
[AGENTS.md](AGENTS.md) for the engineering rules, [docs/adr/](docs/adr/) for decisions, and
[CONTRIBUTING.md](CONTRIBUTING.md) to get started.

Iceblink reads [contract.json](contract.json) to find the lab's endpoints, tables, files and
targets; [CONTRACT.md](CONTRACT.md) explains it. `make ci-lab` brings up a ready lab for CI and
ends with `iceblink-lab ready: contract v1`.

Targets run under bash on Linux, macOS and WSL2. On Windows, the supported route is WSL2.

```console
$ make help
  help           List every target with its one-line description
  setup          Create .venv from uv.lock (Python, dev tools, iceblink-lab packages)
  lint           Run every linter and secret scan; fails on the first problem
  test           Run unit tests (everything not marked stack)
  fmt            Format code and apply safe lint fixes
  up             Start the stack, bootstrap the bucket and warehouse, then run the smoke test
  down           Stop the stack and keep its data volumes
  reset          Stop the stack and delete its data volumes
  logs           Follow the stack's logs
  smoke          Rerun the S3 and catalog smoke test against the running stack
  test-stack     Run the stack tests (they reset the stack and delete its data volumes)
  data           Write sales.orders for PROFILE=unit|ci|small|bench (CATALOG=lab|glue, FORCE=1)
  append         Append DAYS=n days after the last one, or ROWS=n rows to the last day
  data-tpch      Write the 8 TPC-H tables at SF=0.01 (or SF=1) into namespace tpch_sf<SF>
  golden         Regenerate tests/golden/unit.json (only when ADR 0002's data model changes)
  check          Write checks/expected/PROFILE/ answers (or EXPECTED=dir) with DuckDB over pyiceberg
  check-tpch     Write the 22 TPC-H queries and answers for SF=0.01 or SF=1 from DuckDB
  verify         Recompute PROFILE's and TPC-H answers and fail on any difference
  check-engine   Run PROFILE's queries through Iceblink (ICEBLINK_DSN) and report each result
  export         Copy TPC-H and orders answers into ENGINE=../iceblink tests/expected/ only
  engine-config  Write iceblink.lab.toml from contract.json; config check it with ENGINE's iceblink
  engine-env     Print export lines of the fake lab credentials, for eval in your shell
  ci-lab         up, data and check for PROFILE=ci, engine-config, then print the ready line
```
