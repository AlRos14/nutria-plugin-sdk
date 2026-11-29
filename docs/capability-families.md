# Capability families

**Status: mechanism implemented in 0.10; `shipping@1` is the first family.** The rule book is
unchanged; this document now also describes the data format, the validator and the first family.
Decision record: `Host:docs/plans/PLUGINS_DESIGN_REVIEW_2026-11.md` section 3.

## What a family is

A family is a shared contract that several provider plugins implement so that a **fixed consumer** can use any of them
without knowing which provider it is talking to. It fixes:

- the verbs (`shipping.shipment.create`, `catalog.product.read`, ...);
- for each verb, the fields with a fixed meaning and unit (input semantic fields and produced outputs);
- the effect class, completion basis and the facts a successful execution must report;
- conformance vectors that every implementer runs.

A capability states that it implements a family verb at a major version (`<verb id>@<major>`, for
example `shipping.shipment.create@1`). The SDK checks that its declared inputs and outputs cover the
family's required fields with compatible data classes, and that its domain tree contains the family
root. Family data is declarative JSON packaged with the SDK; the validator is generic and knows no
business domain.

## Families and domains

A family is the contract of a capability domain, not a second vocabulary. Domains form a tree:
closed business roots in this SDK (`products`, `orders`, `shipping`, `messaging`, `tasks`, `content`,
`erp`, `external`) and one provider subdomain declared by each plugin (`shipping.mrw`,
`shipping.correos`), so the SDK never lists provider names. The 0.9 provider ids (`mrw`, `whatsapp`,
`email`, `trello`) remain valid **as declared** as deprecated aliases until 1.0; the SDK emits a
`DeprecationWarning` and `canonical_domain` returns the tree id (`mrw` -> `shipping.mrw`) without
rewriting the manifest. Domains orient the agent and select context documents; a root may additionally
carry a family contract. Neither grants authority.

A capability whose domain is a bare root that carries a family (`shipping`) must implement one of that
family's verbs. A capability outside the family declares a provider subdomain such as `shipping.acme`,
so the root remains unambiguous.

There is no provider selector in the Host. A fixed consumer always reaches the provider that owns the resource
(tracking comes from the carrier that created the shipment). Which provider to use for a new effect is the agent's
choice, guided by the company's context documents; when they state no preference and the request does not say, the
agent asks.

## When to create one

Only when a **fixed consumer** must read or request something without knowing the provider:

| Fixed consumer | Example |
|---|---|
| Host code | the widget product card shows price and stock from a deterministic source, never from the model |
| Host verification | a customer's order lookup compares the billing email and phone of the order |
| Automation or store rule | "when the shipment is delivered, complete the order", for any carrier |

Not reasons on their own:

- two providers look alike;
- "the agent would learn one verb": the agent reads capability descriptions and copes with provider vocabulary;
- receipt classification: it is already provider-neutral (operation facts and completion basis).

If only the agent uses the data, keep provider-specific capabilities.

## Design rules

1. **Narrow.** The family fixes only the fields its consumer needs. Everything else is a provider extension field with
   the provider's own name. No lowest common denominator, no speculative verbs.
2. **Taken from reality.** Fields come from at least one real provider response and from existing shared contracts
   (for shipping: the `nutralia-shipping` contracts used by the WooCommerce and Odoo integrations). Never invent them.
3. **Contract here, logic elsewhere.** A family is declarative data in this SDK, checked by one generic mechanism that
   knows nothing about shipping, catalogues or orders. Domain logic shared by several plugins (address or package
   normalisation, tracking snapshots) belongs to a domain kit outside the SDK and outside the Host.
4. **The Host never names a provider.** A Host consumer asks for "the authorized capability implementing this family
   verb", never for a tool or connection name.
5. **Approvals, idempotency and receipts do not change.** A family verb that is an effect follows the normal
   prepared-action path and operation facts.

A family may mark a verb `optional`: it is implemented only by providers that really have it (for
shipping, the portal confirmation step). The remaining verbs define the family.

## Data format

Family data lives in `src/nutria_plugin/families/<root>.json`, one file per family root, and is packaged
in the wheel. The file is a `FamilyDefinition`:

| Field | Meaning |
|---|---|
| `family` | The capability-domain root, equal to the file name. |
| `major` | The family major. A change to a required field, a meaning, a unit or a removal is a new major (`@2`). |
| `description` | What fixed consumer the family serves and what it covers. |
| `verbs` | One or more `FamilyVerb`. |

Each verb (`FamilyVerb`) declares:

