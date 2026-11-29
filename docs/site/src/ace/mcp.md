# MCP Servers

Shared MCP servers for Claude sessions, at `https://mcp.prestonhager.com/<name>/mcp`.
They're LAN, tailnet and WireGuard only, and every request needs that server's bearer token.
The homelab dashboard uses them too.

| Name | What it does | Notes |
|---|---|---|
| `github` | Repos, issues, PRs, notifications, Actions | Read-only. Needs `github-mcp-pat` in sops. |
| `grafana` | Prometheus, Loki, dashboards, alerts | Write tools are off, and its service account is a Viewer. Needs `grafana-mcp-token` in sops. |
| `nixos` | nixpkgs packages, NixOS and Home Manager options, docs | No credentials. |

CalDAV (iCloud) comes later, once there's an app-specific password for it.

## Using them from Claude Code

Get a server's token on ace with `sudo cat /run/secrets/mcp-token-<name>`.
Then add the servers you want to a project's `.mcp.json`, or to `~/.claude.json` for every project:

```json
{
  "mcpServers": {
    "homelab-nixos": {
      "type": "http",
      "url": "https://mcp.prestonhager.com/nixos/mcp",
      "headers": { "Authorization": "Bearer ${HOMELAB_MCP_NIXOS}" }
    },
    "homelab-grafana": {
      "type": "http",
      "url": "https://mcp.prestonhager.com/grafana/mcp",
      "headers": { "Authorization": "Bearer ${HOMELAB_MCP_GRAFANA}" }
    },
    "homelab-github": {
      "type": "http",
      "url": "https://mcp.prestonhager.com/github/mcp",
      "headers": { "Authorization": "Bearer ${HOMELAB_MCP_GITHUB}" }
    }
  }
}
```

Claude Code fills in `${HOMELAB_MCP_*}` from your environment, so the tokens don't have to live in the file.
Set them once in PowerShell with `[Environment]::SetEnvironmentVariable("HOMELAB_MCP_NIXOS", "<token>", "User")`, or `export` them in your shell profile on Linux.
Check it worked with `claude mcp list`.

Or add one from the command line:

```sh
claude mcp add --transport http homelab-nixos https://mcp.prestonhager.com/nixos/mcp --header "Authorization: Bearer $HOMELAB_MCP_NIXOS"
```

## How it's set up

`nixos/mcp.nix`.

- Each server is a nixpkgs package (`github-mcp-server`, `mcp-grafana`, `mcp-nixos`) run as a systemd service on loopback: `mcp-github` on 8111, `mcp-grafana` on 8112, `mcp-nixos` on 8113.
  They run sandboxed, with a dynamic user, a read-only system, no capabilities and a 384 MB memory cap.
- Caddy is the only way in.
  It allows the LAN ranges plus the podman bridge (`10.88.0.0/16`, so the dashboard container can get in), and checks the bearer token with an `expression` matcher against its environment.
  Wrong or missing tokens get a 401, unknown names a 404, and anything off the LAN a 403.
- github-mcp-server's HTTP mode takes the GitHub token from each request, so Caddy swaps the client's bearer token for the PAT on the way through.
  Clients never see the PAT.
- Write tools are off for now: github-mcp-server runs with `--read-only` and mcp-grafana with `-disable-write`.
  They come back once the dashboard's action confirm flow exists.

## Secrets

`secrets/hosts/ace/mcp.yaml` in `nix-secrets`:

- `mcp-token-github`, `mcp-token-grafana`, `mcp-token-nixos`, `mcp-token-caldav`: the bearer tokens clients send.
  Make a new one with `openssl rand -base64 36 | tr '+/' '-_' | tr -d '='`, then rebuild. Clients using the old one stop working.
- `github-mcp-pat`: a classic GitHub PAT with the `repo` and `notifications` scopes.
- `grafana-mcp-token`: the token of the `mcp` service account in Grafana (Viewer).

## Checking one

```sh
tok=$(sudo cat /run/secrets/mcp-token-nixos)
curl -s -X POST https://mcp.prestonhager.com/nixos/mcp \
  -H "Authorization: Bearer $tok" -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'
```

`journalctl -u mcp-nixos` (or `mcp-github`, `mcp-grafana`) has the server logs.
