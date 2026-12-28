from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)


class Problem(Exception):
    pass


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


Name = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[^\x00-\x1f]+$")]
Id = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Path = Annotated[str, StringConstraints(pattern=r"^[\w-]+(\.[\w-]+)*$", max_length=120)]
Kind = Literal[
    "json",
    "http",
    "webhook",
    "feed",
    "ics",
    "connector",
    "sample",
    "photos",
    "news",
    "recipe",
    "openai",
    "native",
]
Renderer = Literal["month", "weather", "calendar", "usage", "feed", "values", "text", "photos"]
Shade = Annotated[int, Field(ge=0, le=255)]


class Size(Contract):
    width: int = Field(default=800, ge=160, le=2560)
    height: int = Field(default=480, ge=120, le=2560)


class Recipe(Contract):
    endpoint: str = Field(max_length=512)
    path: Path | Literal[""] = ""
    columns: list[Path] = Field(min_length=1, max_length=6)

    @field_validator("endpoint")
    @classmethod
    def public_url(cls, value):
        from urllib.parse import urlsplit

        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username
            or parts.query
            or parts.fragment
        ):
            raise ValueError("Use a public HTTPS address without private parameters.")
        return value


class Manifest(Contract):
    format: Literal[1]
    id: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9.-]{1,63}$")]
    name: Name
    author: Name = "Unknown"
    license: Name | Literal[""] = ""
    version: Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$", max_length=32)]
    repository: str = ""
    screenshots: list[str] = Field(default_factory=list, max_length=5)
    sizes: list[Size] = Field(default_factory=list, max_length=20)
    renderer: Renderer
    sources: list[Kind] = Field(min_length=1, max_length=7)
    fields: dict[Path, Literal["number", "string", "events", "items", "photos"]] = Field(
        max_length=12
    )
    settings: dict[Path, Name] = Field(default_factory=dict, max_length=8)
    credentials: list[Literal["bearer", "private_url", "webhook_key"]] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)
    compatibility: Literal["self-hosted"] = "self-hosted"
    recipe: Recipe | None = None

    @field_validator("repository", "screenshots")
    @classmethod
    def links(cls, value):
        from urllib.parse import urlsplit

        for link in value if isinstance(value, list) else [value]:
            if not link:
                continue
            url = urlsplit(link)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username
                or url.query
                or url.fragment
                or len(link) > 256
            ):
                raise ValueError(
                    "Use public HTTPS metadata links without credentials or query strings."
                )
        return value


class Source(Contract):
    name: Name
    kind: Kind
    interval: int = Field(default=900, ge=60, le=86400)
    mapping: dict[Path, Path] = Field(default_factory=dict, max_length=32)
    url: str = Field(default="", max_length=4096)
    token: str = Field(default="", max_length=2048)
    connector: Path | Literal[""] = ""
    data: str = Field(default="", max_length=1000000)
    recipe: Recipe | None = None
    timezone: str = Field(default="UTC", max_length=64)

    @field_validator("timezone")
    @classmethod
    def tz(cls, value):
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Choose an IANA timezone such as Europe/London.") from exc
        return value


class Module(Contract):
    extension: Id
    x: int = Field(ge=-2560, le=2560)
    y: int = Field(ge=-2560, le=2560)
    w: int = Field(ge=24, le=2560)
    h: int = Field(ge=24, le=2560)
    padding: int = Field(default=18, ge=0, le=100)
    font: Literal["Sans", "Serif", "Mono"] = "Sans"
    scale: int = Field(default=100, ge=70, le=160)
    foreground: Shade = 0
    background: Shade = 255
    border: Literal["none", "line", "double", "left"] = "none"
    overflow: Literal["warn", "shrink", "ellipsis"] = "warn"
    mode: Literal["mono", "dither", "gray"] = "mono"
    refresh: Literal["automatic", "publish"] = "automatic"
    view: Literal["day", "agenda", "week", "upcoming", "classic"] = "day"
    start: int = Field(default=7, ge=0, le=23)
    end: int = Field(default=22, ge=1, le=24)

    @model_validator(mode="after")
    def range_valid(self):
        if self.end <= self.start:
            raise ValueError("End hour must follow start hour.")
        return self


class Layout(Size):
    name: Name
    modules: list[Module] = Field(max_length=24)

    @model_validator(mode="after")
    def area(self):
        if sum(m.w * m.h for m in self.modules) > self.width * self.height * 2:
            raise ValueError("Reduce the total module area.")
        return self


class Device(Size):
    name: Name
    mac: Annotated[str, StringConstraints(pattern=r"^([A-Fa-f0-9]{2}:){5}[A-Fa-f0-9]{2}$")]
    model: Name = "TRMNL OG"
    interval: int = Field(default=900, ge=60, le=86400)
    automatic: bool = False


class DisplaySettings(Contract):
    name: Name
    interval: int = Field(ge=60, le=86400)
    automatic: bool


class Playlist(Contract):
    name: Name
    revisions: list[Id] = Field(min_length=1, max_length=100)
    devices: list[Id] = Field(default_factory=list, max_length=100)


class Assignment(Contract):
    device: Id
    playlist: Id | None
    revision: Id | None
    entries: list[Id]
    displays: list[Id]


class Publish(Contract):
    target: Assignment | None = None
    replace: Id | None = None
    new_playlist: Name | None = None
    ticket: Id
    playlist: Name | Literal[""] = ""
    devices: list[Id] = Field(default_factory=list, max_length=100)
    screen: Id | None = None
    base: Id | None = None
    acknowledge: bool = False


class Account(Contract):
    username: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_.-]{2,40}$")]
    password: Annotated[str, StringConstraints(min_length=12, max_length=128)]


class Installation(Contract):
    ticket: Id
    name: Name
    settings: dict[Path, Name] = Field(default_factory=dict)
    source: Id | None = None
