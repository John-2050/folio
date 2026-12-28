import base64
import calendar
import textwrap
from datetime import date, datetime, timedelta
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont, ImageOps

from .models import Layout, Manifest, Module, Problem
from .sources import validate


@lru_cache(maxsize=80)
def font(family, size):
    filename = "SansMono" if family == "Mono" else family
    return ImageFont.truetype(str(Path(__file__).parent / "fonts" / f"DejaVu{filename}.ttf"), size)


def png(image):
    output = BytesIO()
    image.save(output, "PNG", compress_level=6)
    return output.getvalue()


def local_time(value, zone):
    if len(value) == 10:
        return date.fromisoformat(value)
    dt = datetime.fromisoformat(value)
    return dt.astimezone(zone) if dt.tzinfo else dt.replace(tzinfo=zone)


def events(data, zone, day):
    timed = []
    all_day = []
    for event in data["events"]:
        try:
            start = local_time(event["start"], zone)
            end = local_time(event["end"], zone)
            if type(start) != type(end) or end <= start:
                raise ValueError
        except (TypeError, KeyError, ValueError, OverflowError) as exc:
            raise Problem(
                "Calendar events require ISO start and end dates or times. Check the event mapping."
            ) from exc
        if isinstance(start, datetime):
            if start.date() <= day <= end.date():
                a = start.hour * 60 + start.minute if start.date() == day else 0
                b = end.hour * 60 + end.minute if end.date() == day else 1440
                if a < b:
                    timed.append((a, b, event["title"]))
        elif start <= day < end:
            all_day.append(event["title"])
    return all_day, sorted(timed)


def clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


