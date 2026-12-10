# Open WebUI on the home server

Always-on Open WebUI for the Debian 13 laptop (`homeserver`), plus the Seedream
image proxy from `RunpodImage`, SearXNG for web search and the sharp-search MCP
server (search and page-fetch tools for Open WebUI, Claude Code and other MCP clients). Reached through Tailscale; only
sharp-search is also published, behind a Cloudflare Access sign-in, for
claude.ai. The language models run elsewhere.

```
 Phone / PC ──(Tailscale, HTTPS)──► homeserver: tailscale serve ──► 127.0.0.1:3000
                                                                     │
                                        ┌────────────── Docker Compose project "homeserver-ai" ──────────────┐
                                        │  open-webui (official image, chats in ./data)                       │
                                        │      │ private network                                              │
                                        │      ├──► seedream:8787 (image proxy) ──────────► BytePlus Seedream │
                                        │      ├──► searxng:8080 (web search) ────────────► search engines    │
                                        │      └──► sharp-search:8080/mcp (MCP tools) ────► search engines, web│
                                        └─────────────────────────────────────────────────────────────────────┘
                     open-webui ──► Venice API (daily chat)
                     open-webui ──► Runpod GPU Pod :8000 (only while you run it)
```

## Files

| File | What it is |
|---|---|
| `docker-compose.yml` | The five services (four plus the `cloudflared` tunnel) and all their settings |
| `.env.example` | Template for `.env` (secrets and per-machine values) |
| `seedream/` | The image proxy (`seedream_proxy.py`, same code as `RunpodImage` plus `SEEDREAM_HOST`), its `Dockerfile` and pinned `requirements.txt` |
| `searxng/settings.yml` | SearXNG settings (turns on the JSON output Open WebUI needs) |
| `tests/` | Proxy and Compose file tests (no network needed) |
| `scripts/backup.sh` | Consistent backup of the database and uploads |

## Setup

Already done on `homeserver`: Debian 13, Docker with the Compose plugin, Tailscale.

### 1. Copy this folder to the server

Any folder works; nothing depends on its path. From PowerShell on the PC, for
example:

```powershell
scp -r D:\Development\AI\HomeserverImage joaom@homeserver:~/homeserver-ai
```

(Or `git clone` the repository on the server.) Run every command below from
that folder.

### 2. Create `.env`

On the server (`ssh joaom@homeserver`):

```bash
cd <project-folder>        # the folder from step 1
cp .env.example .env && chmod 600 .env
openssl rand -hex 32        # paste the output into WEBUI_SECRET_KEY
openssl rand -hex 32        # paste this one into SEARXNG_SECRET
nano .env
```

Fill in `WEBUI_SECRET_KEY`, `SEARXNG_SECRET`, `SEARXNG_BASE_URL`, `WEBUI_URL`, `WEBUI_ADMIN_EMAIL`, `WEBUI_ADMIN_PASSWORD`,
`OPENAI_API_BASE_URLS`, `OPENAI_API_KEYS` and `ARK_API_KEY`. `WEBUI_URL` is this machine's Tailscale name with `https://`:
`tailscale dns status` prints it ("Other devices in your tailnet can reach
this device at …").

**Do this before the first start.** Open WebUI copies most settings into its
database the first time it starts with an empty `data` folder. After that, the
database wins: change them in **Admin Panel › Settings**, not in `.env`.

### 3. Start

```bash
docker compose up -d --build
docker compose ps                      # all four "running"; open-webui becomes "healthy" after a while
docker compose logs -f open-webui      # Ctrl+C to stop following
```

The first start takes several minutes on this hardware: Open WebUI runs its
database setup and downloads its small local models (document embeddings,
speech-to-text) into `./data`. Then check:

```bash
curl -s http://127.0.0.1:3000/health                    # {"status":true}
docker compose exec seedream python -c "import urllib.request;print(urllib.request.urlopen('http://127.0.0.1:8787/health').read().decode())"
```

The second command shows the proxy's defaults (`pod_key_set: true` means
`ARK_API_KEY` arrived; the key itself is never shown).

### 4. HTTPS on your tailnet

1. In the Tailscale admin console, **DNS** page: enable **HTTPS Certificates**
   (MagicDNS is already on).
2. On the server:

