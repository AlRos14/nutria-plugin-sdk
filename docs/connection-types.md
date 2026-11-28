# Connection Types

The SDK validates plugin manifests; it does not validate connection JSON files. The Host loads connection files as
`SkillConnection` objects and rejects unknown keys (`Host:src/personas/skills/connections.py`). In a plugin,
`plugin.json` declares `runtime_types`; each connection JSON uses the Host's separate `type` field.

## Tool names

The Host prefixes a connection tool as:

```text
conn_<connection-id>__<tool-name>
```

The plugin ID is not part of this name. The parser is `Host:src/personas/skills/connections.py::parse_connection_tool_name`.
Capabilities in `plugin.json` refer to the connection's `id` and the MCP tool's exact name.

## MCP connection

Use `type: "mcp"` for an MCP server. The Host discovers MCP tools from `tools/list`; for packaged plugin servers the
endpoint is `stdio://<file in mcp_server/>`:

```json
{
  "id": "acme",
  "type": "mcp",
  "name": "Acme",
  "description": "Acme tools through the packaged server.",
  "endpoint": "stdio://server.py",
  "auth": {"type": "none"},
  "tools": []
}
```

The Host can also connect an MCP connection to an HTTP(S) endpoint. For a packaged server, the plugin manifest must
declare `remote_mcp`; runtime parity checks the packaged endpoint and its tools
(`Host:src/personas/plugins/runtime_parity.py`).

## API connection

Use `type: "api"` for explicitly declared HTTP tools. The connection uses `endpoint` as its base URL. Tool parameters
are a list; each parameter can specify `location` as `auto`, `body`, `query`, `path` or `header`
(`Host:src/personas/skills/connections.py`).

```json
{
  "id": "acme-api",
  "type": "api",
  "name": "Acme API",
  "description": "Acme user API.",
  "endpoint": "https://api.example.com",
  "auth": {"type": "api_key", "env_var": "ACME_API_KEY", "header": "X-API-Key"},
  "tools": [
    {
      "name": "get_user",
      "description": "Read one user by ID.",
      "method": "GET",
      "path": "/v1/users/{user_id}",
      "authority_level": "read",
      "parameters": [
        {"name": "user_id", "type": "string", "description": "User ID.",
         "required": true, "location": "path"}
      ]
    }
  ]
}
```

The Host's `AuthConfig` uses environment-variable names such as `env_var` and `username_env_var`; it does not use a
`secret` field. Authentication options and supported fields depend on the selected Host transport
(`Host:src/personas/skills/connections.py`, `Host:src/ai/tools/mcp/generic_api_client.py`).

## SOAP connection

Use `type: "soap"` for a SOAP connection. Its `soap` object requires `target_namespace` and version `"1.1"` or
`"1.2"` (`Host:src/personas/skills/connections.py`). The Host can generate SOAP connections from plugin WSDL files
when `plugin.json` declares `soap_bridge` in `runtime_types` (`Host:src/personas/plugins/soap_bridge.py`).

## Generated bridge connections

`openapi_bridge` and `soap_bridge` are values of the plugin manifest's `runtime_types`, not connection `type` values.
The Host generates `api` or `soap` connections from files under `specs/`; the generated ID is
`<plugin-directory>--<spec-stem>` (`Host:src/personas/plugins/openapi_bridge.py`,
`Host:src/personas/plugins/soap_bridge.py`).

## Capability effects

Every capability declares its effect and requirements in `plugin.json`. A connection file does not grant authority or
control approval.

| Effect | Description |
|---|---|
| `read` | Read-only query with no external business mutation. |
| `write` | Local or internal mutation under Host authority. |
| `external_write` | External business effect governed by the capability contract. |
