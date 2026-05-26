# France + Catalonia 2026 — Trip Map

Resilient, iterable trip planner. Edit one JSON file, regenerate everything, deploy to Netlify with one command.

## Files

| File | Purpose |
|---|---|
| `trip.json` | **Source of truth.** All days, stops, lodging, coords, notes, drive waypoints. |
| `routes.py` | Fetches road-following polylines from OSRM. Caches them. Idempotent. |
| `routes.cache.json` | OSRM polyline cache, keyed by waypoint hash. Regenerated from `routes.py`. |
| `build_map.py` | Reads `trip.json` + cache, emits HTML + KML. |
| `france_trip.html` | Standalone interactive map (Leaflet + OSM, no API key, no signup, road-following routes). |
| `france_trip.kml` | Google My Maps import file. |
| `publish.ps1` | One-shot: fetch routes → build → deploy to Netlify. |
| `dist/` | Staged-for-deploy snapshot (created by `publish.ps1`, safe to delete). |

## Daily workflow

Edit `trip.json`. Then:

```powershell
.\publish.ps1
```

That single command:
1. Calls OSRM for any new/changed drive legs (cache hits are free, no API call)
2. Rebuilds the HTML + KML
3. Stages `dist/` (index.html + france_trip.kml + redirects)
4. Deploys to Netlify and prints the live URL

If you didn't touch any coords, OSRM is skipped entirely thanks to the waypoint-hash cache.

### Flags
```powershell
.\publish.ps1 -SkipFetch              # don't hit OSRM (use cache only)
.\publish.ps1 -SkipBuild -SkipFetch   # redeploy the existing dist/ unchanged
.\publish.ps1 -DraftOnly              # deploy to a preview URL, not the live site
```

## One-time setup (Netlify)

```powershell
npm install -g netlify-cli
netlify login                         # opens a browser to authenticate
cd S:\James\Programming\france-trip
netlify init                          # link this folder to a site
                                      #   → "Create & configure a new site"
                                      #   → publish directory: dist
                                      #   → build command: (leave blank)
```

After `netlify init`, the URL is stable across deploys (e.g. `https://france-trip-xyz.netlify.app/`). Send that to friends — they don't need any account or app, just a browser.

## Two share surfaces

Both are produced by every build. Use whichever fits the moment.

### 1. The Netlify-hosted HTML (default)

Single link, opens in any browser. Sidebar timeline + clickable markers + **road-following drive lines** with km/min in the popup. Has a "↓ Download KML" link in the header for the My Maps path below.

### 2. Google My Maps (collaborative)

For the case where friends want to comment/edit:

1. https://www.google.com/mymaps → **+ Create a new map**
2. Click the layer → **Import** → upload `france_trip.kml` (or download it from the deployed site's KML link)
3. Share the My Maps link from the **Share** button

KML imports keep per-day folders and the cached road geometries.

## Data model (trip.json)

```jsonc
{
  "trip": { "name": "...", "start_date": "...", "end_date": "...", "summary": "..." },
  "days": [
    {
      "date": "2026-06-17",
      "day_num": 6,
      "label": "Gordes → Avignon → Cassis",
      "lodging": { "name": "...", "city": "...", "lat": 43.21, "lon": 5.54 },
      "drive_from": {
        "name": "Gordes",
        "lat": 43.91,
        "lon": 5.20,
        "mode": "drive",                          // or "train" | "fly"
        "route_via": [                            // optional waypoints to bend the route
          { "name": "Avignon", "lat": 43.95, "lon": 4.81 }
        ]
        // route_geometry, distance_m, duration_s are filled in at build time
        // from routes.cache.json — don't edit by hand
      },
      "notes": "...",
      "stops": [
        { "name": "...", "kind": "lunch|monument|viewpoint|...", "lat": ..., "lon": ..., "notes": "..." }
      ]
    }
  ]
}
```

### How routing works

`routes.py` walks every day with `drive_from.mode == "drive"`, builds the waypoint sequence `[from, ...route_via, lodging]`, hashes it, and:
- **Cache hit** → no API call, just reuse the cached polyline
- **Cache miss** → calls OSRM's public demo: `https://router.project-osrm.org/route/v1/driving/...?geometries=geojson`
- Stores `{ geometry, distance_m, duration_s }` keyed by hash in `routes.cache.json`
- Sleeps 1s between requests to be polite to the public demo

Edit a coord or add a `route_via` waypoint → the hash changes → next `routes.py` run refetches just that leg.

Trains and flights aren't routed on roads (obviously) — they fall back to the old straight-line draw in a different visual style.

## Roadmap ideas (when you want to extend)

- `costs.json` — sibling budget tracker; HTML sidebar shows running total
- `bookings.json` — reservations and confirmation numbers per stop
- Real lodging swap-in — drop hotel address + check-in time into the `lodging` block
- Photo strip per day — link to a shared Google Photos album per `day_num`
- Live edit via Netlify Functions — friends can add suggested stops without a PR
- Felt.com publish step — alongside Netlify, push the same data to a Felt map for group comments