```bash
sudo tailscale serve --bg 3000
tailscale serve status
```

`--bg` keeps it running across reboots. Open `WEBUI_URL` on the phone or PC.
Phones need HTTPS for the microphone and for installing the site as an app.
To stop serving: `sudo tailscale serve reset`.

### 5. First login and lock-down

- **With `WEBUI_ADMIN_EMAIL` and `WEBUI_ADMIN_PASSWORD` set** (as on the Pod):
  Open WebUI created that admin account on the first start and turned off new
  sign-ups. Log in with it, then delete the `WEBUI_ADMIN_PASSWORD` line from
  `.env`: it's only read while the database has no users, so keeping the
  plain-text password on disk has no benefit.
- **Without them:** the first account you create becomes the admin. Create it,
  then in **Admin Panel › Settings › General** turn off **Enable New Sign Ups**.
- **If you moved your chats from the Pod:** your Pod account (email and
  password) comes with the database, and the admin variables are ignored
  because a user already exists.

### 6. Use the Runpod GPU Pod from here

Open WebUI and the image proxy no longer need to run on the Pod. In the Pod's
settings (Edit Pod):

- Environment: `OWUI_ENABLE=false`, `SEEDREAM_ENABLE=false` (keep `LLAMA_API_KEY`).
- HTTP ports: `8000` only.

Then add the Pod in **Admin Panel › Settings › Connections** (or in `.env`
before the first start): URL `https://<pod-id>-8000.proxy.runpod.net/v1`, key =
the Pod's `LLAMA_API_KEY`. The Pod ID, and so the URL, changes if the Pod is
migrated. While the Pod is stopped, its models just disappear from the list
after a 3-second wait.

### 7. Web search

Open WebUI reaches SearXNG directly over the private Compose network. Check it
from inside Open WebUI's container:

```bash
docker compose exec open-webui curl -s -o /dev/null -w '%{http_code}\n' 'http://searxng:8080/search?q=test&format=json'   # 200
```

If you added SearXNG to a server that was already running, the database may
override the values in `docker-compose.yml`. In **Admin Panel › Settings › Web
Search**, check that search is on, the engine is `searxng` and the query URL is
`http://searxng:8080/search`. Then turn on web search in a chat.

Search engines see this machine's home IP address, and heavy use can get it
blocked or sent CAPTCHAs (see Possible errors).

To use SearXNG's own search page from your devices, set `SEARXNG_BASE_URL` in
`.env` to your `WEBUI_URL` plus `/searxng/`, then:

```bash
docker compose up -d searxng
sudo tailscale serve --bg --set-path=/searxng 8888
```

Open it at `WEBUI_URL` plus `/searxng/`. Open WebUI stays at `/`. To remove only
this page: `sudo tailscale serve --set-path=/searxng off`.

**SearXNG has no login.** Every device allowed to reach this machine's port 443
can use it, including other accounts on your tailnet. Don't use `/search` as the
path: it collides with SearXNG's own results page, and searches land on the home
page.

### 8. Search and fetch tools (sharp-search)

