# ORTHRUS inventory diff

Old: as of 2026-12-06, ORTHRUS 0.1.0.dev0. New: as of 2026-12-13, ORTHRUS 0.1.0.dev0.

Added: 1. Removed: 1. Changed: 2. Permission changes: 2.

## Added agents

| Name | Kind | ID |
| --- | --- | --- |
| nightly | ci\_agent | urn:orthrus:agent:acme:cf13db4354526dbd |

## Removed agents

| Name | Kind | ID |
| --- | --- | --- |
| worker | k8s\_workload | urn:orthrus:agent:acme:d753e9ad373dbc84 |

## Changed agents

### filesystem (mcp\_server\_config)

ID urn:orthrus:agent:acme:19f00b4ada921338. Fields changed: tools.

- Permission added: fs\_write (possible) on tool delete\_file \[mcp\_server\]
- Permission removed: exec (possible) on tool write\_file \[mcp\_server\]

### triage (framework\_agent)

ID urn:orthrus:agent:acme:b4487912fef09c3c. Fields changed: locations.

## Policy version changes

- limits.yaml: 2026.12.06-1 to 2026.12.13-1
