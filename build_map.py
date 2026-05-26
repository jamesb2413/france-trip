"""
build_map.py — Build shareable trip artifacts from trip.json.

Outputs:
  - france_trip.kml   : Google My Maps import file (one layer per day)
  - france_trip.html  : Standalone interactive map (Leaflet + OSM, no API key)

Usage:
  python build_map.py

Iterate by editing trip.json and re-running. Both outputs regenerate from scratch.
"""

from __future__ import annotations

import hashlib
import json
import html
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

HERE = Path(__file__).resolve().parent
TRIP_PATH = HERE / "trip.json"
CACHE_PATH = HERE / "routes.cache.json"
KML_PATH = HERE / "france_trip.kml"
HTML_PATH = HERE / "france_trip.html"


def _waypoint_hash(coords: list[tuple[float, float]]) -> str:
    h = hashlib.sha1()
    h.update(json.dumps(coords).encode("utf-8"))
    return h.hexdigest()[:16]


def _attach_route_geometry(trip: dict, cache: dict) -> None:
    """For each day with a drive leg, attach cached OSRM geometry if available.

    Adds drive_from.route_geometry (GeoJSON [lon,lat] pairs), distance_m, duration_s.
    Leaves the leg untouched if no cache entry exists (HTML/KML fall back to
    straight-line waypoint segments).
    """
    for day in trip["days"]:
        df = day.get("drive_from")
        if not df:
            continue
        if df.get("mode", "drive") != "drive":
            continue
        lodging = day.get("lodging")
        if not lodging:
            continue
        coords = [(df["lon"], df["lat"])]
        coords += [(w["lon"], w["lat"]) for w in df.get("route_via", [])]
        coords.append((lodging["lon"], lodging["lat"]))
        key = _waypoint_hash(coords)
        if key in cache:
            df["route_geometry"] = cache[key]["geometry"]
            df["distance_m"] = cache[key]["distance_m"]
            df["duration_s"] = cache[key]["duration_s"]

# Distinct colors per day (good contrast on OSM tiles, KML uses AABBGGRR hex)
DAY_COLORS = [
    {"hex": "#E63946", "kml": "ff3a39e6"},  # red
    {"hex": "#F4A261", "kml": "ff61a2f4"},  # orange
    {"hex": "#E9C46A", "kml": "ff6ac4e9"},  # yellow
    {"hex": "#2A9D8F", "kml": "ff8f9d2a"},  # teal
    {"hex": "#264653", "kml": "ff534626"},  # deep blue-green
    {"hex": "#8338EC", "kml": "ffec3883"},  # purple
    {"hex": "#3A86FF", "kml": "ffff863a"},  # blue
    {"hex": "#FB5607", "kml": "ff0756fb"},  # bright orange
    {"hex": "#06A77D", "kml": "ff7da706"},  # green
]


def color_for(day_num: int) -> dict:
    return DAY_COLORS[(day_num - 1) % len(DAY_COLORS)]


# ---------- KML ----------