[sharp-search](https://github.com/Belluxx/sharp-search) is an MCP server with two
tools: `search` (its own SearXNG inside the container, separate from the one
above) and `fetch` (reads a web page as Markdown, including many pages behind
bot checks). `fetch` only connects to public IP addresses, so it can't reach
the other containers or your LAN.

**Open WebUI.** In **Admin Settings › Integrations › Connectors** (called
External Tool Servers before Open WebUI 0.14), add a connection: type **MCP**,
URL `http://sharp-search:8080/mcp`, no authentication. Then, per model (**Admin Panel › Settings › Models**, or
the chat's **Controls**), set **Function Calling** to **Native**, and turn the
tools on in a chat.

**Your tailnet.** Publish it next to Open WebUI:

```bash
docker compose up -d sharp-search
sudo tailscale serve --bg --set-path=/sharp-search 8890
```

The MCP address is `WEBUI_URL` plus `/sharp-search/mcp`. In Claude Code on a
device on your tailnet:

```bash
claude mcp add -s user --transport http sharp-search https://homeserver.<your-tailnet>.ts.net/sharp-search/mcp
claude mcp list                        # sharp-search: ... ✓ Connected
```

Other MCP clients that run on your own devices (Claude Desktop, Cursor, VS
Code, Codex) take the same URL as a Streamable HTTP server. To remove it from
the tailnet: `sudo tailscale serve --set-path=/sharp-search off`.

**sharp-search has no login.** On the tailnet, every device allowed to reach
this machine's port 443 can use it, including other accounts on your tailnet.
The claude.ai address below is protected by Cloudflare Access instead. Its
searches and page fetches come from your home IP.

Check it from inside Open WebUI's container, and from a PC on the tailnet:

```bash
docker compose exec open-webui curl -s -X POST -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' http://sharp-search:8080/mcp
curl -s -X POST -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' https://homeserver.<your-tailnet>.ts.net/sharp-search/mcp
```

Both print a JSON list with the `search` and `fetch` tools.

#### claude.ai (Cloudflare Tunnel)

claude.ai calls custom connectors from Anthropic's servers, not from your
tailnet, so this publishes sharp-search at `https://search.joaomariok.link/mcp`
with a Google sign-in in front of it:

```
claude.ai ──► search.joaomariok.link: Cloudflare Access (Managed OAuth, owner only)
          ──► tunnel ──► cloudflared ──(tunnel network)──► sharp-search:8080/mcp
```

The `cloudflared` container only makes outbound connections (no ports) and is
on the `tunnel` network only, so sharp-search is the one container it can
reach. Do the steps **in this order**: the Access app comes first, so the
hostname is never public, not even for a minute.

1. **Access app.** In Cloudflare Zero Trust: **Access › Applications › Add an
   application › Self-hosted**.
   - Domain `search.joaomariok.link`, no path (the whole hostname).
   - Policy: **Allow**, Include › Emails › your Google address. Identity
     provider: Google only.
   - Turn on **Managed OAuth**. Under dynamic client registration, turn off
     **Allow localhost clients** and **Allow loopback clients**, and allow only
     claude.ai's redirect URI (copy it from the hub's `/mcp` app).
   - Keep the access token lifetime short (default 15 minutes). Access checks
     the policy again at each refresh, so removing your email locks claude.ai
     out within that time.
   - Copy the application's **AUD tag** (only needed for the optional step 4).

   This is another copy of the owner policy, with the hub's apex app and its
   `/mcp` app. A change to who may sign in has to be made on all three.
2. **Tunnel.** **Networks › Tunnels › Create a tunnel › Cloudflared**. Copy its
   token into `.env` on the server as `TUNNEL_TOKEN=...` (`chmod 600 .env`), then:

   ```bash
   docker compose up -d
   docker compose logs cloudflared     # "Registered tunnel connection"
   ```
3. **One published route.** **Networks › Tunnels** › your tunnel › **Routes**
   tab › **Add route › Published application**:
   - Subdomain `search`, domain `joaomariok.link`, path empty.
   - Service type **HTTP**, URL `sharp-search:8080` (the container name, not
     `localhost`).
   - **Additional application settings › HTTP**: turn on **Disable Chunked
     Encoding** (sharp-search rejects requests without `Content-Length`). Leave
     the HTTP Host Header empty and TLS and Connection at their defaults.

   Saving creates a proxied `search` DNS record pointing to
   `<tunnel-id>.cfargotunnel.com`; if a `search` record already exists, delete
   it first. Add no other hostnames and no private network (CIDR) routes;
   anything that matches no route gets a 404. `docker compose logs cloudflared`
   then shows "Updated to new configuration".
4. **Optional: an Access check in cloudflared too.** Not done on this server.
   cloudflared can refuse any request without a valid Access token, a second
   lock in case the Access app is ever deleted or loosened. Without it, the
   Access app is the only lock, so run step 5 again after every change to it.
   Cloudflare's docs list the setting (`access`: `required`, `teamName`,
   `audTag`), but the dashboard's route settings only show HTTP, TLS and
   Connection, so it is set with the API. You need:

   | Value | Where |
   |---|---|
   | Account ID | dash.cloudflare.com › the `joaomariok.link` zone › Overview, right column |
   | Tunnel ID | **Networks › Tunnels**, the tunnel's ID (a UUID) |
   | Team name | Zero Trust › **Settings**: the `<team>` in `<team>.cloudflareaccess.com` |
   | AUD tag | **Access › Applications** › the app › Application Audience (AUD) Tag |

   Create an API token in **My Profile › API Tokens › Create Custom Token** with
   only Account › **Cloudflare Tunnel › Edit**, your account only, and an end
   date of today. On the server (`sudo apt install jq` if needed):

   ```bash
   read -rs CF_API_TOKEN && export CF_API_TOKEN   # paste the API token; it stays out of history
   ACCOUNT=<account id>; TUNNEL=<tunnel id>; TEAM=<team>; AUD=<aud tag>
   API=https://api.cloudflare.com/client/v4/accounts/$ACCOUNT/cfd_tunnel/$TUNNEL/configurations
   # Current configuration: your route plus a final http_status:404 rule.
   curl -s -H "Authorization: Bearer $CF_API_TOKEN" "$API" | jq '.result.config' > tunnel.json
   jq --arg team "$TEAM" --arg aud "$AUD" \
     '(.ingress[] | select(.hostname == "search.joaomariok.link") | .originRequest.access) = {required: true, teamName: $team, audTag: [$aud]} | {config: .}' \
     tunnel.json > put.json
   # Must print the access object. Nothing printed = the hostname didn't match: stop.
   jq '.config.ingress[] | select(.hostname == "search.joaomariok.link") | .originRequest' put.json
   # The PUT replaces the whole configuration. Expect: true
   curl -s -X PUT -H "Authorization: Bearer $CF_API_TOKEN" -H 'content-type: application/json' --data @put.json "$API" | jq .success
   rm tunnel.json put.json; unset CF_API_TOKEN
   ```

   Then delete the API token. Not checked: whether a later edit of the route in
   the dashboard keeps this setting.
