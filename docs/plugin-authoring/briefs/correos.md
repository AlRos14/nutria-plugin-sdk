# Brief: Correos parcel-shipping plugin

Written 2026-11-28. Read the [authoring guide](../README.md), the shipping contracts and operating rules in
`/home/alejandro/Proyectos/nutralia-shipping/`, and the Correos implementation in
`/home/alejandro/Proyectos/woocommerce-mrw-integration/` before starting plugin work. Those reference repositories
are read-only for this task.

## Owner decisions

- The product is **Correos paquetería**. The owner has a Correos contract and API access.
- Build one Nutria plugin for Correos. Port the WooCommerce integration's preregister create/read/cancel, label, and
  Trackpub tracking flows. Trackpub uses its own Developer Portal application credentials, separate from the
  preregister/Labels application credentials.
- The `shipping@1` family will be implemented by this plugin. Shared shipping logic such as address and package
  normalization and tracking snapshots belongs in a shipping kit in `nutralia-shipping`; the pack step will copy the
  pinned kit into the plugin. The SDK and Host do not import the kit.
- No Host provider selector is planned. Company context documents state the carrier preference; if the request and
  context do not choose a carrier, the agent asks.

## SDK availability and domains

SDK 0.10 provides the domain tree and the `shipping@1` family. Declare `domains: ["shipping.correos"]` and implement
the family verbs the plugin really supports: `shipping.shipment.tracking@1`, `shipping.shipment.create@1`,
`shipping.shipment.cancel@1`, `shipping.shipment.label@1` and `shipping.shipment.confirm@1` only where Correos has
that step. Declare one output binding per required family output field, as described in the guide and
`docs/capability-families.md`. Do not copy the family data into the plugin: it is declarative contract data in the
SDK; provider-specific API code stays in the plugin, and shared domain code stays in the shipping kit.

## Repository

Planned repository: `/home/alejandro/Proyectos/correos-shipping-plugin`; plugin ID `correos-shipping`, connection ID
`correos`. Keep build output outside the source tree. The port should cover:

- Preregister create (`POST /delivery`), read (`POST /delivery/package`) and cancellation by package or expedition.
- Label printing through the Correos Labels API. The Woo integration implements this in
  `includes/class-ssd-labels.php`; it sends the package codes and validates the returned PDF.
- Trackpub v2 tracking through `includes/class-correos-trackpub-service.php`; retain its separate Trackpub application
  credentials and all-package delivered rule.

The preregister and Labels client uses Correos Identidad to obtain a bearer token plus Developer Portal application
credentials. Trackpub has a separate application credential pair and uses the Correos Identidad token. Keep all
credential values in per-store secrets/settings, never in the repository or ZIP.

## Planned capabilities

These are the `shipping@1` verbs plus the plugin's provider extensions:

| Operation | Intended behavior |
|---|---|
| Connection probe | Read-only check of both Identity and preregister credentials. |
| Shipment read | Read preregistration details by package code. |
| Tracking read | Read Trackpub events; expose delivered only when every package is delivered. |
| Shipment create | Prepared preregistration with exact packages, addresses, product and service. |
| Shipment cancel | Prepared cancellation with package-level verification; report partial or unknown outcomes honestly. |
| Label | Print the requested Correos PDF and return it through the SDK artifact output contract. |

The 0.10 SDK carries the artifact output contract: declare `resource_type: artifact` with an `artifact` spec
(`application/pdf`), return `{name, media_type, byte_size, sha256, content_base64}`, and let the Host store the file.
Do not put base64 PDF data in a free-form tool result. The product does not require a public download URL.

The `shipping@1` family covers create, cancel, tracking with `delivered` and `incident`, labels and the optional
confirmation step. Implement it in the manifest; do not add planned fields or a second family vocabulary.

## Porting references

- `nutralia-shipping/contracts/woo-odoo/correos.json` records preregister endpoints and country scope;
  `nutralia-shipping/contracts/woo-odoo/labels.json` records PDF layout and response checks.
- `woocommerce-mrw-integration/docs/correos/` records current endpoint and product notes.
- `includes/class-correos-api-service.php` implements preregister create/read/cancel, product limits, and ES/PT
  address handling.
- `includes/class-correos-trackpub-service.php` implements production Trackpub v2 reads and all-package delivery
  detection.
- `woocommerce-mrw-integration/includes/class-ssd-labels.php` implements the Correos Labels request and PDF
  validation. The Woo `woocommerce-mrw-integration/docs/correos/README.md` still lists Labels as out of scope; use
  the service implementation and shared label contract as the port
  reference for the approved plugin scope.

Do not copy Woo order storage, WordPress settings, or carrier selection logic into the plugin. Keep local idempotency
and reconciliation in the plugin's own state. Correos does not receive the Host idempotency key: an unknown create
outcome must be reconciled through available provider data or left uncertain for an operator; never blindly create
again.

## Provider details to preserve and verify

- Preregister bases are `https://api1.correos.es/admissions/preregister/api/v1/` in production and
  `https://api1.correospre.es/admissions/preregister/api/v1/` in preproduction.
- Identity token paths are documented in the Woo reference for both environments. Trackpub is currently documented
  only for production; keep it unavailable in preproduction until Correos confirms a preproduction endpoint.
- Preregister and cancellation HTTP success is not sufficient. Inspect provider response fields and read packages
  back to prove cancellation. An expedition cancellation without package codes cannot be verified.
- The Woo reference supports Spain and Portugal under its configured domestic product rules. Portugal's Correos
  postcode payload uses the first four digits; Spanish postcodes must match the province code.
- Supported products and delivery methods are listed in
  `woocommerce-mrw-integration/docs/correos/products.md`; validate each product's package count, weight and
  dimensions before preview and execution.
- Keep the Trackpub snapshot PII-minimal. Do not store or return raw Trackpub recipient data.

## Acceptance and live work

Offline tests use realistic preregister, Labels, and Trackpub fixtures. Cover HTTP 200 validation errors, create
without package codes, timeout after create, cancellation followed by readback, mixed package cancellation, invalid
PDF responses, all-package delivery, and secret redaction. Run the SDK conformance suite and exact-package Host
acceptance after the relevant SDK contracts are released.

Any live API call or shipment creation needs the owner's current approval. Begin in preproduction. Trackpub remains
production-only until its preproduction endpoint is confirmed. Never test with real customer details; follow guide
11.3 before any production test.
