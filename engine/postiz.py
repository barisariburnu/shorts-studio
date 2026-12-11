"""Single-attempt Postiz adapters for YouTube Shorts, Instagram and Facebook."""
from __future__ import annotations

import http.client as http
import ipaddress
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit


class PostizError(RuntimeError):
    """A response could not be verified. Never infer a post failed from this."""


class Rejected(PostizError):
    """A local precondition or a definite client request rejection prevented a write."""


def _id(value: str) -> str:
    """Validate a resource identifier before constructing a URL or payload."""
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", value):
        raise Rejected("Postiz kimliği geçersiz.")
    return value


def _utc(when: datetime) -> datetime:
    if not isinstance(when, datetime) or when.utcoffset() is None:
        raise Rejected("Postiz zamanı saat dilimi içermeli.")
    return when.astimezone(timezone.utc)


def _stamp(when: datetime) -> str:
    return _utc(when).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _items(result, field: str) -> list[dict]:
    """Handle both the documented wrapper and unwrapped version of a list."""
    items = result.get(field) if isinstance(result, dict) else result
    if not isinstance(items, list) or not all(isinstance(x, dict) for x in items):
        raise PostizError(f"Postiz yanıtı doğrulanamadı ({field}).")
    return items


def _youtube_id(url):
    """Recover a video ID when the list API exposes only releaseURL."""
    if not isinstance(url, str):
        return None
    try:
        u = urlsplit(url)
        parts = u.path.strip("/").split("/")
        if u.hostname in ("youtu.be", "www.youtu.be"):
            value = parts[0]
        elif u.hostname in ("youtube.com", "www.youtube.com", "m.youtube.com"):
            value = (parts[1] if len(parts) > 1 and parts[0] in ("shorts", "embed", "live")
                     else parse_qs(u.query).get("v", [""])[0])
        else:
            return None
        return value if re.fullmatch(r"[\w-]{11}", value, re.ASCII) else None
    except ValueError:
        return None


def _caption_title(row: dict, settings: dict) -> str | None:
    """Recover a Facebook title if a server version omits its video settings."""
    integration = row.get("integration")
    provider = settings.get("__type") or row.get("providerIdentifier")
    if isinstance(integration, dict):
        provider = provider or integration.get("identifier") or integration.get("providerIdentifier")
    if provider and str(provider).lower() not in ("facebook","instagram","instagram-standalone"):
        return None
    content = row.get("content")
    if not content and isinstance(row.get("value"), list) and row["value"]:
        first = row["value"][0]
        content = first.get("content") if isinstance(first, dict) else None
    if isinstance(content, str) and content:
        first_line = content.splitlines()[0].strip()
        if first_line and len(first_line) <= 100:
            return first_line
    return None


def _post(row: dict) -> dict:
    """Normalize only the fields used to identify and verify delivery."""
    integration = row.get("integration")
    if isinstance(integration, dict):
        integration = integration.get("id")
    settings = row.get("settings")
    if isinstance(settings, str):
        try:
            settings = json.loads(settings)
        except ValueError:
            settings = None
    settings = settings if isinstance(settings, dict) else {}
    release_url = row.get("releaseURL") or row.get("releaseUrl")
    return {
        "id": row.get("id") or row.get("postId"),
        "state": str(row.get("state") or row.get("status") or "UNKNOWN").upper(),
        "releaseId": row.get("releaseId") or _youtube_id(release_url),
        "releaseURL": release_url,
        "integrationId": row.get("integrationId") or integration,
        "publishDate": row.get("publishDate") or row.get("date"),
        "title": settings.get("title") or row.get("title") or _caption_title(row, settings),
    }


def _media(media) -> dict:
    if not isinstance(media, dict) or not all(
        isinstance(media.get(k), str) and media[k].strip() for k in ("id", "path")
    ):
        raise PostizError("Postiz medya kimliği veya dosya yolu eksik.")
    return {k: media[k] for k in ("id", "path")}


