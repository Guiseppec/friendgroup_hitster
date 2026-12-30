"""Load card data, render clue pages, and serve them on the local network."""

from __future__ import annotations

import html
import json
import re
import socket
from dataclasses import dataclass
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import List, Mapping, Sequence
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen


INPUT_TYPE_ALIASES = {
    "milestone": "mijlpaal",
    "anecdote": "anekdote",
    "song": "liedje",
}
INPUT_TYPES = frozenset(
    {"quote", "mijlpaal", "anekdote", "liedje", *INPUT_TYPE_ALIASES}
)
CARD_FIELDS = frozenset({"id", "date", "input_type", "input", "clue"})
SPOTIFY_ID_PATTERN = re.compile(r"[A-Za-z0-9]+\Z")
YOUTUBE_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{6,}\Z")


@dataclass(frozen=True)
class Card:
    id: int
    date: str
    input_type: str
    input: str
    clue: str


def normalize_input_type(value: str) -> str:
    """Normalize supported English input type names to the canonical names."""
    normalized = value.casefold().strip()
    return INPUT_TYPE_ALIASES.get(normalized, normalized)


def _required_string(data: Mapping[str, object], field: str, location: str) -> str:
    value = data.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{location}.{field} must be a non-empty string")
    return value.strip()


def _parse_card(value: object, index: int) -> Card:
    location = f"cards[{index}]"
    if not isinstance(value, dict):
        raise ValueError(f"{location} must be an object")

    fields = set(value)
    missing = CARD_FIELDS - fields
    extra = fields - CARD_FIELDS
    if missing:
        raise ValueError(f"{location} is missing fields: {', '.join(sorted(missing))}")
    if extra:
        raise ValueError(f"{location} has unknown fields: {', '.join(sorted(extra))}")

    card_id = value["id"]
    if isinstance(card_id, bool) or not isinstance(card_id, int) or card_id < 1:
        raise ValueError(f"{location}.id must be a positive integer")

    card_date = _required_string(value, "date", location)
    if not re.fullmatch(r"\d{4}-\d{2}", card_date):
        raise ValueError(f"{location}.date must use YYYY-MM format")
    try:
        datetime.strptime(card_date, "%Y-%m")
    except ValueError as error:
        raise ValueError(f"{location}.date is not a valid year and month") from error

    input_type = _required_string(value, "input_type", location)
    if input_type not in INPUT_TYPES:
        choices = ", ".join(sorted(INPUT_TYPES))
        raise ValueError(f"{location}.input_type must be one of: {choices}")

    return Card(
        id=card_id,
        date=card_date,
        input_type=input_type,
        input=_required_string(value, "input", location),
        clue=_required_string(value, "clue", location),
    )


def load_cards(path: str | Path) -> List[Card]:
    """Read card records from a JSON file and validate their fields."""
    source = Path(path)
    try:
        with source.open(encoding="utf-8") as file:
            data = json.load(file)
    except json.JSONDecodeError as error:
        raise ValueError(
            f"{source} contains invalid JSON at line {error.lineno}, "
            f"column {error.colno}: {error.msg}"
        ) from error

    if not isinstance(data, dict) or set(data) != {"cards"}:
        raise ValueError(f"{source} must contain one top-level 'cards' array")
    records = data["cards"]
    if not isinstance(records, list):
        raise ValueError(f"{source}: 'cards' must be an array")

    cards = [_parse_card(record, index) for index, record in enumerate(records)]
    seen_ids = set()
    for card in cards:
        if card.id in seen_ids:
            raise ValueError(f"Duplicate card id: {card.id}")
        seen_ids.add(card.id)
    return cards


def _spotify_embed_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None

    if (
        parsed.scheme != "https"
        or parsed.hostname != "open.spotify.com"
        or parsed.username
        or parsed.password
    ):
        return None

    path_parts = [part for part in parsed.path.split("/") if part]
    if path_parts and path_parts[0].startswith("intl-"):
        path_parts = path_parts[1:]
    if (
        len(path_parts) != 2
        or path_parts[0] not in {"track", "album", "playlist", "episode", "show"}
        or not SPOTIFY_ID_PATTERN.fullmatch(path_parts[1])
    ):
        return None

    return f"https://open.spotify.com/embed/{path_parts[0]}/{path_parts[1]}"


