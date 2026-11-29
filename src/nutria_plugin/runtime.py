"""The runtime contract the Host provides to one plugin process.

The Host starts a plugin once per account. Each process receives the account it serves and its own
state directory in the environment:

* ``NUTRIA_ACCOUNT_REF``: the Host account reference, absent for a single-account plugin that the
  Host runs outside its account table.
* ``NUTRIA_ACCOUNT_ENVIRONMENT``: ``production`` or ``sandbox``; absent means ``production``.
* ``NUTRIA_PLUGIN_STATE_DIR``: the directory this process may write local state to. One account
  never shares it with another, so caches, SQLite databases and idempotency ledgers stay separate.

Plugins read these values through :func:`account_ref`, :func:`account_environment` and
:func:`plugin_state_dir` instead of reading the environment directly.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal, cast

#: Account reference of the process, when the Host runs one process per account.
NUTRIA_ACCOUNT_REF = "NUTRIA_ACCOUNT_REF"

#: Environment of the account: ``production`` or ``sandbox``.
NUTRIA_ACCOUNT_ENVIRONMENT = "NUTRIA_ACCOUNT_ENVIRONMENT"

#: Private state directory of this plugin process, given by the Host.
NUTRIA_PLUGIN_STATE_DIR = "NUTRIA_PLUGIN_STATE_DIR"

AccountEnvironment = Literal["production", "sandbox"]

#: Environment assumed when the Host does not declare one.
DEFAULT_ACCOUNT_ENVIRONMENT: AccountEnvironment = "production"

ACCOUNT_ENVIRONMENTS: frozenset[str] = frozenset({"production", "sandbox"})


def account_ref() -> str | None:
    """Return the Host account reference, or ``None`` when the process is not account-scoped."""

    value = os.environ.get(NUTRIA_ACCOUNT_REF, "").strip()
    return value or None


def account_environment() -> AccountEnvironment:
    """Return the account environment, defaulting to ``production``.

    The value is whitespace-trimmed and case-insensitive. Any other value raises :class:`ValueError`:
    a plugin must not guess whether it is talking to a production or a sandbox account.
    """

    raw = os.environ.get(NUTRIA_ACCOUNT_ENVIRONMENT)
    if raw is None or not raw.strip():
        return DEFAULT_ACCOUNT_ENVIRONMENT
    value = raw.strip().lower()
    if value not in ACCOUNT_ENVIRONMENTS:
        raise ValueError(
            f"{NUTRIA_ACCOUNT_ENVIRONMENT} must be 'production' or 'sandbox', got {raw!r}"
        )
    return cast(AccountEnvironment, value)


def plugin_state_dir(default: Path | str | None = None) -> Path:
    """Return this process's state directory, creating it when missing.

    ``NUTRIA_PLUGIN_STATE_DIR`` always wins when it holds a non-empty value: neither ``default`` nor the
    location of the installed package can then redirect the plugin's state. ``default`` is the fallback
    for a single-account plugin run outside a multi-account Host (for example the plugin's own
    ``mcp_server/.state``). Without either source the helper raises :class:`RuntimeError` instead
    of inventing a location, which could silently put writable state inside the installed package.
    """

    configured = os.environ.get(NUTRIA_PLUGIN_STATE_DIR, "").strip()
    if configured:
        directory = Path(configured).expanduser()
    elif default is not None:
        directory = Path(default).expanduser()
    else:
        raise RuntimeError(
            f"{NUTRIA_PLUGIN_STATE_DIR} is not set and no default state directory was given"
        )
    directory.mkdir(parents=True, exist_ok=True)
    return directory
