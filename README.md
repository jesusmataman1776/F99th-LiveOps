# F99th Live Ops

The F99th Live Ops dashboard displays DCS mission status, briefings, pilot positions and aircraft tracks. Georgia runs the dashboard. An optional private relay supplies Pennsylvania telemetry.

## Install on Windows

1. Install Python 3.10 or later. Copy the repository contents to `C:\F99th\Dashboard`. On an existing installation, back up the dashboard and retain its local configuration.
2. Create `C:\F99th\LiveOps\telemetry` on each DCS host. Copy the three Lua files from `hooks` to the active dedicated-server profile under `Saved Games\<DCS profile>\Scripts\Hooks`. Restart DCS at the next maintenance window. Confirm that the JSON files update during a mission.
3. On Georgia, run `py -3 C:\F99th\Dashboard\app.py --port 8765`. Open `http://127.0.0.1:8765/`. To start the map manually from the desktop, run `Launcher\Install-F99thLiveOpsShortcut.ps1` once, then use **F99th LiveOps Map**. Keep its console open.
4. For existing Tailscale Funnel installations, check that the HTTPS route forwards to local TCP 8765. Verify the local map before testing the public URL.

## Site configuration

- **Missions.** Set `F99TH_MISSION_ROOT` to the directory that contains the active mission archives if the server uses a custom profile.
- **Pennsylvania relay.** On Pennsylvania, run `py -3 relay\pennsy_feed.py --bind <PA-tailnet-IP> --allow-client <GA-tailnet-IP> --port 8766 --saved-games "<DCS profile path>"`. Replace both addresses and the profile path. Limit inbound TCP 8766 to Georgia on the private network. On Georgia set `F99TH_PA_RELAY_URL` to `http://<PA-tailnet-IP>:8766/api/pilots` before starting the dashboard.
- **Red coalition access.** Set `F99TH_RED_PASSWORD_SHA256` locally to the 64-character SHA-256 hex digest of the site password. Red access stays locked until configured.
- **Map tiles.** The tactical basemap accepts a domain-restricted browser key through `F99TH_CARTO_BASEMAP_KEY`. The map serves this key to browsers. Use a key intended for browser access.

## File register

| Files | Function |
| --- | --- |
| app.py, live_details.py, server_details.py, release_versions.py | Serve the dashboard and read local status, mission details and release information. |
| world_feed.py, relay/ | Read and combine Pennsylvania telemetry with the Georgia feed. |
| index.html, app.js, style.css | Render the map, service indicators and aircraft filters. |
| briefings.html, briefings.js | Display current mission briefings. |
| coordinates.js, mgrs.js, terrain-outlines.js | Format coordinates and draw terrain boundaries. See the included MGRS license files. |
| hooks/ | Export DCS status, pilot roster and aircraft telemetry. |
| assets/, Launcher/ | Supply dashboard graphics, the desktop icon and manual startup scripts. |

## Campaign Operations

The Campaign Map button on each server card is enabled only for a fresh Running
or Paused Foothold mission. It opens /campaign?server=georgia or
/campaign?server=pennsylvania. /campaign automatically selects an active site
(Pennsylvania first when both are active). The normal world map is unchanged.

The Campaign page uses OpenFreeMap Positron vector tiles, localized with English names first, Latin transliterations second, and local names only where neither exists. MapLibre GL JS and its Leaflet adapter load from version-pinned, integrity-checked CDN assets. No map account or key is needed. Visitors with disabled WebGL, network errors or blocked dependencies automatically retain the standard OpenStreetMap basemap; campaign zones and controls stay available. Only the Campaign page permits the required CDN, map tile and WebGL worker resources.

The read-only reader matches the active mission archive, reads its theatre and
literal Foothold save declarations, then verifies that the mission-written
Missions/Saves/foothold.status marker identifies a matching save inside that
directory. A save must have been written during the current session. Missing,
ambiguous, unsupported or malformed data results in an unavailable map, not a
fallback to another campaign. Hidden records contribute only to totals. Zone
control excludes inactive zones, and connections show saved links. The map
rechecks mission identity and progress every 10 seconds.

1. On Pennsylvania deploy relay/foothold.py alongside the existing
   pennsy_feed.py. Restart only the existing private telemetry relay.
2. On Georgia deploy app.py, campaign_feed.py, relay/foothold.py, index.html,
   app.js, style.css, campaign.html and campaign.js. Preserve site-local
   configuration, production dashboard customizations and existing vendor files.
   Restart only the web app.
3. Verify /api/campaign?server=pennsylvania and /api/campaign?server=georgia,
   /campaign, / and /briefings. No DCS mission or save modifications.
4. Restore backed-up files and restart only the affected services for rollback.

Run python -m unittest -v test_campaign before deploying. Tests cover Syria,
Caucasus, per-server selection, mission switches, stale/mismatched saves,
public field filtering and relay ACLs. Other Foothold variants are supported
when their archive declares a matching literal save basename and their save
uses the supported zonePersistance layout; unrecognized layouts fail closed.

For a browser integration test on a Windows host with Node.js 22+ and Edge, run `node test_english_browser.cjs http://127.0.0.1:18765` against an isolated staging instance with a verified active Pennsylvania Foothold feed. This checks labels, overlays, zoom/pan, mobile layout, and map-provider failure fallback. Use the existing local test route; never expose the staging port publicly.
Run `node test_no_webgl.cjs http://127.0.0.1:18765` separately to confirm a browser without WebGL can still pan, zoom, view the standard basemap, and inspect campaign zones.
