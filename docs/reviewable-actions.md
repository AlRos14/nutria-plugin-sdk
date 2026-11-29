# Reviewable actions and external writes

SDK 0.11.0 keeps the schema 6.0 reviewable-action architecture and adds file attachments:

```text
ChatBotNutralia -> task context, encrypted draft, revision, approval, idempotency, receipts
Plugin           -> provider reads, preparation capability, exact approved delivery
SDK              -> strict capability/provider/reviewable-action contracts
```

Plugins do not save drafts and do not expose native saved-draft operations.

## Delivery capability

A reviewable delivery capability uses `effect: "external_write"`,
`exposure: "host"`, a `non_callable_reason`, explicit authority/audience/task
requirements, input bindings, and `reviewable_action_id`:

```json
{
  "id": "whatsapp.send.text",
  "title": "Send WhatsApp text",
  "description": "Deliver the exact approved message.",
  "effect": "external_write",
  "tool": "send_whatsapp_text",
  "connection_id": "whatsapp",
  "requirements": {
    "authority": "write_external",
    "audience": ["team_internal", "private_internal"],
    "task_context": "required"
  },
  "exposure": "host",
  "non_callable_reason": {
    "code": "host_approval_boundary",
    "safe_summary": "Executed only by the host after exact-snapshot approval."
  },
  "reviewable_action_id": "whatsapp-text",
  "inputs": [
    {"kind": "value", "semantic_field": "recipient", "argument_name": "recipient", "data_class": "personal_identifier", "accepted_origins": ["current_user", "world_resource"]},
    {"kind": "value", "semantic_field": "body", "argument_name": "body", "data_class": "personal_content", "accepted_origins": ["current_user"]},
    {"kind": "value", "semantic_field": "idempotency_key", "argument_name": "idempotency_key", "data_class": "non_personal", "accepted_origins": ["current_user"]}
  ]
}
```

The matching top-level action maps stable semantic fields to those exact tool
arguments:

```json
{
  "id": "whatsapp-text",
  "kind": "customer_message",
  "channel": "whatsapp",
  "modes": ["new", "reply"],
  "connection_id": "whatsapp",
  "execute_capability": "whatsapp.send.text",
  "argument_map": {
    "recipient": "recipient",
    "body": "body",
    "idempotency_key": "idempotency_key"
  },
  "required_fields": ["recipient", "body"],
  "editable_fields": ["body"]
}
```

Every delivery maps `idempotency_key`. Required execution inputs must appear in
the action map. Recipient, source/thread/order identities, channel, and mode are
immutable; only explicitly editable fields can change.

## Attachments

`ReviewableActionField.ATTACHMENTS` (`"attachments"`) maps the Host's draft
attachments into the delivery tool. The mapped argument must be an artifact-spec
input with `many: true` in the execution capability; the manifest rejects any
other mapping, including the same argument name on a single-file input.

The Host owns the files:

- the draft stores World artifact references, never bytes in the draft body;
- approval shows each file's name, size and a short SHA-256;
- delivery freezes the list of descriptors and resolves each file inside the
  authorized action.

The plugin must verify the resolved list with
`read_artifact_arguments(values, spec)` before any effect, including the
`max_items` and `max_total_bytes` limits. A reordered or longer list is a
different effect and must not be delivered.

## Preparation capability

An optional reply-envelope preparation capability is identified structurally by
producing `prepared_action`. It uses `read` when it only resolves authoritative
recipient/thread/source fingerprints, or `write` when it mutates local durable
state. The action's `prepare_capability` and `execute_capability` must be
distinct and use the same connection.

## Preview receipts and host-control bindings

A preparation tool whose input schema marks an argument with `x-nutria-host-control` must return
the matching fingerprint in the preview's **top-level `receipt` object**:

| Schema marker | Receipt field |
|---|---|
| `prepared_action.state_fingerprint` | `state_fingerprint` |
| `prepared_action.normalized_effect_fingerprint` | `normalized_effect_fingerprint` |

The Host projects the same markers into `metadata.host_control_bindings` and refuses a preview
that omits or blanks a bound field. `nutria_plugin.PluginReceipt` models the object; the Host may
add its own fields (`policy_set_fingerprint`, `review_state`), so unknown keys are preserved.

`nutria_plugin.assert_receipt_bindings(input_schema, preview_result)` raises
`ReceiptBindingError` naming every missing or empty field. `check_receipt_bindings` returns the
same findings as stable `missing_receipt_field:<field>` / `empty_receipt_field:<field>` codes.
`RECEIPT_CONFORMANCE_VECTORS` are shared positive and negative cases for plugin tests and hosts.

A plugin test can check every tool of its MCP server without importing the SDK's MCP stack:

```python
from nutria_plugin import assert_server_receipt_bindings

tools = mcp._tool_manager.list_tools()  # or any objects with name + parameters/inputSchema
previews = {"create_shipment": await create_shipment(..., preview_only=True)}
checked = assert_server_receipt_bindings(tools, previews)
```

Only tools whose schema declares a host-control marker are checked; a host-controlled tool with
no supplied preview is an error. A Host test can prove its adapter still carries the receipt:

```python
from nutria_plugin import assert_host_preserves_receipt

assert_host_preserves_receipt(host_tool_result, provider_preview, input_schema=tool_schema)
```

The helper is dependency-free: it accepts the Host's `ToolResult` shape (a `receipt` attribute or
a `data` mapping) and fails when a bound field was dropped, blanked, or changed.

## Host lifecycle

The host exposes generic prepare, inspect, revise, and send operations. A
revision creates a new action identity and approval. Delivery executes the
approved body and immutable envelope exactly once. Success requires the
declared authoritative completion receipt; unavailable providers keep the local
draft but cannot produce a successful effect.

Validate the whole cross-reference graph with:

```bash
uv run nutria-plugin validate .
```