class Panel:
    def __init__(self, m: Module):
        self.m = m
        self.ink = m.foreground
        self.paper = m.background
        self.im = Image.new("L", (m.w, m.h), self.paper)
        self.draw = ImageDraw.Draw(self.im)
        self.p = m.padding
        self.w = m.w - self.p * 2
        self.h = m.h - self.p * 2
        self.warnings = []
        self.blocked = False
        self.scale = m.scale / 100
        self.y = 0

    def warn(self, message):
        if message not in self.warnings:
            self.warnings.append(message)

    def label(self, text, x, y, width, size, bold=False, center=False):
        text = " ".join(str(text).split())
        if len(text) > 512:
            self.warn("Text exceeds 512 characters. Shorten the source value.")
            text = text[:512]
        family = "Sans-Bold" if bold and self.m.font == "Sans" else self.m.font
        size = max(10, round(size * self.scale))
        f = font(family, size)
        if self.m.overflow == "shrink":
            while size > 10 and f.getlength(text) > width:
                size -= 1
                f = font(family, size)
        if width < 10 or y < 0 or y + size + 4 > self.h:
            self.warn(
                "Text exceeds the panel height or width. Increase its size or reduce padding."
            )
            return
        if f.getlength(text) > width:
            self.warn("Text shortened. Widen the module or reduce font scale.")
            left, right = 0, len(text)
            while left < right:
                mid = (left + right + 1) // 2
                if f.getlength(text[:mid] + "…") <= width:
                    left = mid
                else:
                    right = mid - 1
            text = text[:left] + "…"
        if center:
            x += (width - f.getlength(text)) / 2
        self.draw.text((self.p + x, self.p + y), text, font=f, fill=self.ink, anchor="lt")

    def line(self, x, y, right, bottom, weight=1):
        self.draw.line(
            (self.p + x, self.p + y, self.p + right, self.p + bottom), fill=self.ink, width=weight
        )

    def heading(self, title):
        self.label(title, 0, 0, self.w, 25, True)
        self.y = round(35 * self.scale) + 6
        self.line(0, self.y, self.w, self.y, 2)
        self.y += 12

    def calendar(self, data, day, zone):
        if self.m.view == "classic":
            self.classic(data, day, zone)
            return
        if self.m.view == "upcoming":
            self.upcoming(data, day, zone)
            return
        self.heading(
            day.strftime("%A, %d %B") if self.m.view != "week" else day.strftime("Week of %d %B")
        )
        if self.m.view == "week":
            day -= timedelta(days=day.weekday())
            row = (self.h - self.y) // 7
            for index in range(7):
                current = day + timedelta(days=index)
                all_day, timed = events(data, zone, current)
                labels = all_day + [f"{clock(a)} {t}" for a, b, t in timed]
                self.label(current.strftime("%a %d"), 0, self.y, 88, 15, True)
                if labels:
                    self.label(" · ".join(labels), 96, self.y, self.w - 96, 15)
                self.y += row
                if index < 6:
                    self.line(0, self.y - 7, self.w, self.y - 7)
            return
        all_day, timed = events(data, zone, day)
        for title in all_day:
            self.label("All day", 0, self.y, 74, 14, True)
            self.label(title, 82, self.y, self.w - 82, 16)
            self.y += round(24 * self.scale)
        if self.m.view == "agenda":
            for a, b, title in timed:
                self.label(f"{clock(a)} – {clock(b)}", 0, self.y, 125, 14)
                self.label(title, 130, self.y, self.w - 130, 17, True)
                self.y += round(34 * self.scale)
            if not timed and not all_day:
                self.label("No events today", 0, self.y, self.w, 18)
            return
        start, end = self.m.start * 60, self.m.end * 60
        height = self.h - self.y - 14
        if height < 80:
            self.warn("Too little room for the calendar. Increase height.")
            return

        def pos(minute):
            return self.y + round((minute - start) * height / (end - start))

        step = max(1, round(23 * self.scale * (self.m.end - self.m.start) / height))
        gutter = round(64 * self.scale)
        for hour in range(self.m.start, self.m.end + 1, step):
            y = pos(hour * 60)
            self.label(clock(hour * 60), 0, y - 6, gutter - 5, 13)
            self.line(gutter, y, self.w, y)
        if (self.m.end - self.m.start) % step:
            self.label(clock(end), 0, pos(end) - 6, gutter - 5, 13)
            self.line(gutter, pos(end), self.w, pos(end))
        visible = [(max(a, start), min(b, end), t) for a, b, t in timed if a < end and b > start]
        if any(a < start or b > end for a, b, _ in timed):
            self.warn("Events outside the visible hours. Expand the time range to include them.")
        lanes = []
        placed = []
        for a, b, title in visible:
            lane = next((i for i, until in enumerate(lanes) if until <= a), len(lanes))
            if lane == len(lanes):
                lanes.append(b)
            else:
                lanes[lane] = b
            placed.append((a, b, title, lane))
        width = (self.w - gutter) // max(1, len(lanes))
        for a, b, title, lane in placed:
            x = gutter + lane * width
            top, bottom = pos(a), pos(b)
            if width < 36 or bottom - top < 14:
                self.warn("Short or simultaneous events need more space. Try agenda view.")
                continue
            self.draw.rectangle(
                (self.p + x, self.p + top + 1, self.p + x + width, self.p + bottom - 1),
                fill=self.paper,
            )
            self.line(x + 2, top + 1, x + 2, bottom - 1, 5)
            size = min(17, max(10, int((bottom - top - 6) / self.scale)))
            self.label(
                title,
                x + 11,
                top + max(1, (bottom - top - round(size * self.scale)) // 2 - 1),
                width - 16,
                size,
                True,
            )

    def classic(self, data, day, zone):
        """Native rendition of the former Terminus day planner."""
        all_day, timed = events(data, zone, day)
        weekday = day.strftime("%A").upper()
        self.label(weekday, 14, 17, self.w - 14, 18, True)
        x = round(font("Sans-Bold", round(18 * self.scale)).getlength(weekday)) + 28
        self.label(str(day.day), x, 7, 65, 35, True)
        self.label(day.strftime("%B %Y"), x + 65, 18, self.w - x - 65, 16, True)
        self.line(0, 51, self.w, 51, 3)
        self.label("ALL-DAY", 3, 64, 62, 11, True)
        self.line(0, 85, self.w, 85)
        if all_day:
            width = (self.w - 68) // len(all_day)
            for i, title in enumerate(all_day):
                left = 68 + i * width
                self.draw.rectangle(
                    (self.p + left, self.p + 57, self.p + left + width - 6, self.p + 80), fill=221
                )
                self.line(left + 2, 57, left + 2, 80, 5)
                self.label(title, left + 10, 62, width - 19, 14, True)
        start, end = self.m.start * 60, self.m.end * 60
        height = self.h - 105
        if height < 80 or self.w < 180:
            self.warn("Increase the calendar size to fit the timeline.")
            return

        def position(minutes):
            return 94 + round((minutes - start) * height / (end - start))

        def hour_label(hour):
            return f"{hour % 12 or 12} {'AM' if hour < 12 or hour == 24 else 'PM'}"

        self.line(66, 86, 66, self.h)
        for hour in range(self.m.start, self.m.end + 1):
            y = position(hour * 60)
            self.label(hour_label(hour), 4, y - 5, 58, 11, True)
            self.line(66, y, self.w, y)
        visible = [
            (max(a, start), min(b, end), title) for a, b, title in timed if b > start and a < end
        ]
        if len(visible) < len(timed):
            self.warn("Events outside the visible hours. Expand the time range.")
        lanes = []
        blocks = []
        for a, b, title in visible:
            lane = next((i for i, until in enumerate(lanes) if until <= a), len(lanes))
            if lane == len(lanes):
                lanes.append(b)
            else:
                lanes[lane] = b
            blocks.append((a, b, title, lane))
        width = (self.w - 76) // max(1, len(lanes))
        for a, b, title, lane in blocks:
            top, bottom = position(a), position(b)
            left = 76 + lane * width
            if bottom - top < 16:
                self.warn("Short events need more room. Try agenda view.")
                continue
            self.draw.rectangle(
                (self.p + left, self.p + top, self.p + left + width - 12, self.p + bottom - 1),
                fill=215,
            )
            self.line(left + 3, top, left + 3, bottom - 1, 6)
            self.label(title, left + 14, top + 3, width - 30, 14, True)
            if bottom - top >= 32:
                times = " – ".join(
                    f"{t // 60 % 12 or 12}:{t % 60:02d} {'AM' if t < 720 else 'PM'}" for t in (a, b)
                )
                self.label(times, left + 14, top + 19, width - 30, 11)

    def upcoming(self, data, day, zone):
        self.heading("Upcoming  ·  " + day.strftime("%d %B"))
        upcoming = []
        for i in range(7):
            current = day + timedelta(days=i)
            all_day, timed = events(data, zone, current)
            upcoming.extend((current, "All day", title) for title in all_day)
            upcoming.extend((current, clock(a) + " – " + clock(b), title) for a, b, title in timed)
        if not upcoming:
            self.label("No events in the next seven days", 0, self.y, self.w, 18)
            return
        row = max(30, min(54, (self.h - self.y) // len(upcoming)))
        for index, (event_date, when, title) in enumerate(upcoming):
            if self.y + row > self.h:
                self.warn("More events than fit. Reduce the font size or use a larger panel.")
                break
            if index:
                self.line(0, self.y, self.w, self.y)
            y = self.y + max(5, (row - 20) // 2)
            self.label(event_date.strftime("%a %d"), 0, y, 85, 17, True)
            self.label(when, 93, y, 125, 15)
            self.label(title, 225, y, self.w - 225, 18, True)
            self.y += row

    def usage(self, data, settings):
        if data.get("api_usage") is True:
            self.label(f"{data['used']:,}", 0, self.y + 20, self.w, 40, True, True)
            self.label("tokens today", 0, self.y + 72, self.w, 18, False, True)
            self.y += 125
            for key in ("input", "output", "requests"):
                self.label(key.title(), 0, self.y, self.w // 2, 17)
                self.label(f"{data[key]:,}", self.w // 2, self.y, self.w // 2, 17, True)
                self.y += 32
            return
        used, limit = data["used"], data["limit"]
        percent = used / limit * 100
        radius = min(self.w // 2 - 4, (self.h - self.y - 112) // 2)
        if radius < 40:
            self.warn("Usage chart needs more space.")
            return
        cx = self.p + self.w // 2
        cy = self.p + self.y + radius + 4
        bounds = (cx - radius, cy - radius, cx + radius, cy + radius)
        self.draw.ellipse(bounds, outline=self.ink, width=2)
        self.draw.arc(
            bounds, -90, -90 + min(360, percent * 3.6), fill=self.ink, width=max(8, radius // 7)
        )
        self.label(f"{percent:.0f}%", 0, cy - self.p - 25, self.w, 35, True, True)
        self.label(settings.get("unit", "of limit"), 0, cy - self.p + 15, self.w, 15, False, True)
        self.y += 2 * radius + 25
        for label, value in (("Used", used), ("Limit", limit), ("Remaining", max(0, limit - used))):
            self.label(label, 0, self.y, int(self.w * 0.45), 16)
            self.label(
                f"{value:,.2f}".rstrip("0").rstrip(".")
                if isinstance(value, float)
                else f"{value:,}",
                int(self.w * 0.48),
                self.y,
                int(self.w * 0.52),
                17,
                True,
            )
            self.y += round(30 * self.scale)

    def month(self, data, day):
        grid = calendar.Calendar(data["week_start"])
        weeks = grid.monthdayscalendar(day.year, day.month)
        cw = self.w / 7
        ch = self.h / (len(weeks) + 2)
        self.label(
            day.strftime("%B %Y"),
            0,
            0,
            self.w,
            max(10, round(min(ch * 0.64, self.w / 12))),
            True,
            True,
        )
        for col, weekday in enumerate(grid.iterweekdays()):
            self.label(
                calendar.day_abbr[weekday],
                col * cw,
                ch,
                cw,
                max(10, round(min(cw * 0.26, ch * 0.33))),
                True,
                True,
            )
        for row, week in enumerate(weeks):
            for col, value in enumerate(week):
                if not value:
                    continue
                x = self.p + (col + 0.5) * cw
                y = self.p + (row + 2.5) * ch
                size = max(10, round(min(ch * 0.55, cw * 0.53) * self.scale))
                if value == day.day:
                    radius = min(cw, ch) * 0.45
                    self.draw.ellipse(
                        (x - radius, y - radius, x + radius, y + radius), fill=self.ink
                    )
                self.draw.text(
                    (x, y),
                    str(value),
                    font=font("Sans-Bold" if value == day.day else self.m.font, size),
                    fill=self.paper if value == day.day else self.ink,
                    anchor="mm",
                )

    def weather(self, data):
        self.label(data["location"], 0, 0, self.w, round(min(self.w / 18, self.h / 10)), True)
        self.label(data["time"], 0, self.h * 0.11, self.w, round(min(self.w / 25, self.h / 14)))
        self.label(
            str(data["temperature"]) + "°" + data["unit"],
            0,
            self.h * 0.21,
            self.w,
            round(min(self.w / 9, self.h / 5)),
            True,
        )
        rows = data["rows"]
        lo = min(r[1] for r in rows)
        hi = max(r[2] for r in rows)
        col = self.w / len(rows)
        span = max(1, hi - lo)
        for i, (label, low, high, code) in enumerate(rows):
            x = self.p + (i + 0.5) * col
            self.label(
                label, i * col, self.h * 0.46, col, round(min(col / 4, self.h / 22)), True, True
            )
            top = self.p + self.h * (0.57 + 0.22 * (hi - high) / span)
            bottom = self.p + self.h * (0.68 + 0.22 * (hi - low) / span)
            radius = min(col * 0.16, (bottom - top) / 2)
            self.draw.rounded_rectangle(
                (x - col * 0.24, top, x + col * 0.24, bottom),
                radius=radius,
                fill=self.ink if code >= 51 else self.paper,
                outline=self.ink,
                width=2,
            )
            size = max(10, round(min(col * 0.23, self.h * 0.055)))
            fg = self.paper if code >= 51 else self.ink
            self.draw.text(
                (x, (top + bottom) / 2),
                str(high) + "°" if low == high else str(high) + "°\n" + str(low) + "°",
                fill=fg,
                font=font("Sans-Bold", size),
                anchor="mm",
                align="center",
                spacing=2,
            )
            condition = (
                "Clear"
                if code == 0
                else "Cloud"
                if code < 45
                else "Fog"
                if code < 51
                else "Snow"
                if 71 <= code <= 77 or code in (85, 86)
                else "Rain"
                if code < 95
                else "Storm"
            )
            self.label(
                condition,
                i * col,
                self.h * 0.93,
                col,
                round(min(col * 0.2, self.h / 25)),
                False,
                True,
            )

    def readout(self, title, value, caption):
        self.label(title, 0, 0, self.w, round(min(self.w / 15, self.h / 9)), True, True)
        self.label(
            value, 0, self.h * 0.29, self.w, round(min(self.w / 4.8, self.h * 0.34)), True, True
        )
        self.label(
            caption, 0, self.h * 0.79, self.w, round(min(self.w / 22, self.h / 11)), False, True
        )

    def home_dashboard(self, items, name):
        cols = 2 if self.w >= 320 and len(items) > 1 else 1
        rows = max(1, (len(items) + cols - 1) // cols)
        gap = max(4, min(self.w, self.h) // 36)
        header = min(self.h * 0.19, self.w * 0.09)
        cw = (self.w - gap * (cols - 1)) / cols
        ch = (self.h - header - gap * rows) / rows
        self.label(name, 0, 0, self.w, round(min(header * 0.59, self.w / 17)), True)
        for i, item in enumerate(items):
            x = (i % cols) * (cw + gap)
            y = header + (i // cols) * (ch + gap)
            inset = min(cw * 0.07, ch * 0.1)
            self.draw.rounded_rectangle(
                (self.p + x, self.p + y, self.p + x + cw, self.p + y + ch),
                radius=min(ch * 0.12, 14),
                outline=self.ink,
                width=2,
            )
            title = item.get("label", item["title"])
            value = item.get("value", "")
            self.label(
                title, x + inset, y + ch * 0.17, cw - inset * 2, round(min(ch * 0.17, cw * 0.068))
            )
            self.label(
                value,
                x + inset,
                y + ch * 0.48,
                cw - inset * 2,
                round(min(ch * 0.31, cw * 0.12)),
                True,
            )

    def render(self, ext, moment):
        day = moment.date()
        m = self.m
        manifest = Manifest.model_validate(ext["manifest"])
        settings = ext["settings"]
        if manifest.sizes and not any(
            s.width == ext["width"] and s.height == ext["height"] for s in manifest.sizes
        ):
            self.blocked = True
            self.warn("This extension does not support the display size.")
        if abs(self.ink - self.paper) < 120 or (
            m.mode == "mono" and (self.ink < 128) == (self.paper < 128)
        ):
            self.warn("Low contrast. Choose a darker foreground or lighter background.")
        if self.w < 20 or self.h < 20:
            self.warn("Padding leaves no usable area.")
        elif ext.get("error"):
            self.blocked = True
            self.heading(ext["name"])
            self.label("Data unavailable", 0, self.y, self.w, 18, True)
            self.label("Check module settings", 0, self.y + 34, self.w, 14)
            self.warn(ext["error"])
        else:
            data = ext["data"]
            validate(manifest, data)
            if manifest.id == "folio.native-home":
                self.home_dashboard(data["items"], ext["name"])
            elif manifest.id == "folio.native-clock":
                twelve = data["text"] == "12"
                self.readout(
                    day.strftime("%A, %d %B"),
                    moment.strftime("%I:%M" if twelve else "%H:%M"),
                    (moment.strftime("%p · ") if twelve else "")
                    + ext["timezone"].replace("_", " "),
                )
            elif manifest.id == "folio.native-countdown":
                target = date.fromisoformat(data["text"])
                days = (target - day).days
                caption = "Today" if days == 0 else "Days remaining" if days > 0 else "Days since"
                self.readout(
                    ext["name"], str(abs(days)), caption + " · " + target.strftime("%d %b %Y")
                )
            elif manifest.id == "folio.native-carbon":
                self.readout(
                    "Grid carbon intensity",
                    data["text"],
                    data["level"] + " · " + data["kind"] + " · gCO₂/kWh",
                )
            elif manifest.renderer == "month":
                self.month(data, day)
            elif manifest.renderer == "weather":
                self.weather(data)
            elif manifest.renderer == "photos":
                photos = data["photos"]
                picture = Image.open(
                    BytesIO(base64.b64decode(photos[ext.get("photo_index", 0) % len(photos)]))
                )
                if manifest.id == "folio.native-xkcd":
                    picture = ImageOps.contain(picture.convert("L"), (self.w, self.h))
                    self.im.paste(
                        picture, ((m.w - picture.width) // 2, (m.h - picture.height) // 2)
                    )
                else:
                    self.im.paste(
                        ImageOps.fit(picture.convert("L"), (self.w, self.h)), (self.p, self.p)
                    )
            elif manifest.renderer == "calendar":
                self.calendar(data, day, ZoneInfo(ext["timezone"]))
            else:
                self.heading(settings.get("title", ext["name"]))
                if manifest.renderer == "usage":
                    self.usage(data, settings)
                else:
                    if manifest.renderer == "feed":
                        rows = [item["title"] for item in data["items"]]
                    elif manifest.renderer == "text":
                        rows = data["text"].splitlines()
                        if manifest.id.startswith("folio.native-"):
                            rows = [
                                line
                                for part in rows
                                for line in textwrap.wrap(
                                    part, width=max(10, int(self.w / (11 * self.scale)))
                                )
                            ]
                    else:
                        rows = [
                            f"{field.replace('_', ' ') if manifest.id.startswith('agent.') else field}   {data[field]}"
                            for field in manifest.fields
                        ]
                    for row in rows or ["No entries"]:
                        self.label(row, 0, self.y, self.w, 18)
                        self.y += round(31 * self.scale)
                        if self.y > self.h:
                            self.warn("Rows exceed available height. Increase the panel size.")
                            break
        if m.border == "left":
            self.draw.line((0, 0, 0, m.h), fill=self.ink, width=2)
        elif m.border != "none":
            self.draw.rectangle((0, 0, m.w - 1, m.h - 1), outline=self.ink, width=2)
            if m.border == "double":
                self.draw.rectangle((4, 4, m.w - 5, m.h - 5), outline=self.ink)
        if m.mode == "mono":
            return self.im.point(lambda v: 255 if v >= 128 else 0)
        if m.mode == "dither":
            return self.im.convert("1").convert("L")
        return self.im.point(lambda v: round(v / 85) * 85)


def render(layout: Layout, extensions, stamp):
    canvas = Image.new("L", (layout.width, layout.height), 255)
    warnings = []
    gray = False
    for i, m in enumerate(layout.modules):
        ext = extensions[m.extension]
        if m.refresh == "publish" and "frozen" in ext:
            ext = ext["frozen"]
        panel = Panel(m)
        if m.x < 0 or m.y < 0 or m.x + m.w > layout.width or m.y + m.h > layout.height:
            panel.warn("Module lies outside the display.")
        for other in layout.modules[:i]:
            if (
                m.x < other.x + other.w
                and m.x + m.w > other.x
                and m.y < other.y + other.h
                and m.y + m.h > other.y
            ):
                panel.warn("Modules overlap. Move or resize the top layer.")
        day = datetime.fromtimestamp(stamp, ZoneInfo(ext["timezone"]))
        try:
            image = panel.render(ext, day)
        except Problem as exc:
            image = panel.render({**ext, "error": str(exc)}, day)
        warnings.extend(
            {"index": i, "message": message, "blocked": panel.blocked} for message in panel.warnings
        )
        canvas.paste(image, (m.x, m.y))
        gray |= m.mode == "gray"
    return png(canvas if gray else canvas.convert("1")), warnings


def test_image(width, height):
    image = Image.new("1", (width, height), 1)
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, width - 1, height - 1), outline=0, width=3)
    draw.text(
        (width // 2, height // 3),
        f"{width} × {height}",
        font=font("Sans-Bold", min(38, width // 10)),
        anchor="mm",
        fill=0,
    )
    for i in range(16):
        if i % 2:
            draw.rectangle(
                (i * width // 16, height // 2, (i + 1) * width // 16 - 1, height * 3 // 4), fill=0
            )
    return png(image)