5. **Check that it is locked**, from a device that is not signed in:

   ```bash
   curl -i -X POST https://search.joaomariok.link/mcp
   curl -s https://search.joaomariok.link/.well-known/oauth-authorization-server
   ```

   The first must answer `401 Unauthorized` from Cloudflare, with
   `Www-Authenticate: Bearer realm="OAuth", error="invalid_token", ...` (a 401,
   not a redirect, is how Managed OAuth answers non-browser clients). The second
   prints JSON whose `issuer` is `https://<team>.cloudflareaccess.com` and which
   has a `registration_endpoint`, so claude.ai can register itself. A 401 only
   proves the lock: Access answers before the tunnel is used; step 6 tests the
   rest. If your own DNS doesn't find the name yet, see Possible errors, or add
   `--resolve search.joaomariok.link:443:<an IP from nslookup search.joaomariok.link 1.1.1.1>`.

   | Instead you see | Meaning | Do |
   |---|---|---|
   | `200` with JSON-RPC, or `405` with `allow: POST` | sharp-search answered: **open to anyone** | `docker compose stop cloudflared` now, then fix the Access app's domain and policy |
   | `302` redirect | Managed OAuth is off | Turn it on (step 1) |
   | Error 1033 | cloudflared isn't connected | `docker compose logs cloudflared`, check `TUNNEL_TOKEN` |
   | `502` | cloudflared can't reach sharp-search | See `dns_error` or 502 in Possible errors |
6. **claude.ai.** **Customize › Connectors › Add custom connector**: name
   `sharp-search`, URL `https://search.joaomariok.link/mcp`, OAuth client ID
   and secret empty (Access registers claude.ai itself). **Connect**, choose
   Google on the Access page and sign in. If sign-in fails with a redirect
   error, add the redirect URI shown in that page's address to the Access app's
   allowed list. Then:
   - Set `search` and `fetch` to **Needs approval**: a web page can tell
     Claude to put private data into a search query or a URL, and approving
     each call is what stops it.
   - Test in a new chat with the connector on: "Use sharp-search to search for
     the Debian 13 release date". Approve; it returns results.
   - Sign-ins and refusals show in Zero Trust › **Logs › Access** (sharp-search
     logs no requests). claude.ai renews its token every 15 minutes and Access
     checks the policy each time.

   Claude Code also loads claude.ai connectors, so it would show sharp-search
   twice (`sharp-search` from the tailnet and `claude.ai sharp-search MCP`).
   To hide the claude.ai copy in every project, add to `~/.claude/settings.json`:

   ```json
   "deniedMcpServers": [{ "serverName": "claude.ai sharp-search MCP" }]
   ```

   or toggle it off in `/mcp` (this project only).

