#!/usr/bin/env python3
r"""Generate the README diagrams (light + dark) as diagram-design HTML.

    python3 docs/diagrams/generate.py               # 1. writes docs/diagrams/*.html
    # 2. export each page with the diagram-design skill helper
    #    (traffic, traffic-dark, topology, topology-dark):
    python3 <diagram-design>/scripts/export_svg.py docs/diagrams/traffic.html \
        docs/diagrams/traffic.svg --system-fonts
    python3 docs/diagrams/generate.py --embed-font  # 3. embeds Roboto into the *.svg

GitHub renders README SVGs as <img>, which cannot load web fonts. Callouts use
Roboto, so step 3 fetches a Roboto subset holding exactly the callout glyphs from
Google Fonts and inlines it in each exported SVG as a data URI. The HTML sources
load Roboto through the normal Google Fonts link instead. Re-run all three steps
whenever a callout's wording changes.
"""
import base64
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

EMBED = "--embed-font" in sys.argv[1:]
_args = [a for a in sys.argv[1:] if a != "--embed-font"]
OUT = Path(_args[0]) if _args else Path(__file__).resolve().parent
OUT.mkdir(parents=True, exist_ok=True)
CALLOUT_CHARS = set()

SANS = "'Geist', system-ui, sans-serif"
MONO = "'Geist Mono', ui-monospace, monospace"
CALLOUT = "'Roboto', 'Noto Sans', Arial, sans-serif"

THEMES = {
    "light": dict(
        paper="#f5f5f5", paper2="#ececec", ink="#2d3142", muted="#4f5d75", soft="#5a6580",
        accent="#bf4520", link="#2e5aa8", inkrgb="45,49,66", accrgb="191,69,32",
        mutedrgb="79,93,117", backend="#ffffff",
    ),
    "dark": dict(
        paper="#2d3142", paper2="#393e53", ink="#f5f5f5", muted="#bfc0c0", soft="#949eb2",
        accent="#f08a59", link="#739fdf", inkrgb="245,245,245", accrgb="240,138,89",
        mutedrgb="191,192,192", backend="#393e53",
    ),
}


def mono_w(s, size, track=0.0):
    return len(s) * size * (0.62 + track)