def _youtube_embed_url(value: str) -> str | None:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None

    hostname = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or parsed.username or parsed.password:
        return None
    video_id = None
    if hostname in {"youtu.be", "www.youtu.be"}:
        video_id = parsed.path.strip("/").split("/")[0]
    elif hostname in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        video_id = parse_qs(parsed.query).get("v", [None])[0]
        if not video_id:
            path_parts = [part for part in parsed.path.split("/") if part]
            if len(path_parts) == 2 and path_parts[0] in {"embed", "shorts"}:
                video_id = path_parts[1]

    if not video_id or not YOUTUBE_ID_PATTERN.fullmatch(video_id):
        return None
    return f"https://www.youtube.com/embed/{video_id}"


def normalize_song_link(value: str) -> tuple[str, str]:
    """Return a canonical Spotify or YouTube song URL and its embed URL."""
    spotify_embed_url = _spotify_embed_url(value)
    if spotify_embed_url:
        parsed = urlsplit(value)
        path_parts = [part for part in parsed.path.split("/") if part]
        if path_parts[0].startswith("intl-"):
            path_parts = path_parts[1:]
        if path_parts[0] != "track":
            raise ValueError("song links must point to a Spotify track")
        track_id = path_parts[1]
        return (
            f"https://open.spotify.com/track/{track_id}",
            f"https://open.spotify.com/embed/track/{track_id}",
        )

    youtube_embed_url = _youtube_embed_url(value)
    if youtube_embed_url:
        video_id = youtube_embed_url.rsplit("/", 1)[-1]
        return f"https://www.youtube.com/watch?v={video_id}", youtube_embed_url

    raise ValueError("song input must be a Spotify track or YouTube video URL")


def verify_song_link(url: str, location: str) -> None:
    """Check that the submitted Spotify or YouTube URL resolves to a playable item."""
    provider = (
        "Spotify"
        if urlsplit(url).hostname == "open.spotify.com"
        else "YouTube"
    )
    endpoint = (
        "https://open.spotify.com/oembed?"
        if provider == "Spotify"
        else "https://www.youtube.com/oembed?"
    )
    request_url = endpoint + urlencode({"url": url, "format": "json"})
    request = Request(request_url, headers={"User-Agent": "FriendGroupGameCards/1.0"})
    try:
        with urlopen(request, timeout=15) as response:
            metadata = json.load(response)
    except (OSError, ValueError, json.JSONDecodeError) as error:
        raise ValueError(
            f"{location}: {provider} link could not be verified: {error}"
        ) from error
    if not isinstance(metadata, dict) or not str(
        metadata.get("title", "")
    ).strip():
        raise ValueError(
            f"{location}: {provider} link did not return playable-item metadata"
        )