| Field | Meaning |
|---|---|
| `id` | `<root>.<object>.<verb>`, for example `shipping.shipment.tracking`. |
| `description` | What the verb does in business terms. |
| `effect` | `read`, `write` or `external_write`, the same vocabulary as a capability. |
| `optional` | `true` when the family does not require every implementer to offer it. |
| `completion_basis` | For effects, the same basis vocabulary as `capability.completion.basis`; `null` for reads. |
| `required_facts` | `facts` (names from `OperationFacts`) and `receipt_kinds` (family-level receipt vocabulary) a successful execution reports. Empty for reads. |
| `inputs` | Required input fields: `name`, `data_class`, `unit`, `meaning`, optional `values`, optional `artifact_media_types`. |
| `outputs` | Required output fields with the same shape. |
| `sources` | Comment-free provenance: one `{field, file}` entry per field, naming the real contract or provider file the field came from. Sources are documentation, never copied into a manifest, and the validator does not read them. |
| `conformance_vectors` | Shared cases: `id`, `description`, free-form `given`, and `expected` keyed by output field. Every implementer runs them with its own provider fixtures. |

The shipped JSON is validated by the SDK's Pydantic models (`extra: forbid`) when it is loaded, so a
malformed family file fails the SDK's own tests instead of a plugin.

## `implements` and validation

A capability declares the family verbs it implements:

```json
"domains": ["shipping.acme"],
"implements": ["shipping.shipment.create@1"]
```

`implements` is optional (default empty), so every 0.9 manifest is unchanged. Each entry must match
`<root>.<object>.<verb>@<major>`; duplicates are rejected. The SDK validates the complete set when the
manifest is loaded and also exposes the same check as `check_family_conformance(capability)`, which
returns a list of stable violation codes instead of raising.

The rules are generic:

1. The verb exists in the packaged family data at that major.
2. The capability domains include the family root or a subdomain of it.
3. Every required input field matches an input binding by `semantic_field`; every required output
   field matches an output binding by `output_name`. The `data_class` must be identical in 0.10
   ("compatible" means the same class). The SDK cannot inspect a provider's object shape, so output
   coverage is declared explicitly: a family implementer declares one output binding per required
   output field, with `result_path` pointing at that value in the provider result.
4. The effect matches. For an effect verb the declared `completion.basis` must match the family's
   `completion_basis`.
5. An artifact output field must be `resource_type: artifact`, declare an `artifact` spec, and accept
   every family media type (an exact type or a major wildcard such as `application/*`).

The validator checks this static manifest contract. `required_facts` and `conformance_vectors` are
runtime and CI obligations: a successful execution reports the facts, and the plugin runs the vectors
against its own fake provider.

Violation codes (each followed by `:<detail>` naming the verb, field or media type):

| Code | Meaning |
|---|---|
| `invalid_family_reference` | The `implements` entry is malformed. |
| `unknown_family_root` | No packaged family data for the root. |
| `family_data_invalid` | The packaged family JSON does not validate. |
| `unknown_family_major` | The family is not published at that major. |
| `unknown_family_verb` | The family at that major has no such verb. |
| `family_domain_outside_root` | The capability domains do not include the family root or a subdomain. |
| `family_effect_mismatch` | `capability.effect` differs from the verb effect. |
| `missing_family_input` | A required family input field is not declared. |
| `missing_family_output` | A required family output field is not declared. |
| `incompatible_family_input_data_class` | The input exists with another `data_class`. |
| `incompatible_family_output_data_class` | The output exists with another `data_class`. |
| `family_output_not_artifact` | A file field is not `resource_type: artifact`. |
| `family_output_artifact_spec_missing` | The artifact output has no `artifact` spec. |
| `family_output_media_type_not_accepted` | The artifact spec does not accept the family media type. |
| `family_completion_basis_mismatch` | The capability completion basis differs from the family. |

A capability that declares no `implements` returns `[]`.

## The `shipping@1` family

