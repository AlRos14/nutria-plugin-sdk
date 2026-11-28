# Agent instructions for nutria-plugin-sdk

This SDK is the contract between Nutria plugins and the Nutria Host. It carries contracts and their generic
validators, never domain logic or a provider name.

- Read `CONTRIBUTING.md`: every SDK change updates `docs/plugin-authoring/` in the same commit
  (`tests/test_authoring_guide_drift.py` enforces part of it).
- Capability families (shared contracts several providers implement): follow `docs/capability-families.md` to add or
  edit one. A family exists only for a fixed consumer; it is declarative data checked by a generic mechanism; shared
  domain code belongs to a domain kit outside this SDK.
- Checks: `uv run --extra dev pytest` and `uv run --extra dev ruff check src tests`.