**Kill switch:** `docker compose stop cloudflared`; the address then shows
Error 1033 to everyone. The next `docker compose up -d` starts it again; to
turn it off for good, delete the route or the tunnel in **Networks › Tunnels**
and remove the connector in claude.ai. To sign claude.ai out, revoke the Access
app's existing tokens. If the tunnel token leaks, refresh it in the tunnel's
settings, update `.env` and run `docker compose up -d cloudflared`. Raise
`CLOUDFLARED_TAG` every few months: Cloudflare supports cloudflared releases
for about a year.

### 9. Backups

```bash
sudo apt install -y sqlite3
sudo sh scripts/backup.sh          # writes ./backups/webui-<date>.db and uploads-<date>.tar.gz
```

Nightly at 03:30, added to root's crontab (run from the project folder; `$PWD`
fills in its path):

```bash
(sudo crontab -l 2>/dev/null; echo "30 3 * * * sh $PWD/scripts/backup.sh >> /var/log/openwebui-backup.log 2>&1") | sudo crontab -
sudo crontab -l                    # check the line
```

If you move the folder, edit the line with `sudo crontab -e`.

Keeps the newest 14 of each (`BACKUP_KEEP`). The backups still sit on the same
disk: copy `backups/` to another device now and then, for example from
PowerShell with `scp -r joaom@homeserver:<project-folder>/backups D:\Backups\homeserver-ai`.
Also keep a copy of `.env` somewhere safe: without `WEBUI_SECRET_KEY`, a
restored database logs everyone out.

**Restore:** `docker compose stop open-webui`, copy the backup over
`data/open-webui/webui.db` (and delete any `webui.db-wal` / `webui.db-shm`
next to it), unpack the uploads, `docker compose start open-webui`.

## Optional: bring your chats from the Pod

Do this **before step 3** (or delete `./data` first). The Pod was built with
Open WebUI 0.12.5; on its first start here, the newer version converts the
database to its own format, which can't be undone, so keep `owui-export.tgz`
as your backup.

1. In the Pod's terminal (Runpod › Connect), make a consistent copy of the
   database (a plain copy of a running SQLite file can miss recent writes),
   pack it with the uploads and, if you used Documents/Knowledge, the
   `vector_db` folder, and send it:

```bash
cd /workspace/open-webui
/opt/open-webui/bin/python -c "import sqlite3; s=sqlite3.connect('webui.db'); d=sqlite3.connect('/workspace/webui.db'); s.backup(d); d.close()"
tar -czf /workspace/owui-export.tgz -C /workspace webui.db -C /workspace/open-webui $(ls -d uploads vector_db 2>/dev/null)
runpodctl send /workspace/owui-export.tgz        # prints a one-time code
```

Runpod says `runpodctl` is pre-installed on all Pods; check with `which runpodctl`.

