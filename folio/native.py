"""Folio implementations of popular catalogue listings, using fixed public feeds."""

import base64
import json
import re
from datetime import date
from html import unescape
from io import BytesIO
from urllib.parse import urlencode

from defusedxml import ElementTree
from PIL import Image, ImageOps
from pydantic import Field, ValidationError

from . import packages
from .models import Contract, Name, Problem, Source
from .storage import dump

# Stable catalogue IDs keep the thumbnail and its local implementation paired.
ADAPTERS = {
    181200: "weather",
    11023: "month",
    35788: "weather",
    150460: "weather",
    49610: "weather",
    249564: "weather",
    619: "joke",
    11914: "f1",
    18267: "xkcd",
    230540: "xkcd",
    33259: "word",
    79766: "bbc",
    28722: "facts",
    17494: "hacker_news",
}
MODULES = {
    "weather": ("Weather Glance", "weather", 1200),
    "month": ("Simple Calendar", "month", 3600),
    "joke": ("Dad Jokes", "text", 86400),
    "facts": ("Useless Facts", "text", 86400),
    "word": ("Word of the Day", "text", 86400),
    "f1": ("Formula 1 Races", "feed", 3600),
    "bbc": ("BBC World News", "feed", 900),
    "xkcd": ("XKCD", "photos", 3600),
    "hacker_news": ("Hacker News", "feed", 900),
    "home": ("Home Assistant", "feed", 60),
    "upcoming": ("Upcoming Displays", "text", 60),
    "clock": ("Digital Clock", "text", 60),
    "countdown": ("Countdown", "text", 3600),
    "holidays": ("UK Bank Holidays", "feed", 86400),
    "carbon": ("Grid Carbon Intensity", "text", 1800),
}


EXTRAS = {
    "home": "Choose dashboard entities and receive doorbell alerts.",
    "upcoming": "Show the next screen in the display playlist and when it will appear.",
    "clock": "Local time and date in your chosen time zone.",
    "countdown": "Count the days to a date you choose.",
    "holidays": "Upcoming public holidays in your UK region.",
    "carbon": "Live carbon intensity of Great Britain’s electricity grid.",
}


class Location(Contract):
    location: Name
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


def locations(query):
    query = query.strip()
    if not 2 <= len(query) <= 64:
        raise Problem("Enter a town or city name.")
    url = "https://geocoding-api.open-meteo.com/v1/search?" + urlencode(
        {"name": query, "count": 6, "language": "en", "format": "json"}
    )
    result = json.loads(packages.fetch(url))
    return [
        Location(
            location=", ".join(
                v for v in (item["name"], item.get("admin1"), item.get("country")) if v
            )[:64],
            latitude=item["latitude"],
            longitude=item["longitude"],
        ).model_dump()
        for item in result.get("results", [])
    ]


def manifest(key):
    if key not in MODULES:
        raise Problem("This module needs a compatible source.")
    name, renderer, _ = MODULES[key]
    return packages.builtin(renderer, name).model_copy(
        update={"id": "folio.native-" + key.replace("_", "-"), "sources": ["native"]}
    )


def make_source(key, form):
    module = manifest(key)
    config = {"key": key}
    if key == "weather":
        try:
            config.update(
                Location.model_validate(
                    {k: form.get(k) for k in Location.model_fields}
                ).model_dump()
            )
        except ValidationError as exc:
            raise Problem("Choose a location from the search results.") from exc
        config["unit"] = "F" if form.get("unit") == "F" else "C"
        config["period"] = "hourly" if form.get("period") == "hourly" else "daily"
    if key == "month":
        config["week_start"] = 6 if form.get("week_start") == 6 else 0
    if key == "home":
        from .home import configuration

        config.update(configuration(form))
    if key == "clock":
        config["format"] = "12" if form.get("format") == "12" else "24"
    if key == "countdown":
        try:
            config["target"] = date.fromisoformat(form.get("target", "")).isoformat()
        except (ValueError, TypeError) as exc:
            raise Problem("Choose a countdown date.") from exc
    if key == "holidays":
        config["region"] = form.get("region", "england-and-wales")
        if config["region"] not in ("england-and-wales", "scotland", "northern-ireland"):
            raise Problem("Choose a UK region.")
    return Source(
        name=form.get("name") or module.name,
        kind="native",
        interval=MODULES[key][2],
        data=dump(config),
        token=form.get("token", "") if key == "home" else "",
        url=form.get("url", "") if key == "home" else "",
        timezone=form.get("timezone", "UTC"),
    )


