# Baseline N drift register

| ID | Finding | Class | Notes |
|----|---------|-------|-------|
| D1 | `workspace_members` missing on old staging | **ADD** — done on Baseline N | UUID FKs |
| D2 | WUR missing FKs | **ADD** — done | |
| D3 | UUID vs String(36) membership | **ADD** — ORM aligned | `_uuid_col` |
| D4 | create_all / stamp-as-fix | **ACCEPT** policy | Verify path is dump-only |
| D5 | 001–027 stamped historically | **ACCEPT** under Option B | Not greenfield source |
| D6 | Alembic missing creates | **DEFER** Option A | |
| D7 | `bank_reconciliations` naming | **DEFER** | Not AP settle path |
| D8 | Payment-run invoice/JE logical links | **ACCEPT** | 029/030 design |
| D9 | JE reference uniqueness | **DEFER** | H2 |
| D10 | CoA 1001–1004 | **DEFER** | separate seed auth |
| D11 | `_rds_patch_schema.py` varchar FK | **DEFER** | do not use for Baseline N |
| D12 | `auth.py` swallowed membership errors | **ADD** — done | fail-visible 503 |
| D13 | Mixed legacy `user_id` types | **DEFER** | non-membership |
| D14 | `workspaces.id` varchar holding company uuid text | **ACCEPT** | |
| D15 | Snapshot origin is prior ORM staging schema | **ACCEPT** with provenance | Rebuild uses dump, not create_all |
| D16 | Marker 030 vs objects through 035 | **ADD** policy P2 / `036_baseline_n` | Do not upgrade 030→head on Baseline N |

No unexplained critical AP-path gaps remain for Baseline N membership/identity.