def build_kml(trip: dict) -> str:
    meta = trip["trip"]
    days = trip["days"]

    styles = []
    for i in range(len(days)):
        c = color_for(i + 1)
        styles.append(f"""
    <Style id="day{i+1}-pin">
      <IconStyle>
        <color>{c['kml']}</color>
        <scale>1.1</scale>
        <Icon><href>http://maps.google.com/mapfiles/kml/paddle/{(i % 9) + 1}.png</href></Icon>
      </IconStyle>
      <LabelStyle><scale>0.9</scale></LabelStyle>
    </Style>
    <Style id="day{i+1}-line">
      <LineStyle><color>{c['kml']}</color><width>4</width></LineStyle>
    </Style>""")

    folders = []
    for d in days:
        day_num = d["day_num"]
        date = d["date"]
        label = xml_escape(d["label"])
        notes = xml_escape(d.get("notes") or "")
        placemarks = []

        # Lodging marker
        lodging = d.get("lodging")
        if lodging:
            placemarks.append(_kml_placemark(
                name=f"[Day {day_num} — Sleep] {lodging['name']}",
                lon=lodging["lon"],
                lat=lodging["lat"],
                desc=f"{date} overnight",
                style_id=f"day{day_num}-pin",
            ))

        # Stop markers
        for s in d.get("stops", []):
            kind = s.get("kind", "")
            placemarks.append(_kml_placemark(
                name=f"[Day {day_num}] {s['name']}",
                lon=s["lon"],
                lat=s["lat"],
                desc=f"<b>{xml_escape(kind)}</b><br/>{xml_escape(s.get('notes',''))}",
                style_id=f"day{day_num}-pin",
            ))

        # Travel leg from prior overnight. Use cached OSRM road geometry if present,
        # otherwise fall back to straight-line corner-to-corner segments through any
        # route_via waypoints.
        drive_from = d.get("drive_from")
        if drive_from and lodging:
            mode = drive_from.get("mode", "drive")
            verb = {"train": "Train", "fly": "Flight"}.get(mode, "Drive")
            via = drive_from.get("route_via") or []
            geom = drive_from.get("route_geometry")
            if geom:
                coords = [(c[0], c[1]) for c in geom]
            else:
                coords = [(drive_from["lon"], drive_from["lat"])]
                coords += [(w["lon"], w["lat"]) for w in via]
                coords.append((lodging["lon"], lodging["lat"]))
            via_label = f" via {', '.join(w['name'] for w in via)}" if via else ""
            stats = ""
            if drive_from.get("distance_m"):
                km = drive_from["distance_m"] / 1000
                mins = drive_from["duration_s"] / 60
                stats = f" — {km:.0f} km, {mins:.0f} min"
            placemarks.append(_kml_line(
                name=f"{verb} — {drive_from['name']} → {lodging['name']}{via_label}{stats}",
                coords=coords,
                style_id=f"day{day_num}-line",
            ))

        folder_xml = f"""
  <Folder>
    <name>Day {day_num} ({date}) — {label}</name>
    <description>{notes}</description>
    {''.join(placemarks)}
  </Folder>"""
        folders.append(folder_xml)

    kml = f"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
<Document>
  <name>{xml_escape(meta['name'])}</name>
  <description>{xml_escape(meta.get('summary',''))}</description>
  {''.join(styles)}
  {''.join(folders)}
