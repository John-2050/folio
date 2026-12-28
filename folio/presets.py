import base64
from datetime import datetime
from functools import lru_cache
from io import BytesIO
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from . import packages, sources
from .models import Layout
from .render import render

PRESETS = {
    "month": [("Simple Calendar", {"overflow": "shrink"})],
    "weather": [("Weather Glance", {"mode": "dither", "overflow": "shrink"})],
    "calendar": [
        ("Upcoming week", {"view": "upcoming", "overflow": "shrink"}),
        (
            "Original Terminus",
            {"view": "classic", "padding": 0, "mode": "dither", "overflow": "shrink"},
        ),
        ("Day planner", {"view": "day"}),
        ("Week at a glance", {"view": "week", "overflow": "shrink"}),
    ],
    "usage": [
        ("Usage overview", {}),
        ("Compact usage", {"padding": 30, "font": "Mono", "scale": 85}),
    ],
    "photos": [
        ("Full bleed", {"padding": 0, "mode": "dither"}),
        ("Framed photo", {"padding": 24, "border": "double", "mode": "dither"}),
    ],
    "feed": [
        ("Headlines", {"overflow": "shrink"}),
        ("Large type", {"scale": 125, "overflow": "shrink"}),
    ],
    "text": [("Notice", {"font": "Serif", "scale": 125, "border": "line"})],
    "values": [("Key figures", {"font": "Mono", "scale": 115})],
}


def layouts(key, renderer, width=800, height=480, module_id=""):
    choices = PRESETS[renderer]
    if module_id.startswith("folio.native-"):
        from .native import MODULES

        name = MODULES[module_id.removeprefix("folio.native-").replace("-", "_")][0]
        choices = [(name, choices[0][1])]
    return [
        Layout.model_validate(
            {
                "name": name,
                "width": width,
                "height": height,
                "modules": [{"extension": key, "x": 0, "y": 0, "w": width, "h": height, **options}],
            }
        )
        for name, options in choices
    ]


@lru_cache(maxsize=1)
def gallery_images():
    """Render independent, labelled examples. No household data is queried."""
    stamp = datetime(2026, 6, 1, 12, tzinfo=ZoneInfo("UTC")).timestamp()
    feed = {
        "items": [
            {"title": text}
            for text in (
                "New cycling route opens along the river",
                "Community library extends weekend hours",
                "A clear view of the night sky",
                "Local gardens welcome summer visitors",
            )
        ]
    }
    data = sources.sample(ZoneInfo("UTC"))
    for event in data["events"]:
        for k in ("start", "end"):
            event[k] = "2026-06-01" + event[k][10:]
    image = Image.new("L", (800, 480), 240)
    draw = ImageDraw.Draw(image)
    draw.ellipse((515, 50, 660, 195), fill=110)
    draw.polygon([(0, 420), (280, 90), (610, 420)], fill=60)
    draw.polygon([(150, 480), (555, 190), (800, 400), (800, 480)], fill=10)
    buf = BytesIO()
    image.save(buf, "PNG")
    examples = {
        "calendar": data,
        "usage": data,
        "feed": feed,
        "values": {"count": 128},
        "text": {"text": "Dinner at seven.\nBring a coat."},
        "photos": {"photos": [base64.b64encode(buf.getvalue()).decode()]},
    }
    from . import home, native

    examples.update(
        {
            "home": home.example(),
            "upcoming": {"text": "NEXT DISPLAY\nCalendar\nIN ABOUT 5 MIN"},
            "clock": {"text": "24"},
            "countdown": {"text": "2026-06-20"},
            "carbon": {"text": "85", "level": "Low", "kind": "Forecast"},
            "holidays": {
                "items": [
                    {"title": item}
                    for item in (
                        "31 Aug   Summer bank holiday",
                        "25 Dec   Christmas Day",
                        "28 Dec   Boxing Day",
                        "01 Jan   New Year’s Day",
                    )
                ]
            },
        }
    )
    result = {}
    modules = [(m.renderer, m) for m in packages.GALLERY] + [
        (key, native.manifest(key)) for key in native.EXTRAS
    ]
    for example, m in modules:
        key = "a" * 32
        layout = layouts(key, m.renderer)[0]
        if m.renderer == "calendar":
            layout.modules[0].view = "classic"
            layout.modules[0].padding = 0
        elif m.renderer == "feed":
            layout.modules[0].scale = 130
        ext = {
            "name": m.name,
            "manifest": m.model_dump(),
            "settings": m.settings,
            "data": examples[example],
            "timezone": "UTC",
            "width": 800,
            "height": 480,
        }
        raw, _ = render(layout, {key: ext}, stamp)
        preview = Image.open(BytesIO(raw)).convert("L")
        preview.thumbnail((400, 240))
        output = BytesIO()
        preview.save(output, "PNG")
        result[example] = base64.b64encode(output.getvalue()).decode()
    return result
