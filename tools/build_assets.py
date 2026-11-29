"""Build static image assets for the personal site: figure thumbnails, a globe SVG and a
point-cloud forest transect SVG. Run: python build_assets.py <site_dir>"""
import json, math, os, random, sys
from PIL import Image
from shapely.geometry import Polygon, Point
from shapely.validation import make_valid

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = sys.argv[1]
IMG = os.path.join(SITE, "assets", "img")
os.makedirs(IMG, exist_ok=True)

# ---------------------------------------------------------------- thumbnails
def thumb(src, box, out, width=960):
    im = Image.open(os.path.join(HERE, src)).convert("RGB").crop(box)
    h = round(im.height * width / im.width)
    im = im.resize((width, h), Image.LANCZOS)
    im.save(os.path.join(IMG, out), "JPEG", quality=84, optimize=True, progressive=True)
    print(out, im.size, os.path.getsize(os.path.join(IMG, out)))

thumb("natcomms_fig1.png", (150, 380, 880, 735), "feature_global_edges.jpg")
thumb("climatology.png", (18, 627, 818, 1152), "feature_conus_lai.jpg")
thumb("G1_maps.png", (16, 68, 670, 448), "feature_ibis_gpp.jpg")

# ---------------------------------------------------------------- globe
D2R = math.pi / 180
MAD = (43.0731, -89.4012)
SUZ = (31.2989, 120.5853)

def xyz(lat, lon):
    return (math.cos(lat * D2R) * math.cos(lon * D2R), math.cos(lat * D2R) * math.sin(lon * D2R), math.sin(lat * D2R))

def latlon(v):
    n = math.sqrt(sum(c * c for c in v))
    return math.asin(v[2] / n) / D2R, math.atan2(v[1], v[0]) / D2R

a, b = xyz(*MAD), xyz(*SUZ)
LAT0, LON0 = latlon(tuple(p + q for p, q in zip(a, b)))
print("globe centre", round(LAT0, 2), round(LON0, 2))

def aeqd(lat, lon):
    """Azimuthal equidistant about the centre: returns (x, y) in degrees of arc, y up."""
    p, l = lat * D2R, (lon - LON0) * D2R
    p0 = LAT0 * D2R
    cosc = math.sin(p0) * math.sin(p) + math.cos(p0) * math.cos(p) * math.cos(l)
    c = math.acos(max(-1, min(1, cosc)))
    if c < 1e-9:
        return 0.0, 0.0
    k = c / math.sin(c) if math.sin(c) > 1e-9 else 0.0
    x = k * math.cos(p) * math.sin(l)
    y = k * (math.cos(p0) * math.sin(p) - math.sin(p0) * math.cos(p) * math.cos(l))
    return x / D2R, y / D2R

R = 190.0          # globe radius in SVG units
CX = CY = 200.0
HORIZON = 89.0

def to_svg(x, y):
    """AEQD degrees -> orthographic SVG coordinates."""
    c = math.hypot(x, y)
    if c < 1e-9:
        return CX, CY
    s = math.sin(c * D2R) / c
    return CX + R * x * s, CY - R * y * s

def densify(pts, step=2.0):
    out = []
    for (la1, lo1), (la2, lo2) in zip(pts, pts[1:]):
        if abs(lo2 - lo1) > 180:
            out.append((la1, lo1))
            continue
        n = max(1, int(max(abs(la2 - la1), abs(lo2 - lo1)) / step))
        for i in range(n):
            t = i / n
            out.append((la1 + (la2 - la1) * t, lo1 + (lo2 - lo1) * t))
    out.append(pts[-1])
    return out

topo = json.load(open(os.path.join(HERE, "land-110m.json")))
sx, sy = topo["transform"]["scale"]
tx, ty = topo["transform"]["translate"]
arcs = []
for arc in topo["arcs"]:
    x = y = 0
    pts = []
    for dx, dy in arc:
        x += dx; y += dy
        pts.append((y * sy + ty, x * sx + tx))   # (lat, lon)
    arcs.append(pts)

def ring(idx):
    pts = []
    for i in idx:
        seg = arcs[i] if i >= 0 else arcs[~i][::-1]
        pts.extend(seg if not pts else seg[1:])
    return pts

disc = Point(0, 0).buffer(HORIZON, 180)

def path_of(geom):
    d = []
    polys = [geom] if geom.geom_type == "Polygon" else [g for g in getattr(geom, "geoms", []) if g.geom_type == "Polygon"]
    for p in polys:
        if p.area < 1.5:
            continue
        for r in [p.exterior] + list(p.interiors):
            pts = [to_svg(x, y) for x, y in r.coords]
            d.append("M" + "L".join("%.1f %.1f" % q for q in pts) + "Z")
    return "".join(d)

land = []
for g in topo["objects"]["land"]["geometries"]:
    for poly in g["arcs"]:
        ll = densify(ring(poly[0]))
        xy = [aeqd(la, lo) for la, lo in ll]
        if min(math.hypot(x, y) for x, y in xy) > HORIZON:
            continue
        if max(math.hypot(x, y) for x, y in xy) > 165:      # wraps the antipode; cannot be drawn safely
            continue
        geom = make_valid(Polygon(xy)).intersection(disc)
        if not geom.is_empty:
            land.append(path_of(geom))
land_d = "".join(land)

def line(pts):
    """Polyline of (lat, lon) clipped at the horizon -> path data."""
    d, pen = [], False
    for la, lo in pts:
        x, y = aeqd(la, lo)
        if math.hypot(x, y) > HORIZON:
            pen = False
            continue
        px, py = to_svg(x, y)
        d.append(("L" if pen else "M") + "%.1f %.1f" % (px, py))
        pen = True
    return "".join(d)