</Document>
</kml>
"""
    return kml


def _kml_placemark(name: str, lon: float, lat: float, desc: str, style_id: str) -> str:
    return f"""
    <Placemark>
      <name>{xml_escape(name)}</name>
      <description><![CDATA[{desc}]]></description>
      <styleUrl>#{style_id}</styleUrl>
      <Point><coordinates>{lon},{lat},0</coordinates></Point>
    </Placemark>"""


def _kml_line(name: str, coords: list[tuple[float, float]], style_id: str) -> str:
    coord_str = " ".join(f"{lon},{lat},0" for lon, lat in coords)
    return f"""
    <Placemark>
      <name>{xml_escape(name)}</name>
      <styleUrl>#{style_id}</styleUrl>
      <LineString>
        <tessellate>1</tessellate>
        <coordinates>{coord_str}</coordinates>
      </LineString>
    </Placemark>"""


# ---------- HTML ----------

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{title}</title>
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"
        integrity="sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY="
        crossorigin="" />
  <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"
          integrity="sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo="
          crossorigin=""></script>
  <style>
    html, body {{ margin: 0; padding: 0; height: 100%; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    #app {{ display: grid; grid-template-columns: 360px 1fr; height: 100vh; }}
    #sidebar {{ overflow-y: auto; border-right: 1px solid #ddd; background: #fafafa; }}
    #map {{ height: 100%; }}
    header {{ padding: 16px 18px; border-bottom: 1px solid #eee; background: #fff; position: sticky; top: 0; z-index: 5; }}
    header h1 {{ margin: 0 0 4px 0; font-size: 17px; }}
    header .sub {{ font-size: 12px; color: #666; }}
    .day {{ border-bottom: 1px solid #eee; padding: 10px 14px; cursor: pointer; }}
    .day:hover {{ background: #f0f0f0; }}
    .day.active {{ background: #fffbe6; }}
    .day-head {{ display: flex; align-items: center; gap: 10px; }}
    .swatch {{ width: 14px; height: 14px; border-radius: 50%; flex: 0 0 auto; box-shadow: 0 0 0 1px rgba(0,0,0,0.15); }}
    .day-title {{ font-weight: 600; font-size: 13px; }}
    .day-date {{ font-size: 11px; color: #888; }}
    .day-notes {{ font-size: 12px; color: #444; margin: 6px 0 4px 24px; }}
    .stops {{ margin: 4px 0 0 24px; padding: 0; list-style: none; font-size: 12px; }}
    .stops li {{ padding: 2px 0; color: #333; }}
    .stops .kind {{ color: #888; font-size: 10px; text-transform: uppercase; margin-left: 6px; }}
    .controls {{ padding: 10px 14px; background: #fff; border-bottom: 1px solid #eee; font-size: 12px; }}
    .controls button {{ font-size: 12px; padding: 4px 10px; margin-right: 6px; cursor: pointer; }}
    .leaflet-popup-content {{ font-size: 12px; line-height: 1.4; }}
    .popup-title {{ font-weight: 600; margin-bottom: 4px; }}
    .popup-kind {{ font-size: 10px; color: #888; text-transform: uppercase; }}
    @media (max-width: 720px) {{
      #app {{ grid-template-columns: 1fr; grid-template-rows: 40vh 60vh; }}
    }}
  </style>
</head>
<body>
<div id="app">
  <aside id="sidebar">
    <header>
      <h1>{title}</h1>
      <div class="sub">{date_range} · {summary}</div>
      <div class="sub" style="margin-top:6px;">
        <a href="france_trip.kml" download style="color:#3a86ff;text-decoration:none;">↓ Download KML</a>
        <span style="color:#bbb;"> · </span>
        <span style="color:#888;">import into Google My Maps</span>
      </div>
    </header>
    <div class="controls">
      <button onclick="fitAll()">Fit all</button>
      <button onclick="showAllDays()">Show all days</button>
    </div>
    <div id="days"></div>
  </aside>
  <div id="map"></div>
</div>
<script>
const TRIP = {trip_json};
const DAY_COLORS = {day_colors_json};

const map = L.map('map').setView([43.5, 5.5], 6);
L.tileLayer('https://{{s}}.tile.openstreetmap.org/{{z}}/{{x}}/{{y}}.png', {{
  maxZoom: 19,
  attribution: '&copy; OpenStreetMap contributors'
}}).addTo(map);

const dayLayers = {{}};   // day_num -> L.layerGroup
const allMarkers = [];    // for fit-all

function colorFor(dayNum) {{
  return DAY_COLORS[(dayNum - 1) % DAY_COLORS.length];
}}

function makeIcon(color, label) {{
  return L.divIcon({{
    className: 'trip-marker',
    html: `<div style="
      background:${{color}};
      width:26px;height:26px;border-radius:50%;
      display:flex;align-items:center;justify-content:center;
      color:#fff;font-weight:700;font-size:12px;
      box-shadow:0 1px 3px rgba(0,0,0,0.4);
      border:2px solid #fff;">${{label}}</div>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
  }});
}}

function buildPopup(title, kind, notes, dayNum, date) {{
  return `
    <div class="popup-title">${{title}}</div>
    <div class="popup-kind">Day ${{dayNum}} · ${{date}}${{kind ? ' · ' + kind : ''}}</div>
    <div style="margin-top:6px;">${{notes || ''}}</div>
  `;
}}

TRIP.days.forEach(d => {{
  const color = colorFor(d.day_num).hex;
  const group = L.layerGroup();
  dayLayers[d.day_num] = group;

  // Lodging marker
  if (d.lodging) {{
    const m = L.marker([d.lodging.lat, d.lodging.lon], {{
      icon: makeIcon(color, 'Z' + d.day_num)
    }}).bindPopup(buildPopup(`Sleep — ${{d.lodging.name}}`, 'overnight', '', d.day_num, d.date));
    group.addLayer(m);
    allMarkers.push(m);
  }}

  // Stops
  (d.stops || []).forEach(s => {{
    const m = L.marker([s.lat, s.lon], {{
      icon: makeIcon(color, d.day_num)
    }}).bindPopup(buildPopup(s.name, s.kind || '', s.notes || '', d.day_num, d.date));
    group.addLayer(m);
    allMarkers.push(m);
  }});

  // Travel leg from prior overnight. mode=train renders solid, drive renders dashed.
  // If OSRM road geometry is cached, render that; otherwise fall back to a
  // straight line through optional route_via waypoints.
  if (d.drive_from && d.lodging) {{
    const mode = d.drive_from.mode || 'drive';
    const isTrain = mode === 'train';
    const via = d.drive_from.route_via || [];
    const geom = d.drive_from.route_geometry; // GeoJSON [lon,lat] pairs
    let latlngs;
    let isRealRoute = false;
    if (geom && geom.length) {{
      latlngs = geom.map(c => [c[1], c[0]]);
      isRealRoute = true;
    }} else {{
      latlngs = [[d.drive_from.lat, d.drive_from.lon]];
      via.forEach(w => latlngs.push([w.lat, w.lon]));
      latlngs.push([d.lodging.lat, d.lodging.lon]);
    }}
    const line = L.polyline(latlngs, {{
      color: color,
      weight: isTrain ? 5 : (isRealRoute ? 5 : 4),
      opacity: isTrain ? 0.85 : (isRealRoute ? 0.85 : 0.7),
      dashArray: (isTrain || isRealRoute) ? null : '6, 8'
    }});
    const verb = isTrain ? 'Train' : (mode === 'fly' ? 'Flight' : 'Drive');
    const viaLabel = via.length ? ` via ${{via.map(w => w.name).join(', ')}}` : '';
    let stats = '';
    if (d.drive_from.distance_m) {{
      const km = Math.round(d.drive_from.distance_m / 1000);
      const mins = Math.round(d.drive_from.duration_s / 60);
      const hrs = Math.floor(mins / 60);
      const rem = mins % 60;
      const dur = hrs ? `${{hrs}}h ${{rem}}m` : `${{rem}}m`;
      stats = `<div style="margin-top:4px;color:#444;">${{km}} km · ${{dur}} driving</div>`;
    }}
    line.bindPopup(`<div class="popup-title">${{verb}}: ${{d.drive_from.name}} → ${{d.lodging.name}}${{viaLabel}}</div><div class="popup-kind">Day ${{d.day_num}} · ${{d.date}}</div>${{stats}}`);
    group.addLayer(line);

    // Small via-point markers so the bend is clearly attributable.
    via.forEach(w => {{
      const m = L.circleMarker([w.lat, w.lon], {{
        radius: 5, color: color, fillColor: '#fff', fillOpacity: 1, weight: 2
      }}).bindPopup(`<div class="popup-title">${{w.name}}</div><div class="popup-kind">Day ${{d.day_num}} · waypoint</div>`);
      group.addLayer(m);
    }});
  }}

  group.addTo(map);
}});

function fitAll() {{
  if (!allMarkers.length) return;
  const g = L.featureGroup(allMarkers);
  map.fitBounds(g.getBounds(), {{ padding: [40, 40] }});
}}
fitAll();

function showAllDays() {{
  Object.values(dayLayers).forEach(g => map.addLayer(g));
  document.querySelectorAll('.day').forEach(el => el.classList.remove('active'));
  fitAll();
}}

function showOnlyDay(dayNum) {{
  Object.entries(dayLayers).forEach(([num, g]) => {{
    if (parseInt(num, 10) === dayNum) map.addLayer(g);
    else map.removeLayer(g);
  }});
  document.querySelectorAll('.day').forEach(el => el.classList.remove('active'));
  const el = document.querySelector(`.day[data-day="${{dayNum}}"]`);
  if (el) el.classList.add('active');
  const points = [];
  const d = TRIP.days.find(x => x.day_num === dayNum);
  if (d.lodging) points.push([d.lodging.lat, d.lodging.lon]);
  (d.stops || []).forEach(s => points.push([s.lat, s.lon]));
  if (d.drive_from) points.push([d.drive_from.lat, d.drive_from.lon]);
  if (points.length) {{
    map.fitBounds(L.latLngBounds(points), {{ padding: [50, 50] }});
  }}
}}

// Sidebar render
const daysEl = document.getElementById('days');
TRIP.days.forEach(d => {{
  const color = colorFor(d.day_num).hex;
  const stopsHtml = (d.stops || []).map(s =>
    `<li>${{s.name}}<span class="kind">${{s.kind || ''}}</span></li>`
  ).join('');
  const el = document.createElement('div');
  el.className = 'day';
  el.dataset.day = d.day_num;
  el.innerHTML = `
    <div class="day-head">
      <div class="swatch" style="background:${{color}}"></div>
      <div>
        <div class="day-title">Day ${{d.day_num}} — ${{d.label}}</div>
        <div class="day-date">${{d.date}}${{d.lodging ? ' · sleep: ' + d.lodging.name : ''}}</div>
      </div>
    </div>
    <div class="day-notes">${{d.notes || ''}}</div>
    <ul class="stops">${{stopsHtml}}</ul>
  `;
  el.addEventListener('click', () => showOnlyDay(d.day_num));
  daysEl.appendChild(el);
}});
</script>
</body>
</html>
"""


