# The lab contract

`contract.json` is iceblink-lab's promise to Iceblink: where the lab's services are, how its
storage is laid out, which tables and files exist, which `make` targets Iceblink may call and
which fake user Iceblink signs in as. Iceblink's lab tests and its `make e2e` read it instead of
hard-coding any of these. `contract.schema.json` (JSON Schema 2020-12) checks its shape, and
`tests/test_contract.py` fails if the contract, the schema and this page disagree, or if the
contract disagrees with the code (`datagen/src/datagen/settings.py`, the Makefile and
`.env.example`).

## Versioning

`version` changes only on a breaking change: a field removed, renamed or given a new meaning,
a path moved, a table or make target removed. Adding a field, a profile or a target is not
breaking. A breaking change bumps `version` and lands together with an iceblink pull request
that reads the new version (docs/adr/0008-lab-contract-v1.md). Iceblink refuses any version
it does not know.

## Paths and names

Every path is relative to the repository root and uses forward slashes. Paths under `data/`
are written by `make` and are not in git: a profile's manifest exists only after the target in
`tables.<profile>.written_by` has run. Everything else is committed.

Credentials appear only as the names of environment variables. Their lab values are in
`.env.example`, are obviously fake and must never be reused anywhere else.

## Fields

| Field | What it means |
| ----- | ------------- |
| `version` | The contract's version. A breaking change bumps it. This is version 1. |
| `endpoints` | Where the lab's services, and the engine the lab expects, listen. All on loopback. |
| `endpoints.s3_url` | The S3 API of the object store (RustFS), as clients on this host reach it. Lakekeeper hands the same URL to every client (ADR 0005). |
| `endpoints.catalog_url` | The Iceberg REST catalog (Lakekeeper) base URI, the value Iceblink's `[catalog] uri` takes. |
| `endpoints.warehouse` | The warehouse name to open in the catalog. |
| `endpoints.postgres` | Where Iceblink serves Postgres when it runs against the lab. Iceblink listens here, not the lab; `make check-engine` connects here. |
| `endpoints.postgres.address` | Host and port, always on 127.0.0.1. |
| `endpoints.postgres.database` | The database name clients connect to. |
| `storage` | How the warehouse's objects are laid out in the object store. |
| `storage.bucket` | The bucket that holds the warehouse. |
| `storage.key_prefix` | The key prefix of the warehouse inside the bucket, ending in a slash. Every table lives under `s3://<bucket>/<key_prefix>`. |
| `storage.path_style` | True when clients address buckets as `endpoint/bucket` rather than `bucket.endpoint`. |
| `storage.credential_env` | The names of the environment variables that hold the store's keys. |
| `storage.credential_env.access_key_id` | The variable holding the access key ID. |
| `storage.credential_env.secret_access_key` | The variable holding the secret access key. |
| `tables` | Every namespace and table the lab writes, grouped by the profile (or TPC-H scale) that writes them. |
| `tables.<profile>` | One data profile, such as `ci`, or a TPC-H scale, such as `tpch-sf0.01`. All `sales.orders` profiles write the same table, so it holds one profile at a time. |
| `tables.<profile>.written_by` | The make command that writes these tables. |
| `tables.<profile>.tables` | The tables it writes. |
| `tables.<profile>.tables[]` | One table. |
| `tables.<profile>.tables[].namespace` | The table's namespace. |
| `tables.<profile>.tables[].table` | The table's name inside the namespace. |
| `files` | The files the lab provides. |
| `files.engine_config` | Iceblink's config for the lab, written by `make engine-config`. Committed, holds no secrets. |
| `files.queries` | The folder of the orders queries (`<name>.sql`); each profile's expected answers are `<name>.csv`. |
| `files.profiles` | Files for each profile that has expected answers. |
| `files.profiles.<profile>` | One profile. |
| `files.profiles.<profile>.manifest` | The manifest `make data` and `make append` write: seed, anchor date, catalog, table, and per day the snapshot IDs, data files, rows and bytes, then the totals and tool versions. |
| `files.profiles.<profile>.expected` | The folder of expected answers, one CSV per query. |
| `files.profiles.<profile>.files_json` | How many data files partition pruning leaves for each pruned query. |
| `files.profiles.<profile>.provenance` | How the expected answers were made: command, tool versions, data profile and snapshot. |
| `files.tpch` | TPC-H expected answers, one entry per scale factor. |
| `files.tpch.<sf>` | One scale factor, such as `sf0.01`. |
| `files.tpch.<sf>.expected` | The folder of the 22 answers (`q01.csv` to `q22.csv`) and their PROVENANCE.json. |
| `files.tpch.<sf>.queries` | The folder of the 22 queries (`q01.sql` to `q22.sql`). |
| `make_targets` | The make targets Iceblink may call. Every one exists and appears in `make help`. |
| `make_targets[]` | One target name. |
| `test_user` | The fake lab user Iceblink and Studio sign in as once password sign-in exists (Iceblink v0.1). |
| `test_user.name` | The user name. |
| `test_user.password_env` | The name of the environment variable holding its password. `make engine-env` prints it. |