Fixed consumer: shipping automations and store rules (the central one is "when the shipment is
delivered, complete the order"; incidents are the other state that changes a decision). The family is
narrow: provider vocabulary, service selection, addresses split per carrier, dimensions and delivery
points stay provider extensions.

| Verb | Effect | Required inputs | Required outputs | Completion basis |
|---|---|---|---|---|
| `shipping.shipment.tracking` | `read` | `shipment_id` | `shipment_id`, `status`, `status_time`, `tracking_reference` | - |
| `shipping.shipment.create` | `external_write` | `recipient_name`, `recipient_phone`, `recipient_address_line`, `recipient_postcode`, `recipient_city`, `package_count`, `weight_kg` | `shipment_id`, `status` | `confirmed_mutation` |
| `shipping.shipment.cancel` | `external_write` | `shipment_id` | `shipment_id`, `status` | `confirmed_mutation` |
| `shipping.shipment.label` | `read` | `shipment_id` | `label` (`application/pdf` artifact) | - |
| `shipping.shipment.confirm` (optional) | `external_write` | `shipment_id` | `shipment_id`, `status` | `verified_readback` |

`status` on tracking is a closed token set: `delivered`, `incident`, `in_transit`, `out_for_delivery`,
`pending`, `returned`, `unknown`. `delivered` and `incident` are the states the fixed consumer acts on;
`pending` covers a carrier waiting state (including a pending pickup or a pending delivery), and must
never be reported as delivered. On the effect verbs, `status` is `created`, `cancelled` or `confirmed`
respectively. `status_time` is when the latest carrier event happened. The `shipment_id` and
`tracking_reference` fields coincide when the carrier tracks by waybill, as the first implementer does;
the separate field lets a carrier whose internal id differs expose the tracking number a customer page
accepts.

Each field's source file is in the family JSON. The sources are:

| Field | Source |
|---|---|
| tracking `shipment_id`, `status_time`, `tracking_reference`; create `shipment_id`/`status`; cancel/confirm `status` | `mrw-shipping-plugin/mcp_server/server.py` (returned shipment and tracking objects) |
| tracking `status` | `mrw-shipping-plugin/mcp_server/server.py` (returned status); `mrw-shipping-plugin/docs/api-reference.md` (status descriptions including `Incidencia`) and `nutralia-shipping/fixtures/mrw-latest-status.json` (delivered and "latest event wins") |
| cancel/confirm/label `shipment_id` | `mrw-shipping-plugin/plugin.json` plus the operation contract below |
| create recipient fields | `mrw-shipping-plugin/plugin.json` (the real create inputs); the address line also follows `nutralia-shipping/docs/operations.md` (keep the canonical order address) |
| create `package_count`, `weight_kg` | `nutralia-shipping/contracts/woo-odoo/packages.json` (limits and minimum weight) and `mrw-shipping-plugin/plugin.json` |
| tracking/create/cancel/label operation | `nutralia-shipping/contracts/woo-odoo/mrw.json` (tracking, SAGEC create, cancel and label operations) |
| confirm operation | `nutralia-shipping/contracts/woo-odoo/gateway.json` (confirm is a gateway write) |
| label `label` | `nutralia-shipping/contracts/woo-odoo/labels.json` (`pdf_magic`, layouts) and `nutralia-shipping/contracts/woo-odoo/mrw.json` (`EtiquetaFile`, A4) |

Conformance vectors are shipped per verb. For tracking they cover `delivered`, `incident`,
"pending delivery is not delivered" and "the latest event wins"; a plugin maps its own provider
fixtures to those cases. The current MRW label tool still reports availability and size rather than
bytes; the family declares the PDF artifact from the shared label contract, so an MRW migration must
return the file content to conform.

The shipping effect verbs require operation-fact names (`provider_outcome`, `mutation`, `targets`,
`provider_receipt`, plus `verification` for confirmation), not family receipt kinds: the implementing
capability declares its `completion.receipts` and the Host classifies them. The tracking and label
reads report neither receipts nor mutations.

## Adding a family

1. Write down the fixed consumer and exactly which fields it reads or sends.
2. Collect at least one production-shaped provider payload (anonymised) and the existing shared contracts.
3. Add `src/nutria_plugin/families/<root>.json`, its conformance vectors and an oracle test to this SDK; update the
   plugin authoring guide.
4. Release the SDK.
5. Migrate the Host consumer to the family, with a test through the real family dispatch.
6. Release the plugins that implement it; each runs the conformance vectors in its own CI.

## Editing a family

| Change | Version |
|---|---|
| Add an optional field, clarify a description without changing meaning | minor |
| Add a required field, remove or rename a field, change a meaning or unit | new major (`@2`), coexisting with the old one until every implementer and consumer has moved |

A change to a plugin's tool arguments invalidates pending previews: announce it in that plugin's changelog.

## Planned families

| Family | Fixed consumer | When |
|---|---|---|
| `shipping` (**implemented in 0.10**, verbs above) | shipping automations and store rules | with the Correos plugin; MRW migrates in an announced release |
| `catalog.product.read` | widget product card | when WooCommerce leaves the Host |
| `orders.order.read` | customer order verification and status | when WooCommerce leaves the Host |

`content`, `reviews`, `search_presence` and `erp` have no family until a fixed consumer appears.
