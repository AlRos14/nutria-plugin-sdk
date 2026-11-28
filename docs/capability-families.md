# Capability families

**Status: design approved by the owner on 2026-11-28; the validation mechanism is not implemented yet.** Until it
ships, no manifest can declare a family. This document is the rule book for adding or editing one. Decision record:
`Host:docs/plans/PLUGINS_DESIGN_REVIEW_2026-11.md` section 3.

## What a family is

A family is a shared contract that several provider plugins implement so that a **fixed consumer** can use any of them
without knowing which provider it is talking to. It fixes:

- the verbs (`shipping.shipment.create`, `catalog.product.read`, ...);
- for each verb, the fields with a fixed meaning and unit (input semantic fields and produced outputs);
- the effect class, completion basis and the facts a successful execution must report;
- conformance vectors that every implementer runs.

A capability states that it implements a family verb at a major version (`<family>.<verb>@<major>`). The SDK checks
that its declared inputs and outputs cover the family's required fields with compatible data classes.

## Families and domains

A family is the contract of a capability domain, not a second vocabulary. Domains form a tree: closed business roots
in this SDK (`shipping`, ...) and one provider subdomain declared by each plugin (`shipping.mrw`,
`shipping.correos`), so the SDK never lists provider names. Domains orient the agent and select context documents; a
root may additionally carry a family contract. Neither grants authority.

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

## Adding a family

1. Write down the fixed consumer and exactly which fields it reads or sends.
2. Collect at least one production-shaped provider payload (anonymised) and the existing shared contracts.
3. Add the family data, its conformance vectors and an oracle test to this SDK; update the plugin authoring guide.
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
| `shipping` (create, cancel, tracking with a "delivered" fact, label, confirm where the carrier has it) | shipping automations and store rules | with the Correos plugin; MRW migrates in an announced release |
| `catalog.product.read` | widget product card | when WooCommerce leaves the Host |
| `orders.order.read` | customer order verification and status | when WooCommerce leaves the Host |

`content`, `reviews`, `search_presence` and `erp` have no family until a fixed consumer appears.
