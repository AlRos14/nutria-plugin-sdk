"""Stable capability-domain vocabulary shared by plugin manifests and hosts.

Domains form a tree. The closed business roots live in this SDK; a provider plugin declares one
subdomain of a known root, ``<root>.<slug>``. The SDK validates the shape and the root, never the
provider slug, so no provider name enters the SDK.

The 0.9 provider ids (``mrw``, ``whatsapp``, ``email``, ``trello``) remain valid **as declared** as
deprecated aliases until 1.0. ``canonical_domain`` maps them to the tree; ``normalize_domains``
keeps the value the manifest declares and only emits a :class:`DeprecationWarning`.
"""

from __future__ import annotations

import re
import warnings
from enum import Enum

_SUBDOMAIN_SLUG = re.compile(r"^[a-z][a-z0-9_]{1,40}$")


class CapabilityDomain(str, Enum):
    """Business context domains used for progressive context disclosure."""

    PRODUCTS = "products"
    ORDERS = "orders"
    SHIPPING = "shipping"
    MESSAGING = "messaging"
    TASKS = "tasks"
    CONTENT = "content"
    ERP = "erp"
    EXTERNAL = "external"

    # Deprecated 0.9 provider ids. They are accepted exactly as declared until 1.0 and map to a
    # provider subdomain through ``canonical_domain``; new manifests must use the tree.
    WHATSAPP = "whatsapp"
    EMAIL = "email"
    MRW = "mrw"
    TRELLO = "trello"


#: Closed business roots. A provider subdomain is ``<root>.<slug>`` for one of these roots.
BUSINESS_DOMAIN_ROOTS = frozenset(
    {
        CapabilityDomain.PRODUCTS.value,
        CapabilityDomain.ORDERS.value,
        CapabilityDomain.SHIPPING.value,
        CapabilityDomain.MESSAGING.value,
        CapabilityDomain.TASKS.value,
        CapabilityDomain.CONTENT.value,
        CapabilityDomain.ERP.value,
        CapabilityDomain.EXTERNAL.value,
    }
)

#: 0.9 provider ids and the tree id they mean. The Host may read the declared alias; it is never
#: rewritten in a manifest. Removed in 1.0.
DEPRECATED_DOMAIN_ALIASES: dict[str, str] = {
    "mrw": "shipping.mrw",
    "whatsapp": "messaging.whatsapp",
    "email": "messaging.email",
    "trello": "tasks.trello",
}


DOMAIN_LABELS: dict[CapabilityDomain, str] = {
    CapabilityDomain.PRODUCTS: "Productos",
    CapabilityDomain.ORDERS: "Pedidos",
    CapabilityDomain.SHIPPING: "Envíos",
    CapabilityDomain.MESSAGING: "Mensajería",
    CapabilityDomain.TASKS: "Tareas",
    CapabilityDomain.CONTENT: "Contenidos",
    CapabilityDomain.ERP: "ERP",
    CapabilityDomain.EXTERNAL: "Servicios externos",
    CapabilityDomain.WHATSAPP: "WhatsApp",
    CapabilityDomain.EMAIL: "Email",
    CapabilityDomain.MRW: "MRW",
    CapabilityDomain.TRELLO: "Trello",
}

CAPABILITY_DOMAIN_IDS = frozenset(domain.value for domain in CapabilityDomain)


def _domain_id(value: str | CapabilityDomain) -> str:
    return value.value if isinstance(value, CapabilityDomain) else str(value).strip()


def _subdomain_parts(value: str) -> tuple[str, str] | None:
    root, separator, slug = value.partition(".")
    if not separator or root not in BUSINESS_DOMAIN_ROOTS:
        return None
    if not _SUBDOMAIN_SLUG.fullmatch(slug):
        return None
    return root, slug


def is_valid_domain(domain_id: str | CapabilityDomain) -> bool:
    """Whether ``domain_id`` is a business root, a provider subdomain, or a valid 0.9 alias."""

    value = _domain_id(domain_id)
    if value in CAPABILITY_DOMAIN_IDS:
        return True
    return _subdomain_parts(value) is not None


def canonical_domain(domain_id: str | CapabilityDomain) -> str:
    """Return the tree id of one domain: an alias maps to its subdomain, a tree id is unchanged."""

    value = _domain_id(domain_id)
    if value in DEPRECATED_DOMAIN_ALIASES:
        return DEPRECATED_DOMAIN_ALIASES[value]
    if value in BUSINESS_DOMAIN_ROOTS or _subdomain_parts(value) is not None:
        return value
    raise ValueError(f"unknown capability domain: {value!r}")


def domain_root(domain_id: str | CapabilityDomain) -> str:
    """Return the business root of one domain, resolving a 0.9 alias first.

    ``domain_root("shipping.mrw") == "shipping"`` and ``domain_root("mrw") == "shipping"``.
    """

    value = canonical_domain(domain_id)
    if value in BUSINESS_DOMAIN_ROOTS:
        return value
    parts = _subdomain_parts(value)
    if parts is None:  # pragma: no cover - canonical_domain already checked the shape
        raise ValueError(f"unknown capability domain: {value!r}")
    return parts[0]


def _warn_deprecated(value: str) -> None:
    warnings.warn(
        f"capability domain {value!r} is deprecated since SDK 0.10; "
        f"declare {DEPRECATED_DOMAIN_ALIASES[value]!r} instead. "
        "The manifest keeps the alias as declared until 1.0.",
        DeprecationWarning,
        stacklevel=3,
    )


def normalize_domains(values: list[str | CapabilityDomain]) -> tuple[str, ...]:
    """Return a stable, duplicate-free tuple of valid domain IDs.

    Aliases stay exactly as declared; a :class:`DeprecationWarning` reports each one.
    """

    normalized = tuple(
        dict.fromkeys(
            value.value if isinstance(value, CapabilityDomain) else str(value).strip()
            for value in values
        )
    )
    if not normalized or any(not is_valid_domain(value) for value in normalized):
        raise ValueError("capabilities must declare one or more known domains")
    for value in normalized:
        if value in DEPRECATED_DOMAIN_ALIASES:
            _warn_deprecated(value)
    return normalized