def build_html(trip: dict) -> str:
    meta = trip["trip"]
    return HTML_TEMPLATE.format(
        title=html.escape(meta["name"]),
        date_range=f"{meta['start_date']} → {meta['end_date']}",
        summary=html.escape(meta.get("summary", "")),
        trip_json=json.dumps(trip, ensure_ascii=False),
        day_colors_json=json.dumps(DAY_COLORS),
    )


# ---------- main ----------

def main() -> None:
    trip = json.loads(TRIP_PATH.read_text(encoding="utf-8"))

    cache: dict[str, dict] = {}
    if CACHE_PATH.exists():
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
    _attach_route_geometry(trip, cache)

    kml = build_kml(trip)
    KML_PATH.write_text(kml, encoding="utf-8")
    print(f"wrote {KML_PATH}  ({len(kml):,} bytes)")

    html_out = build_html(trip)
    HTML_PATH.write_text(html_out, encoding="utf-8")
    print(f"wrote {HTML_PATH} ({len(html_out):,} bytes)")

    n_days = len(trip["days"])
    n_stops = sum(len(d.get("stops", [])) for d in trip["days"])
    n_sleeps = sum(1 for d in trip["days"] if d.get("lodging"))
    n_routes = sum(1 for d in trip["days"] if d.get("drive_from", {}).get("route_geometry"))
    n_legs = sum(1 for d in trip["days"] if d.get("drive_from") and d.get("drive_from", {}).get("mode", "drive") == "drive")
    route_status = f"{n_routes}/{n_legs} drive legs use OSRM road geometry" if n_legs else "no drive legs"
    print(f"trip: {n_days} days, {n_stops} stops, {n_sleeps} overnights — {route_status}")
    if n_routes < n_legs:
        print("       (run `python routes.py` to fetch real road shapes for the rest)")


if __name__ == "__main__":
    main()