2. On the server, in the project folder, receive it with `runpodctl receive <code>`
   ([install runpodctl](https://docs.runpod.io/runpodctl/overview)), then:

```bash
mkdir -p data/open-webui
tar -xzf owui-export.tgz -C data/open-webui
```

3. Start (step 3), log in with your **Pod account** (a new session is normal),
   then fix the settings that came from the Pod, because the database wins
   over `.env`:
   - **Connections:** Venice, and the Pod's proxy URL instead of `http://127.0.0.1:8000/v1`.
   - **Images:** the image connection(s) made from the Pod's settings → URL `http://seedream:8787/v1`.
   - **General:** WebUI URL → your `WEBUI_URL`.

## Updating Open WebUI

Updates change the database and can't be undone, so back up first.

```bash
sudo sh scripts/backup.sh
nano .env                          # OPEN_WEBUI_TAG=v0.x.y (see the releases page)
docker compose pull open-webui
docker compose up -d
```

Proxy changes: edit `seedream/`, then `docker compose up -d --build seedream`.

SearXNG has no data to back up: set a newer `SEARXNG_TAG` in `.env`, then
`docker compose pull searxng && docker compose up -d searxng`.

sharp-search has no data either: set a newer `SHARP_SEARCH_TAG` in `.env`
(the release tag without the "v"), then
`docker compose pull sharp-search && docker compose up -d sharp-search`.

## Tests (proxy and Compose file)

```bash
python3 -m venv .venv && .venv/bin/pip install -r tests/requirements.txt
.venv/bin/python -m pytest -q tests
```

## Possible errors

| Symptom | Cause / fix |
|---|---|
| `required variable WEBUI_SECRET_KEY is missing` (or `OPENAI_API_…`) | `.env` is missing that value, or you're not in the project folder. |
| A value with `$` gets mangled | Compose expands `$` in `.env`. Write `$$` for a literal `$`. |
| `open-webui` restarts in a loop | `docker compose logs open-webui`. "Killed" or exit code 137 means out of memory: raise `OWUI_MEM_LIMIT`. |
| Site loads but chats never answer / "connection lost" | WebSockets blocked, or `WEBUI_URL` doesn't match the address you use. Open it exactly as `WEBUI_URL`. Tailscale's docs don't mention WebSockets; if it's the cause, set `ENABLE_WEBSOCKET_SUPPORT=false` in the compose file as a test. |
| `tailscale serve` asks you to enable HTTPS | Do step 4.1, then run it again. |
| Images fail with "Bad Request" | Open WebUI hides the reason: `docker compose logs seedream` shows BytePlus's error code. |
| Proxy log: `401 no API key` | `ARK_API_KEY` empty in `.env`, or Open WebUI's image key field isn't `default`. Then `docker compose up -d seedream`. |
| Changed `.env`, nothing happened | That setting lives in the database now (see step 2). Change it in Admin Panel › Settings. |
| Pod models missing | Pod stopped, port 8000 not exposed, wrong key, or the Pod ID changed. Test from the server: `curl -s -H "Authorization: Bearer <llama-key>" https://<pod-id>-8000.proxy.runpod.net/v1/models` |
| Very long Pod requests fail | Possibly Runpod's HTTP proxy timeout (not verified for this setup). Shorter contexts help; streaming keeps the connection active. |
| Web search fails with a 403 | `search.formats` in `searxng/settings.yml` is missing `json`. After fixing it: `docker compose restart searxng`. |
| Web search returns few or no results | A search engine is blocking this IP: `docker compose logs searxng` names it. Disable that engine in `searxng/settings.yml` or try again later. |
| Web search is very slow | Open WebUI fetches and embeds every result page. Set **Bypass Embedding and Retrieval** in Admin Panel › Settings › Web Search; this can send more text to the model, which costs more tokens on Venice. |
| sharp-search answers 404 | The path must end in `/mcp`: `http://sharp-search:8080/mcp`, or `WEBUI_URL` plus `/sharp-search/mcp`. |
| sharp-search answers 403 | It rejects requests whose `Origin` header is not localhost (a browser-based client). Use a client that runs outside the browser, such as Claude Code. |
| sharp-search answers 403 through `search.joaomariok.link` | claude.ai sent an `Origin` header. In Cloudflare, add a request-header transform rule for that hostname that removes `Origin`. |
| sharp-search answers 400 through `search.joaomariok.link` | **Disable Chunked Encoding** is off on the route (step 3 of the claude.ai section): sharp-search needs `Content-Length`. |
| `dns_error` or 502 from the tunnel | cloudflared can't reach sharp-search: both must be on the `tunnel` network (`docker network inspect homeserver-ai_tunnel`), and the route must say `sharp-search:8080`. |
| claude.ai can't sign in to the connector | Check the Access app: your email in the policy, Managed OAuth on, and claude.ai's redirect URI in the allowed list. |
| `search.joaomariok.link` doesn't resolve right after you add the route | Your DNS still remembers that the name didn't exist. Refresh Pi-hole (`pihole reloaddns`; v5: `pihole restartdns reload`), then `ipconfig /flushdns` on Windows, or wait about 30 minutes. claude.ai is not affected. |
| sharp-search shows up twice in Claude Code | One is the claude.ai connector. Deny `claude.ai sharp-search MCP` in `~/.claude/settings.json` (claude.ai section, step 6) or toggle it off in `/mcp`. |
| `required variable TUNNEL_TOKEN is missing` | Add the tunnel token to `.env` (claude.ai section, step 2). |
| sharp-search tools never run in Open WebUI | Set the model's **Function Calling** to **Native**, and turn the tools on in the chat. |
| `backup.sh`: `unable to open database` | Run it with `sudo`. |