def render_card_html(card: Card) -> str:
    """Render a self-contained HTML clue page for a card."""
    is_song = normalize_input_type(card.input_type) == "liedje"
    spotify_embed_url = _spotify_embed_url(card.input) if is_song else None
    youtube_embed_url = _youtube_embed_url(card.input) if is_song else None
    song_embed_url = spotify_embed_url or youtube_embed_url
    song_link = ""
    if song_embed_url:
        provider = "Spotify" if spotify_embed_url else "YouTube"
        song_link = (
            '<p><a href="{url}" target="_blank" rel="noopener noreferrer">'
            "Open this in {provider}</a></p>"
        ).format(
            url=html.escape(card.input, quote=True),
            provider=provider,
        )
    elif is_song:
        try:
            parsed_input = urlsplit(card.input)
        except ValueError:
            parsed_input = None
        if parsed_input and parsed_input.scheme == "https" and parsed_input.hostname:
            song_link = (
                '<p><a href="{url}" target="_blank" rel="noopener noreferrer">'
                "Open song link</a></p>"
            ).format(url=html.escape(card.input, quote=True))

    song_embed = ""
    if song_embed_url:
        player_title = "Spotify player" if spotify_embed_url else "YouTube player"
        player_class = "spotify-player" if spotify_embed_url else "youtube-player"
        song_embed = (
            '<iframe class="{class_name}" title="{title}" src="{url}" '
            'width="100%" height="152" '
            'frameborder="0" allow="clipboard-write; encrypted-media; fullscreen; '
            'picture-in-picture" loading="lazy"></iframe>'
        ).format(
            class_name=player_class,
            title=player_title,
            url=html.escape(song_embed_url, quote=True),
        )
    input_content = (
        '<p class="input">Listen to the song and guess whose favorite it is.</p>'
        if is_song and song_embed_url
        else f'<p class="input">{html.escape(card.input)}</p>'
    )

    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="color-scheme" content="light">
  <title>Game clue</title>
  <style>
    :root { font-family: system-ui, sans-serif; color: #202124; background: #f4f1e9; }
    body { box-sizing: border-box; margin: 0; min-height: 100vh; padding: 1.25rem;
           display: grid; place-items: center; }
    main { box-sizing: border-box; width: min(100%, 38rem); padding: 1.5rem;
           border-radius: 1rem; background: white; box-shadow: 0 0.5rem 2rem #0002; }
    h1 { margin-top: 0; font-size: 1.25rem; }
    .input { white-space: pre-wrap; overflow-wrap: anywhere; font-size: 1.15rem; }
    iframe { display: block; max-width: 100%; margin-top: 1rem; border: 0; border-radius: 0.75rem; }
    .spotify-player { height: 152px; }
    .youtube-player { height: auto; aspect-ratio: 16 / 9; }
    button { min-height: 2.75rem; padding: 0.65rem 1rem; border: 0; border-radius: 0.5rem;
             background: #245c45; color: white; font: inherit; cursor: pointer; }
    button:focus-visible, a:focus-visible { outline: 3px solid #e29b20; outline-offset: 3px; }
    .clue { margin-top: 1rem; padding: 1rem; border-left: 4px solid #e29b20;
            background: #fff7e6; overflow-wrap: anywhere; }
    [hidden] { display: none !important; }
    .instruction { color: #5f6368; font-size: 0.9rem; }
  </style>
</head>
<body>
  <main>
    <h1>Your card</h1>
    """ + input_content + """
    """ + song_embed + song_link + """
    <button id="reveal-button" type="button" aria-controls="clue" aria-expanded="false">
      Reveal hint
    </button>
    <p class="instruction">Or press H or R.</p>
    <p id="clue" class="clue" role="status" hidden>""" + html.escape(card.clue) + """</p>
  </main>
  <script>
    const revealButton = document.getElementById("reveal-button");
    const clue = document.getElementById("clue");
    function revealHint() {
      clue.hidden = false;
      revealButton.setAttribute("aria-expanded", "true");
      revealButton.textContent = "Hint revealed";
    }
    revealButton.addEventListener("click", revealHint);
    document.addEventListener("keydown", (event) => {
      if (["h", "r"].includes(event.key.toLowerCase())) revealHint();
    });
  </script>
</body>
</html>
"""


def create_card_request_handler(cards: Sequence[Card]) -> type[BaseHTTPRequestHandler]:
    """Create a request handler that serves only the supplied cards."""
    cards_by_id = {card.id: card for card in cards}

    class CardRequestHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            match = re.fullmatch(r"/cards/([1-9]\d*)", path)
            card = cards_by_id.get(int(match.group(1))) if match else None
            if card is None:
                self.send_error(404, "Card not found")
                return

            body = render_card_html(card).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

    return CardRequestHandler


def create_card_server(
    cards: Sequence[Card], host: str = "0.0.0.0", port: int = 8000
) -> ThreadingHTTPServer:
    """Create a threaded local server for the provided card pages."""
    if not cards:
        raise ValueError("Cannot serve cards: the card list is empty")
    return ThreadingHTTPServer((host, port), create_card_request_handler(cards))


def get_lan_ip() -> str:
    """Find the IPv4 address the laptop uses for outgoing network traffic."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("8.8.8.8", 80))
        address = probe.getsockname()[0]
        if not address or address.startswith("127."):
            raise OSError("No non-loopback network address was selected")
        return address
    except OSError as error:
        raise RuntimeError(
            "Could not detect the laptop's Wi-Fi address. Find its IPv4 address "
            "in network settings and pass it with --lan-ip."
        ) from error
    finally:
        probe.close()