grat = []
for lon in range(-180, 180, 30):
    grat.append(line([(la, lon) for la in range(-80, 81, 2)]))
for lat in range(-60, 90, 30):
    grat.append(line([(lat, lo) for lo in range(-180, 181, 2)]))
grat_d = "".join(grat)

# great-circle route
om = math.acos(sum(p * q for p, q in zip(a, b)))
route = []
for i in range(61):
    t = i / 60
    v = tuple((math.sin((1 - t) * om) * p + math.sin(t * om) * q) / math.sin(om) for p, q in zip(a, b))
    route.append(latlon(v))
route_d = line(route)
km = om * 6371.0
print("great-circle distance km", round(km))
mx, my = to_svg(*aeqd(*MAD))
sxx, syy = to_svg(*aeqd(*SUZ))
print("madison", mx, my, "suzhou", sxx, syy)

globe = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400" role="img" aria-label="Globe showing the great-circle route between Madison, Wisconsin and Suzhou, China">
<defs><radialGradient id="g-sea" cx="38%" cy="32%" r="75%"><stop offset="0" class="sea-hi"/><stop offset="1" class="sea-lo"/></radialGradient></defs>
<circle class="globe-sea" cx="200" cy="200" r="190" fill="url(#g-sea)"/>
<path class="globe-grat" d="{grat_d}"/>
<path class="globe-land" d="{land_d}"/>
<circle class="globe-rim" cx="200" cy="200" r="190"/>
<path class="globe-route" d="{route_d}"/>
<circle class="globe-pin globe-pin--home" cx="{sxx:.1f}" cy="{syy:.1f}" r="6"/>
<circle class="globe-pin globe-pin--now" cx="{mx:.1f}" cy="{my:.1f}" r="6"/>
<g class="globe-label"><text x="{mx - 12:.1f}" y="{my + 5:.1f}" text-anchor="end">Madison</text><text x="{sxx + 12:.1f}" y="{syy + 5:.1f}">Suzhou</text></g>
</svg>
'''
open(os.path.join(HERE, "globe.svg"), "w", encoding="utf-8").write(globe)
print("globe.svg bytes", len(globe))

# ---------------------------------------------------------------- point-cloud transect
random.seed(7)
W, H = 1400, 230
GROUND = 205

def ground(x):
    return GROUND - 7 * math.sin(x / 260.0) - 4 * math.sin(x / 90.0 + 1.3)

RAMP = ["#8f7a45", "#7c9a3f", "#4f9a55", "#2f8a63", "#1f766a", "#1d5f6e"]
bins = [[] for _ in RAMP]

def put(x, y, top=170.0):
    h = ground(x) - y
    k = min(len(RAMP) - 1, max(0, int(h / top * len(RAMP))))
    bins[k].append((x, y))

# ground returns
x = 0.0
while x < W:
    put(x, ground(x) + random.gauss(0, 1.2))
    x += random.uniform(2.0, 5.5)

def tree(x0, h, cw, conifer, n):
    g = ground(x0)
    for i in range(int(h * 0.45 / 4)):                      # stem
        put(x0 + random.gauss(0, 0.8), g - i * 4 - random.uniform(0, 3))
    base = h * (0.30 if conifer else 0.45)
    for _ in range(n):
        t = random.random() ** 0.8                           # 0 = crown base, 1 = top
        y = base + (h - base) * t
        half = cw * (1 - t) ** 0.85 if conifer else cw * math.sqrt(max(0.0, 1 - (2 * t - 1) ** 2 * 0.92))
        u = random.uniform(-1, 1)
        u = math.copysign(abs(u) ** 0.6, u)                  # more returns on the crown surface
        put(x0 + u * half, g - y + random.gauss(0, 1.5))

EDGE = 900.0
x = -10.0
while x < EDGE:
    depth = (EDGE - x) / EDGE                                # 1 deep interior, 0 at the edge
    h = random.gauss(118 + 52 * depth ** 0.6, 13)
    conifer = random.random() < 0.45
    cw = random.uniform(13, 19) if conifer else random.uniform(19, 27)
    tree(x, h, cw, conifer, int(h * 0.55))
    x += random.uniform(19, 32) * (1.0 + 0.5 * (1 - depth) ** 3)
for xs, hs in [(940, 62), (968, 38), (1010, 26), (1092, 84), (1215, 30), (1300, 58)]:   # edge shrubs, isolated trees
    tree(xs, hs, hs * 0.26 + 6, False, int(hs * 0.55))
for _ in range(240):                                         # low vegetation in the open
    xs = random.uniform(EDGE, W)
    put(xs, ground(xs) - abs(random.gauss(0, 5)))

paths = []
total = 0
for col, pts in zip(RAMP, bins):
    total += len(pts)
    d = "".join("M%.0f %.0fh0" % (px, py) for px, py in pts)
    paths.append(f'<path d="{d}" stroke="{col}"/>')
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMax slice">'
       f'<g fill="none" stroke-width="3.3" stroke-linecap="round" opacity=".88">{"".join(paths)}</g></svg>\n')
open(os.path.join(IMG, "transect.svg"), "w", encoding="utf-8").write(svg)
print("transect points", total, "bytes", len(svg))

# ---------------------------------------------------------------- favicon
fav = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#2f6b54"/><path d="M32 11 17 34h8l-8 12h30l-8-12h8z" fill="#fbfaf6"/><rect x="29" y="46" width="6" height="8" rx="1.5" fill="#fbfaf6"/></svg>
'''
open(os.path.join(IMG, "favicon.svg"), "w", encoding="utf-8").write(fav)