def forecast(config):
    hourly = config["period"] == "hourly"
    params = {
        "latitude": config["latitude"],
        "longitude": config["longitude"],
        "current": "temperature_2m,weather_code",
        "timezone": "auto",
        "forecast_days": 7,
        "temperature_unit": "fahrenheit" if config["unit"] == "F" else "celsius",
    }
    if hourly:
        params["hourly"] = "temperature_2m,weather_code"
    else:
        params["daily"] = "temperature_2m_min,temperature_2m_max,weather_code"
    raw = json.loads(packages.fetch("https://api.open-meteo.com/v1/forecast?" + urlencode(params)))
    current = raw["current"]
    times = raw[config["period"]]
    rows = []
    for i, stamp in enumerate(times["time"]):
        if hourly and stamp[:13] < current["time"][:13]:
            continue
        lo = times["temperature_2m" if hourly else "temperature_2m_min"][i]
        hi = lo if hourly else times["temperature_2m_max"][i]
        if lo is None or hi is None:
            continue
        label = stamp[11:16] if hourly else date.fromisoformat(stamp).strftime("%a %d")
        rows.append([label, round(lo), round(hi), times["weather_code"][i]])
        if len(rows) == 7:
            break
    if not rows:
        raise Problem("No forecast available for this location.")
    return {
        "location": config["location"],
        "temperature": round(current["temperature_2m"]),
        "time": current["time"][11:16],
        "unit": config["unit"],
        "rows": rows,
    }


def comic():
    item = json.loads(packages.fetch("https://xkcd.com/info.0.json"))
    url = item["img"]
    if not re.fullmatch(r"https://imgs\.xkcd\.com/comics/[A-Za-z0-9_.-]+\.(?:png|jpg|jpeg)", url):
        raise Problem("This comic is unavailable in a supported image format.")
    with Image.open(BytesIO(packages.fetch(url))) as image:
        if image.width * image.height > 5000000:
            raise Problem("This comic is too large.")
        image.thumbnail((1280, 960))
        out = BytesIO()
        ImageOps.grayscale(image).save(out, "PNG")
    return {"photos": [base64.b64encode(out.getvalue()).decode()]}


def read(source):
    config = json.loads(source.data)
    key = config["key"]
    if key == "month":
        return {"week_start": config["week_start"]}
    if key == "weather":
        return forecast(config)
    if key == "home":
        from .home import dashboard

        return dashboard(source)
    if key == "upcoming":
        return {"text": "Upcoming screen\nConnect this module to a playlist to see what is next."}
    if key == "clock":
        return {"text": config["format"]}
    if key == "countdown":
        return {"text": config["target"]}
    if key == "holidays":
        data = json.loads(packages.fetch("https://www.gov.uk/bank-holidays.json"))
        events = data[config["region"]]["events"]
        today = datetime_today(source)
        return {
            "items": [
                {"title": date.fromisoformat(e["date"]).strftime("%d %b %Y") + "   " + e["title"]}
                for e in events
                if e["date"] >= today
            ][:8]
        }
    if key == "carbon":
        data = json.loads(packages.fetch("https://api.carbonintensity.org.uk/intensity"))
        intensity = data["data"][0]["intensity"]
        value = intensity["actual"]
        kind = "Actual"
        if value is None:
            value = intensity["forecast"]
            kind = "Forecast"
        return {
            "text": str(value),
            "level": intensity["index"].title(),
            "kind": kind,
        }
    if key == "xkcd":
        return comic()
    if key == "joke":
        return {
            "text": json.loads(
                packages.fetch("https://icanhazdadjoke.com/", accept="application/json")
            )["joke"]
        }
    if key == "facts":
        return {
            "text": json.loads(packages.fetch("https://uselessfacts.jsph.pl/api/v2/facts/today"))[
                "text"
            ]
        }
    if key == "f1":
        data = json.loads(packages.fetch("https://api.jolpi.ca/ergast/f1/current.json"))
        races = data["MRData"]["RaceTable"]["Races"]
        today = datetime_today(source)
        future = [r for r in races if r["date"] >= today]
        return {
            "items": [
                {"title": date.fromisoformat(r["date"]).strftime("%d %b") + "   " + r["raceName"]}
                for r in (future or races[-6:])[:8]
            ]
        }
    if key == "hacker_news":
        from .recipes import adapted
        from .recipes import read as read_recipe

        data = read_recipe(adapted("hacker_news").recipe)
        return {"items": data["items"][:9]}
    if key in ("bbc", "word"):
        url = (
            "https://feeds.bbci.co.uk/news/world/rss.xml"
            if key == "bbc"
            else "https://www.merriam-webster.com/wotd/feed/rss2"
        )
        items = ElementTree.fromstring(packages.fetch(url)).findall(".//item")
        if key == "word":
            entry = items[0]
            description = unescape(re.sub(r"<[^>]*>", " ", entry.findtext("description", "")))
            return {"text": entry.findtext("title") + "\n" + " ".join(description.split())[:360]}
        return {"items": [{"title": item.findtext("title")} for item in items[:9]]}
    raise Problem("This module has no local implementation.")


def datetime_today(source):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo(source.timezone)).date().isoformat()