def _facebook_media(media) -> dict:
    """Keep Postiz on its MP4 route and reject obviously unreachable absolute URLs."""
    item = _media(media)
    path = item["path"]
    try:
        u = urlsplit(path)
        if (not u.path.lower().endswith(".mp4") or "\\" in path or path.startswith("//")
                or ".." in u.path.split("/") or u.username is not None or u.password is not None):
            raise ValueError
        if u.scheme or u.netloc:
            if u.scheme != "https" or not u.hostname:
                raise ValueError
            host = u.hostname.rstrip(".").lower()
            try:
                ip = ipaddress.ip_address(host)
            except ValueError:
                if "." not in host or host.endswith((".local", ".localhost", ".internal")):
                    raise ValueError
            else:
                if not ip.is_global:
                    raise ValueError
    except ValueError:
        raise Rejected("Facebook için Postiz'deki MP4 dosyası herkese açık HTTPS üzerinden erişilebilir olmalı.") from None
    # A local storage path is expanded by the Postiz worker at publish time.
    return item


class Postiz:
    """Use a raw Postiz workspace key on a direct, non-redirecting connection."""

    def __init__(self, base_url: str, api_key: str):
        try:
            u = urlsplit(base_url.strip().rstrip("/"))
            self._host, self._port = u.hostname, u.port
        except (AttributeError, ValueError, TypeError):
            raise PostizError("Postiz API adresi geçersiz.") from None
        if (not self._host or u.username is not None or u.password is not None
                or u.query or u.fragment or not u.path.endswith("/public/v1")):
            raise PostizError("API kök adresi /public/v1 ile bitmeli. Adrese anahtar eklemeyin.")
        try:
            local = ipaddress.ip_address(self._host).is_loopback
        except ValueError:
            local = self._host == "localhost"
        bundled = (os.environ.get("STUDIO_INTERNAL_POSTIZ") == "1" and
                   u.geturl() == "http://postiz:5000/api/public/v1")
        if not (u.scheme == "https" or u.scheme == "http" and local or bundled):
            raise PostizError("Yerel makine dışındaki Postiz sunucuları için HTTPS kullanın.")
        if not isinstance(api_key, str) or not re.fullmatch(r"[!-~]+", api_key):
            raise PostizError("Postiz API anahtarı eksik veya hatalı.")
        self._connection = http.HTTPSConnection if u.scheme == "https" else http.HTTPConnection
        self._key = api_key
        self._prefix = u.path
        self._known_times: dict[str, datetime] = {}

    def _request(self, method, endpoint, body=None, *, headers=None, timeout=40):
        """Do not retry, follow redirects, or propagate response bodies into logs."""
        conn = self._connection(self._host, self._port, timeout=timeout)
        try:
            h = {"Authorization": self._key, "Accept": "application/json", **(headers or {})}
            conn.request(method, self._prefix + endpoint, body=body, headers=h)
            response = conn.getresponse()
            code = response.status
            if not 200 <= code < 300:
                err = (Rejected if method == "POST" and
                       code in (400, 401, 403, 404, 405, 413, 415, 422, 429) else PostizError)
                raise err(f"Postiz {method} {endpoint.split('?')[0]} HTTP {code}.")
            data = response.read(8 * 1024 * 1024 + 1)
            if len(data) > 8 * 1024 * 1024:
                raise PostizError("Postiz JSON yanıtı beklenenden büyük.")
            return json.loads(data)
        except (ValueError, OSError, http.HTTPException, RecursionError) as exc:
            raise PostizError(f"Postiz {method} yanıtı alınamadı ({type(exc).__name__}).") from None
        finally:
            conn.close()

    def integrations(self) -> list[dict]:
        """Return a minimal account inventory without connection secrets."""
        rows = _items(self._request("GET", "/integrations"), "integrations")
        return [{
            "id": row.get("id"), "name": row.get("name"), "profile": row.get("profile"),
            "provider": str(row.get("identifier") or row.get("providerIdentifier")
                            or row.get("provider") or "").lower(),
            "disabled": row.get("disabled", False) is not False
                        or bool(row.get("refreshNeeded")),
        } for row in rows]

    def require_youtube(self, integration_id: str) -> dict:
        """Require an unambiguous active YouTube account by ID, never display name."""
        return self._require(integration_id, "youtube", "YouTube")

    def require_facebook(self, integration_id: str) -> dict:
        """Require a connected Facebook Page. Instagram and groups are distinct providers."""
        return self._require(integration_id, "facebook", "Facebook Sayfası")

    def require_instagram(self, integration_id):
        """Verify a supported Reel publishing integration."""
        _id(integration_id)
        rows = [v for v in self.integrations() if v["id"] == integration_id and
                not v["disabled"] and v["provider"] in ("instagram","instagram-standalone")]
        if len(rows)!=1:
            raise Rejected("Instagram hesabı doğrulanamadı.")
        return rows[0]

    def schedule_instagram(self, integration_id, media, title, description, when, *, made_with_ai=False):
        try:
            provider=self.require_instagram(integration_id)["provider"]
        except PostizError as exc:
            raise Rejected("Instagram denetimi başarısız. Gönderi oluşturulmadı.") from exc
        return self._schedule_one(integration_id,media,(title+"\n\n"+description)[:2200],when,
             {"__type":provider,"post_type":"post","is_trial_reel":False,"made_with_ai":made_with_ai})

    def _require(self, integration_id: str, provider: str, label: str) -> dict:
        _id(integration_id)
        matches = [x for x in self.integrations() if x["id"] == integration_id]
        if len(matches) != 1 or matches[0]["provider"] != provider or matches[0]["disabled"]:
            raise Rejected(f"Postiz kimliğiyle eşleşen tek bir etkin {label} bağlantısı bulunamadı.")
        return matches[0]

    def upload(self, path: Path) -> dict:
        """Stream a local MP4 as multipart form data without buffering the entire file."""
        path = Path(path)
        if path.suffix.lower() != ".mp4" or not path.is_file():
            raise Rejected("Postiz için yerel MP4 dosyası gerekiyor.")
        boundary = secrets.token_hex(24)
        start = (f"--{boundary}\r\n"
                 'Content-Disposition: form-data; name="file"; filename="short.mp4"\r\n'
                 "Content-Type: video/mp4\r\n\r\n").encode()
        end = f"\r\n--{boundary}--\r\n".encode()
        with path.open("rb") as stream:
            size = os.fstat(stream.fileno()).st_size
            if not size:
                raise Rejected("Postiz boş bir MP4 dosyası yükleyemez.")

            def chunks():
                yield start
                while chunk := stream.read(1024 * 1024):
                    yield chunk
                yield end

            result = self._request("POST", "/upload", chunks(), timeout=300, headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}",
                "Content-Length": str(len(start) + size + len(end)),
            })
        return _media(result)

    def schedule(self, integration_id: str, media: dict, title: str, description: str,
                 when: datetime, *, visibility="public", made_with_ai=False) -> str:
        """Queue one clip once and return its Postiz ID, not its YouTube ID."""
        settings = self._youtube_settings(title, description, visibility, made_with_ai)
        return self._schedule_one(integration_id, media, description, when, settings)

    @staticmethod
    def _youtube_settings(title, description, visibility, made_with_ai):
        if (visibility not in ("public", "unlisted", "private") or type(made_with_ai) is not bool
                or not isinstance(title, str) or not 2 <= len(title.strip()) <= 100
                or not isinstance(description, str) or len(description.encode()) > 5000
                or any(c in title + description for c in "<>\0")):
            raise Rejected("YouTube başlığı, açıklaması veya görünürlük ayarları geçersiz.")
        return {"__type": "youtube", "title": title, "type": visibility,
                "selfDeclaredMadeForKids": "no", "made_with_ai": made_with_ai, "tags": []}

    def schedule_facebook(self, integration_id: str, media: dict, title: str, description: str,
                          when: datetime, *, made_with_ai=True) -> str:
        """Postiz routes one MP4 under post_type=post to Facebook's Page video endpoint."""
        settings, caption = self._facebook_caption(title, description, made_with_ai)
        return self._schedule_one(integration_id, media, caption, when, settings)

    @staticmethod
    def _facebook_caption(title, description, made_with_ai):
        if (not isinstance(title, str) or not 2 <= len(title.strip()) <= 100
                or len(title.splitlines()) != 1 or title != title.strip()
                or not isinstance(description, str) or len(description.encode()) > 5000
                or any(c in title + description for c in "<>\0") or type(made_with_ai) is not bool):
            raise Rejected("Facebook video başlığı veya açıklaması geçersiz.")
        settings = {"__type": "facebook", "post_type": "post", "title": title,
                    "made_with_ai": made_with_ai}
        caption = (title + "\n\n" + description.strip()).rstrip()
        return settings, caption

    def schedule_pair(self, targets, media, title, description, when, *, visibility, made_with_ai):
        """Send both verified targets in one Postiz scheduling request."""
        yt = self._youtube_settings(title, description, visibility, made_with_ai)
        fb, caption = self._facebook_caption(title, description, made_with_ai)
        timestamp = _stamp(when)
        try:
            self.require_youtube(targets["youtube"])
            self.require_facebook(targets["facebook"])
            attachment = _facebook_media(media)
        except PostizError as exc:
            raise Rejected(f"Planlama isteği gönderilmedi. {exc}") from None
        entries = [self._entry(targets["youtube"], attachment, description, yt),
                   self._entry(targets["facebook"], attachment, caption, fb)]
        try:
            posts = self._schedule(timestamp, entries, when)
        except Rejected as exc:
            # A provider can reject a multi-target request after saving one target.
            raise PostizError(str(exc)) from None
        return {platform: posts[target] for platform, target in targets.items()}

    @staticmethod
    def _entry(integration_id, attachment, content, settings):
        return {"integration": {"id": integration_id},
                "value": [{"content": content, "image": [attachment]}], "settings": settings}

    def _schedule_one(self, integration_id: str, media: dict, content: str, when: datetime,
                      settings: dict) -> str:
        timestamp = _stamp(when)
        try:
            if settings["__type"] in ("instagram","instagram-standalone"):
                attachment = _facebook_media(media)
            elif settings["__type"] == "facebook":
                attachment = _facebook_media(media)
                self.require_facebook(integration_id)
            else:
                attachment = _media(media)
                self.require_youtube(integration_id)
        except PostizError as exc:
            raise Rejected(f"Planlama isteği gönderilmedi. {exc}") from None
        entry = self._entry(integration_id, attachment, content, settings)
        return self._schedule(timestamp, [entry], when)[integration_id]

    def _schedule(self, timestamp, entries, when):
        payload = {"type": "schedule", "date": timestamp, "shortLink": False, "tags": [], "posts": entries}
        result = self._request("POST", "/posts", json.dumps(payload).encode(),
                               headers={"Content-Type": "application/json"}, timeout=120)
        if isinstance(result, dict) and "postId" in result:
            result = [result]
        posts = [_post(row) for row in _items(result, "posts")]
        expected = {entry["integration"]["id"] for entry in entries}
        if len(posts) != len(entries) or {p["integrationId"] for p in posts} != expected:
            raise PostizError("Planlama yanıtındaki kanallar doğrulanamadı.")
        try:
            ids = {post["integrationId"]:_id(post["id"]) for post in posts}
        except Rejected:
            raise PostizError("Planlama yanıtında geçerli gönderi kimliği yok.") from None
        if len(set(ids.values())) != len(entries):
            raise PostizError("Planlama yanıtında gönderi kimliği yinelendi.")
        self._known_times.update(dict.fromkeys(ids.values(), when))
        return ids

    def _posts(self, center: datetime, window: timedelta) -> list[dict]:
        center = _utc(center)
        query = urlencode({"startDate": _stamp(center - window), "endDate": _stamp(center + window)})
        return [_post(row) for row in _items(self._request("GET", "/posts?" + query), "posts")]

    def find(self, integration_id: str, when: datetime, title: str) -> list[dict]:
        """Match an uncertain create by exact integration/title and ±3 minutes UTC."""
        _id(integration_id)
        center = _utc(when)
        matches = []
        for item in self._posts(center, timedelta(minutes=4)):
            if item["integrationId"] != integration_id or item["title"] != title:
                continue
            try:
                actual = datetime.fromisoformat(item["publishDate"])
                if actual.utcoffset() is None or abs(actual - center) > timedelta(minutes=3):
                    continue
                _id(item["id"])
            except (ValueError, TypeError, Rejected):
                raise PostizError("Eşleşen kaydın kimliği veya tarihi doğrulanamadı.") from None
            self._known_times[item["id"]] = center
            matches.append(item)
        return matches

    def get(self, post_id: str, when: datetime | None = None) -> dict:
        """Resolve by ID using the documented date-range endpoint."""
        _id(post_id)
        event = when or self._known_times.get(post_id)
        rows = self._posts(event or datetime.now(timezone.utc),
                           timedelta(days=1 if event else 15))
        matches = [item for item in rows if item["id"] == post_id]
        if len(matches) != 1:
            raise PostizError("Postiz gönderisi tarih aralığında doğrulanamadı.")
        return matches[0]

    def analytics(self, post_id: str, days: int = 7) -> dict | list:
        """Request provider metrics for a trailing window, preserving missing values."""
        if type(days) is not int or days < 1:
            raise Rejected("Analiz gün sayısı pozitif bir tam sayı olmalı.")
        result = self._request("GET", f"/analytics/post/{_id(post_id)}?date={days}")
        if not isinstance(result, (dict, list)):
            raise PostizError("Postiz analiz yanıtı doğrulanamadı.")
        return result