class SVG:
    def __init__(self, t):
        self.t = t
        self.zones, self.arrows, self.labels, self.nodes, self.extra = [], [], [], [], []

    def ink(self, a):
        return f"rgba({self.t['inkrgb']},{a})"

    # ---- zones -------------------------------------------------------------
    def zone(self, x, y, w, h, label, dashed=True):
        t = self.t
        dash = ' stroke-dasharray="4,4"' if dashed else ""
        lw = int((mono_w(label, 7, 0.14) + 12 + 3) // 4 * 4)
        self.zones.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{self.ink(0.02)}" '
            f'stroke="{self.ink(0.20)}" stroke-width="0.8"{dash}/>\n'
            f'<rect x="{x+12}" y="{y+4}" width="{lw}" height="12" rx="2" fill="{t["paper"]}"/>\n'
            f'<text x="{x+12+lw/2:g}" y="{y+13}" fill="{t["soft"]}" font-size="7" font-family="{MONO}" '
            f'text-anchor="middle" letter-spacing="0.14em">{label}</text>'
        )

    # ---- arrows ------------------------------------------------------------
    def arrow(self, d, color="muted", both=False, dashed=False, width=1.2):
        t = self.t
        marker = {"muted": "arrow", "accent": "arrow-accent", "link": "arrow-link"}[color]
        start = f' marker-start="url(#{marker})"' if both else ""
        dash = ' stroke-dasharray="5,4"' if dashed else ""
        self.arrows.append(
            f'<path d="{d}" fill="none" stroke="{t[color]}" stroke-width="{width}"{dash}'
            f'{start} marker-end="url(#{marker})"/>'
        )

    def label(self, cx, y, text, color="soft"):
        """Mask rect top at y (12 tall); text centred at cx."""
        t = self.t
        w = int((mono_w(text, 8, 0.06) + 10 + 3) // 4 * 4)
        self.labels.append(
            f'<rect x="{cx - w/2:g}" y="{y}" width="{w}" height="12" rx="2" fill="{t["paper"]}"/>\n'
            f'<text x="{cx}" y="{y+9}" fill="{t[color]}" font-size="8" font-family="{MONO}" '
            f'text-anchor="middle" letter-spacing="0.06em">{text}</text>'
        )

    # ---- nodes -------------------------------------------------------------
    def treatment(self, kind):
        t = self.t
        return {
            "focal": (f"rgba({t['accrgb']},0.08)", t["accent"], f"rgba({t['accrgb']},0.50)", t["accent"]),
            "backend": (t["backend"], t["ink"], self.ink(0.40), t["ink"]),
            "store": (self.ink(0.05), t["muted"], f"rgba({t['mutedrgb']},0.50)", t["muted"]),
            "external": (self.ink(0.03), self.ink(0.30), self.ink(0.22), t["soft"]),
            "input": (f"rgba({t['mutedrgb']},0.10)", t["soft"], self.ink(0.30), t["soft"]),
        }[kind]

    def node(self, x, y, w, h, kind, tag, name, subs=(), chips=()):
        t = self.t
        fill, stroke, tagstroke, tagtext = self.treatment(kind)
        tw = int((mono_w(tag, 7, 0.08) + 10 + 3) // 4 * 4)
        cx = x + w / 2
        out = [
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{t["paper"]}"/>',
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1"/>',
            f'<rect x="{x+8}" y="{y+6}" width="{tw}" height="12" rx="2" fill="none" stroke="{tagstroke}" stroke-width="0.8"/>',
            f'<text x="{x+8+tw/2:g}" y="{y+15}" fill="{tagtext}" font-size="7" font-family="{MONO}" '
            f'text-anchor="middle" letter-spacing="0.08em">{tag}</text>',
        ]
        if chips:
            ny = y + 40
        else:
            ny = y + (38 if len(subs) <= 1 else 36)
        out.append(
            f'<text x="{cx:g}" y="{ny}" fill="{t["ink"]}" font-size="12" font-weight="600" '
            f'font-family="{SANS}" text-anchor="middle">{name}</text>'
        )
        for i, s in enumerate(subs):
            out.append(
                f'<text x="{cx:g}" y="{ny + 15 + i*13}" fill="{t["muted"]}" font-size="9" '
                f'font-family="{MONO}" text-anchor="middle">{s}</text>'
            )
        cy = y + 64
        for cname, ver in chips:
            out.append(
                f'<rect x="{x+8}" y="{cy}" width="{w-16}" height="24" rx="4" fill="{self.ink(0.05)}" '
                f'stroke="{t["muted"]}" stroke-width="0.8"/>'
            )
            out.append(
                f'<text x="{x+16}" y="{cy+16}" fill="{t["ink"]}" font-size="12" font-family="{SANS}">{cname}</text>'
            )
            out.append(
                f'<text x="{x+w-16}" y="{cy+16}" fill="{t["muted"]}" font-size="9" font-family="{MONO}" '
                f'text-anchor="end">{ver}</text>'
            )
            cy += 32
        self.nodes.append("\n".join(out))

    # ---- callouts ----------------------------------------------------------
    def callout(self, x, y, lines, leader, dot, accent=False):
        t = self.t
        color = t["accent"] if accent else t["ink"]
        lead = f"rgba({t['accrgb']},0.50)" if accent else self.ink(0.40)
        out = [
            f'<path d="{leader}" fill="none" stroke="{lead}" stroke-width="1" stroke-dasharray="4,3"/>',
            f'<circle cx="{dot[0]}" cy="{dot[1]}" r="2" fill="{color}"/>',
        ]
        for i, line in enumerate(lines):
            CALLOUT_CHARS.update(line)
            out.append(
                f'<text x="{x}" y="{y + i*18}" fill="{color}" font-size="13" '
                f'font-family="{CALLOUT}">{line}</text>'
            )
        self.extra.append("\n".join(out))

    def render(self, slug, title, desc, w, h):
        t = self.t
        defs = "\n".join(
            f'<marker id="{mid}" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto-start-reverse">'
            f'<polygon points="0 0, 8 3, 0 6" fill="{t[c]}"/></marker>'
            for mid, c in (("arrow", "muted"), ("arrow-accent", "accent"), ("arrow-link", "link"))
        )
        body = "\n\n".join(
            [
                "<!-- zones -->", *self.zones,
                "<!-- connectors (behind nodes) -->", *self.arrows,
                "<!-- connector labels -->", *self.labels,
                "<!-- nodes -->", *self.nodes,
                "<!-- callouts -->", *self.extra,
            ]
        )
        return (
            f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img" '
            f'aria-labelledby="{slug}-title {slug}-desc">\n'
            f'<title id="{slug}-title">{title}</title>\n<desc id="{slug}-desc">{desc}</desc>\n'
            f"<defs>\n{defs}\n</defs>\n"
            f'<rect width="100%" height="100%" fill="{t["paper"]}"/>\n\n{body}\n</svg>'
        )


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title}</title>
  <link href="https://fonts.googleapis.com/css2?family=Geist:wght@400;500;600&family=Geist+Mono:wght@400;500;600&family=Roboto:wght@400;500&display=swap" rel="stylesheet">
  <style>
    *, *::before, *::after {{ box-sizing: border-box; margin: 0; padding: 0; }}
    :root {{
      --color-paper:  {paper};
      --color-ink:    {ink};
      --color-muted:  {muted};
      --color-accent: {accent};
      --font-sans:    'Geist', system-ui, sans-serif;
      --font-title:   'Roboto', 'Noto Sans', Arial, sans-serif;
      --font-mono:    'Geist Mono', ui-monospace, monospace;
    }}
    body {{
      font-family: var(--font-sans);
      background: var(--color-paper);
      color: var(--color-ink);
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 3rem 2rem;
    }}
    .frame {{ max-width: 1200px; width: 100%; }}
    .diagram-container {{ width: 100%; overflow-x: auto; }}
    .eyebrow {{
      font-family: var(--font-mono);
      font-size: 0.66rem;
      font-weight: 500;
      letter-spacing: 0.18em;
      text-transform: uppercase;
      color: var(--color-muted);
      margin-bottom: 0.5rem;
    }}
    h1 {{
      font-family: var(--font-title);
      font-size: clamp(1.5rem, 2.4vw + 0.75rem, 2rem);
      font-weight: 400;
      letter-spacing: -0.02em;
      line-height: 1.15;
      color: var(--color-ink);
      margin-bottom: 1.5rem;
    }}
    svg {{ width: 100%; min-width: {vbw}px; display: block; }}
    @media print {{
      .diagram-container {{ overflow-x: visible; }}
      svg {{ min-width: 0; }}
    }}
  </style>
</head>
<body>
  <div class="frame">
    <p class="eyebrow">{eyebrow}</p>
    <h1>{title}</h1>
    <div class="diagram-container">
{svg}
    </div>
  </div>
</body>
</html>
"""


# =============================================================================
# Diagram 1 — traffic paths (Architecture)
# =============================================================================
def traffic(t):
    s = SVG(t)
    s.zone(32, 40, 432, 120, "INTERNET")
    s.zone(32, 200, 896, 336, "HOME LAN · 172.16.0.0/16")
    s.zone(256, 232, 656, 288, "K8S CLUSTER")

    # connectors
    s.arrow("M 216,104 H 280", "link")                       # user -> cloudflare
    s.arrow("M 360,136 V 264", "link")                       # cloudflare -> cloudflared (tunnel)
    s.arrow("M 440,302 H 504")                               # cloudflared -> traefik
    s.arrow("M 664,302 H 728")                               # traefik -> services
    s.arrow("M 216,458 H 280", "link")                       # client -> internal-dns
    s.arrow("M 176,420 V 388 Q 176,380 184,380 H 576 Q 584,380 584,372 V 340", "link")  # client -> traefik

    s.label(248, 86, "HTTPS", "link")
    s.label(392, 174, "TUNNEL", "link")
    s.label(472, 284, "HTTP :80")
    s.label(696, 284, "BY HOST")
    s.label(248, 440, "1 DNS :53", "link")
    s.label(472, 362, "2 HTTP(S)", "link")

    # nodes
    s.node(56, 72, 160, 64, "input", "USER", "Internet user", ["*.cocopam.dev"])
    s.node(280, 72, 160, 64, "external", "CDN", "Cloudflare edge", ["Zero Trust tunnel"])
    s.node(280, 264, 160, 76, "backend", "POD", "cloudflared", ["ns edge", "outbound QUIC"])
    s.node(504, 264, 160, 76, "focal", "LB", "Traefik", ["VIP 172.16.200.20", ":80 · :443"])
    s.node(728, 264, 160, 76, "backend", "SVC", "Services", ["IngressRoute Host()", "n8n · harbor · …"])
    s.node(56, 420, 160, 76, "input", "USER", "LAN client", ["172.16.0.0/16", "*.home.internal"])
    s.node(280, 420, 160, 76, "backend", "DNS", "internal-dns", ["VIP 172.16.200.53", "A → 172.16.200.20"])

    s.callout(528, 96, ["cloudflared dials out —", "nothing is port-forwarded at home"],
              "M 520,116 Q 432,136 420,262", (420, 264))
    s.callout(616, 452, ["both VIPs are MetalLB L2,", "announced from soyo only"],
              "M 628,436 Q 640,388 632,344", (632, 342))

    return s, 960, 576


# =============================================================================
# Diagram 2 — hybrid node topology (Deployment)
# =============================================================================
def topology(t):
    s = SVG(t)
    s.zone(32, 40, 608, 400, "HOME LAN · 172.16.0.0/16")
    s.zone(56, 72, 256, 352, "SOYO-2 · 172.16.1.22 · KVM HOST")
    s.zone(696, 40, 232, 400, "NCP KR-1 · 10.0.200.0/24")

    s.arrow("M 616,144 H 720", "accent", both=True)                     # WireGuard
    s.arrow("M 376,184 H 288", "link", both=True)                       # VXLAN soyo <-> worker-1
    s.arrow("M 184,240 V 296")                                          # worker-1 -> NFS
    s.arrow("M 416,272 V 340 Q 416,348 408,348 H 288", "link")          # soyo -> NFS

    s.label(668, 126, "WG UDP:51820", "accent")
    s.label(332, 166, "VXLAN :8472", "link")
    s.label(220, 262, "NFS :2049")
    s.label(352, 330, "NFS :2049", "link")

    s.node(80, 104, 208, 136, "backend", "VM", "k8s-worker-1", ["192.168.121.166 · libvirt"],
           [("postgres · redis", "15 · 7"), ("buildkit amd64", "stable")])
    s.node(80, 296, 208, 104, "store", "HOST", "NFS server", ["/data/nfs/k8s"],
           [("StorageClass nfs-client", "RWX")])
    s.node(376, 104, 240, 168, "focal", "CP", "soyo", ["172.16.1.21 · most workloads"],
           [("control plane", "v1.30.14"), ("traefik · cloudflared", "v3.6.5"), ("harbor registry", "v2.14.3")])
    s.node(720, 104, 184, 136, "backend", "VM", "k8s-ncp-worker", ["192.168.200.2 · wg0"],
           [("cilium agent", "1.18.0"), ("node-exporter", "v1.7.0")])

    s.callout(440, 324, ["single control plane,", "LB announcer and WG hub:", "today's SPOF"],
              "M 512,306 Q 548,300 556,276", (556, 274), accent=True)
    s.callout(720, 300, ["tainted NoSchedule —", "DaemonSets only;", "no NFS, no LB VIPs"],
              "M 812,282 Q 812,262 812,244", (812, 242))

    return s, 960, 480


SPECS = [
    ("traffic", traffic, "How traffic reaches a service",
     "Architecture diagram: internet users reach Traefik through Cloudflare Tunnel and cloudflared, "
     "while LAN clients resolve *.home.internal at the internal-dns VIP and connect to the Traefik VIP; "
     "Traefik routes both to cluster services by host.",
     "Architecture · traffic paths"),
    ("topology", topology, "Where the cluster runs",
     "Deployment diagram of the three-node hybrid cluster: control plane soyo and NFS host soyo-2 with the "
     "k8s-worker-1 VM on the home LAN, and the tainted k8s-ncp-worker on NCP joined over WireGuard.",
     "Deployment · node topology"),
]



def roboto_subset_css(chars):
    """@font-face for a Roboto 400 subset containing `chars`, inlined as woff2."""
    ua = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                        "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"}
    query = urllib.parse.urlencode({"family": "Roboto:wght@400", "text": "".join(sorted(chars))})
    req = urllib.request.Request(f"https://fonts.googleapis.com/css2?{query}", headers=ua)
    css = urllib.request.urlopen(req, timeout=20).read().decode()
    url = re.search(r"url\((https://[^)]+)\)", css).group(1)
    data = urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=20).read()
    b64 = base64.b64encode(data).decode()
    return ("@font-face{font-family:'Roboto';font-style:normal;font-weight:400;"
            f"src:url(data:font/woff2;base64,{b64}) format('woff2');}}")


built = []
for base, fn, title, desc, eyebrow in SPECS:
    for theme in ("light", "dark"):
        t = THEMES[theme]
        slug = base if theme == "light" else f"{base}-dark"
        built.append((slug, t, title, desc, eyebrow, *fn(t)))

if EMBED:
    marker = "<!-- embedded-roboto -->"
    face = f"{marker}<style>{roboto_subset_css(CALLOUT_CHARS)}</style>{marker}"
    for slug, *_ in built:
        path = OUT / f"{slug}.svg"
        svg = re.sub(re.escape(marker) + ".*?" + re.escape(marker), "", path.read_text(), flags=re.S)
        svg = svg.replace("<defs>", "<defs>" + face, 1)
        path.write_text(svg)
        print("embedded Roboto into", path)
else:
    for slug, t, title, desc, eyebrow, svg_obj, w, h in built:
        svg = svg_obj.render(slug, title, desc, w, h)
        html = PAGE.format(title=title, eyebrow=eyebrow, svg=svg, vbw=w, **t)
        (OUT / f"{slug}.html").write_text(html)
        print("wrote", OUT / f"{slug}.html")
