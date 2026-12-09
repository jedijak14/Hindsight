# Hindsight

**A local-first, shared memory layer for your AI clients.** Hindsight pairs a small searchable memory map with an ordinary Markdown vault. Your data lives on your Windows machine; the web interface can also be deployed to Vercel and pointed back to your private engine.

> **Important:** Vercel hosts the web UI only. It does not host, copy, or back up your memories. The SQLite database and Markdown vault remain local. Connecting a hosted UI to your PC requires deliberate private-network and CORS configuration; do not expose the API publicly.

## What works in this MVP

- Windows-friendly local web app and Python standard-library API (`server.py`); no account or third-party service required.
- Structured quick memories (Person, Preference, Goal, Project, Place, Workflow, Note), tags, search, and deletion, stored in SQLite.
- Markdown note creation and listing in a folder you can open in Obsidian or sync with your preferred folder-sync tool.
- Stdio MCP bridge (`mcp_server.py`) with `search_memory`, `remember`, `list_vault_notes`, `search_vault`, and `read_vault_note` tools.
- Optional remote access controls: explicit origin allowlist and bearer token, suitable for a private Tailscale network.
- Static web UI deployable to Vercel. App functionality needs the local engine to be running.

## Run on Windows

1. Install Python 3.10+ from python.org (check **Add Python to PATH**), or use the packaged Windows app when available.
2. Download/clone this repository and double-click `run_windows.bat` (or run `python server.py` from PowerShell in the project folder).
3. Open **http://127.0.0.1:8765**. Memory data is stored at `%USERPROFILE%\.hindsight\memory.sqlite3`; Markdown notes default to `%USERPROFILE%\Hindsight Vault`.
4. To choose another vault folder, set `HINDSIGHT_VAULT` before launch. Example PowerShell:

   ```powershell
   $env:HINDSIGHT_VAULT = "$HOME\OneDrive\Obsidian\Hindsight"
   python .\server.py
   ```

Local mode binds to loopback only. It is not reachable from other devices by default. The database uses SQLite WAL mode; do not sync its database files between devices. Use MCP or the private API for shared access. Back up the database with the app stopped or by using SQLite's backup tools.

## Windows `.exe`

This repository includes a PyInstaller spec and a Windows build script. On a Windows machine with Python installed, run `build_windows.bat`; the app is generated at `dist\Hindsight.exe` as a single-file executable and opens the local interface. Python is not required on the target machine. Each release also has a GitHub Actions workflow (`.github/workflows/windows-build.yml`) that can produce the executable on Windows. The `.exe` is a local server app, not a hosted/cloud service.

## MCP clients

Run `python mcp_server.py` over stdio. Add a server entry to your MCP client configuration, replacing the example path with the actual checkout path:

```json
{
  "mcpServers": {
    "hindsight": {
      "command": "python",
      "args": ["C:\\Users\\you\\Hindsight\\mcp_server.py"]
    }
  }
}
```

The MCP bridge and local API access the same SQLite database and vault. It runs on the machine where the MCP client runs; for a remote client, configure the private API rather than sharing the SQLite file.

## Vercel web UI

1. Import this repository into Vercel and deploy the root project. `vercel.json` serves the static `web/` directory.
2. The UI has no server-side database and can be used as a Vercel-hosted front end. To use it with your own memory data, run Hindsight on your Windows machine and connect through a private HTTPS endpoint on your tailnet (for example, a Tailscale Serve URL).
3. On the Windows machine, configure a long random `HINDSIGHT_API_TOKEN`, set `HINDSIGHT_HOST` to a tailnet-reachable interface, and set `HINDSIGHT_CORS_ORIGINS` to the exact deployed origin, such as `https://your-project.vercel.app` (no trailing slash). Restart the server. In the web UI's **Settings & connections**, enter the private API URL and token.
4. The connection is browser-to-private-engine; Vercel does not proxy your private data. Your browser must be able to reach the private address. Keep the API off the public internet, never commit or share the token, and use HTTPS for remote access. `HINDSIGHT_API_TOKEN` can be set in PowerShell before launching; the app also creates a local token file in `%USERPROFILE%\.hindsight\api-token` when network access is enabled.

Example PowerShell setup (use your actual tailnet host and a unique secret):

```powershell
$env:HINDSIGHT_HOST = "0.0.0.0"
$env:HINDSIGHT_CORS_ORIGINS = "https://your-project.vercel.app"
$env:HINDSIGHT_API_TOKEN = "replace-with-a-long-random-secret"
python .\server.py
```

Binding to `0.0.0.0` is intentionally opt-in. Prefer binding to your Tailscale interface IP if practical, and configure Windows Firewall to allow only private-network traffic. The default allowlist is empty.

## Email accounts and encrypted sync

The web UI includes real email/password sign-up and sign-in through a Supabase Auth project. There is no shared Hindsight account service to provision on your behalf, so make your own Supabase project and enter its **Project URL** and **public anon key** in the sign-in window. Never enter a `service_role` key. Supabase may require email confirmation before the first sign-in.

1. Create a Supabase project and run [`supabase/schema.sql`](supabase/schema.sql) in its SQL Editor. The table has row-level security: each authenticated account can access only its own row.
2. In Supabase **Authentication → URL Configuration**, allow the exact Hindsight web origin as a redirect URL. Enable email confirmation if desired.
3. In Hindsight, enter the Project URL and public anon key, then create/sign into your email account.
4. On each device, start its local Hindsight engine and connect it in Settings. Sign in, enter the same **sync passphrase** (minimum 12 characters), and choose **Sync now · encrypted**.
4. Snapshot encryption happens in the browser with AES-256-GCM; the key is derived with PBKDF2-SHA-256. Only ciphertext is sent to Supabase. The sync passphrase is never uploaded or stored by Hindsight. If you lose it, the cloud snapshot cannot be recovered.

Sync is an explicit merge, not continuous/background sync: existing memories are deduplicated and conflicting Markdown notes are preserved as a `-sync-N` copy. Keep a separate backup. Supabase stores account auth and the encrypted snapshot; your working SQLite database and Markdown vault remain local.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `HINDSIGHT_HOME` | `~/.hindsight` | Local database and token directory |
| `HINDSIGHT_VAULT` | `~/Hindsight Vault` | Plain Markdown vault folder |
| `HINDSIGHT_HOST` | `127.0.0.1` | Listen on loopback; change only for private network use |
| `HINDSIGHT_PORT` | `8765` | Local API/web port |
| `HINDSIGHT_CORS_ORIGINS` | empty | Comma-separated exact browser origins allowed to call the API |
| `HINDSIGHT_API_TOKEN` | generated token in network mode | Bearer secret required for network/API-origin access |

## Development checks

```sh
python -m unittest discover -s tests
python server.py
```

The current build deliberately keeps capture/search usable without any model. Optional local inference, embeddings, richer MCP resources, and guided backup/export flows are follow-on modules rather than requirements for core memory access.
