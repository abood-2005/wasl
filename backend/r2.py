"""A small client for Cloudflare R2 (its S3-compatible API): put, get, delete and list, plus
signed links that let a browser or the app upload or play one file directly (videos).

Requests are signed with AWS Signature Version 4, the way R2 asks for, using only the
standard library, so no extra package is installed. Used by backend/photo_store.py.

Settings (Railway variables on wasl_api; one R2 API token, "Object Read & Write" on the
photos bucket only):
    R2_ENDPOINT            https://<account id>.r2.cloudflarestorage.com
    R2_ACCESS_KEY_ID       from the token
    R2_SECRET_ACCESS_KEY   from the token
    PHOTOS_BUCKET          mooda-photos (production) or mooda-photos-test (test)
"""

import base64
import hashlib
import hmac
import os
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass
from datetime import datetime, timezone

SETTINGS = ("R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "PHOTOS_BUCKET")
TIMEOUT_SECONDS = 15
REGION = "auto"  # R2 has one region, called "auto".
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
S3_XML = "{http://s3.amazonaws.com/doc/2006-03-01/}"


class R2Error(Exception):
    """R2 couldn't be reached or refused the request. `status` is the HTTP status, if any."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Settings:
    endpoint: str
    access_key: str
    secret_key: str
    bucket: str


def settings() -> Settings | None:
    """The R2 settings, or None while any is missing."""
    values = [os.getenv(name, "").strip() for name in SETTINGS]
    if not all(values):
        return None
    endpoint, access_key, secret_key, bucket = values
    return Settings(endpoint.rstrip("/"), access_key, secret_key, bucket)


def _quote(text: str, safe: str = "") -> str:
    # Everything but A-Z a-z 0-9 - _ . ~ is encoded, as Signature Version 4 requires.
    return urllib.parse.quote(text, safe=safe + "~")


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).digest()


def sign(
    method: str,
    url: str,
    headers: dict[str, str],
    payload_hash: str,
    access_key: str,
    secret_key: str,
    now: datetime,
) -> dict[str, str]:
    """The headers to send: `headers` plus host, x-amz-date, x-amz-content-sha256 and
    Authorization (AWS Signature Version 4, service s3, region auto)."""
    parts = urllib.parse.urlsplit(url)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    day = amz_date[:8]
    signed = {key.lower(): " ".join(str(value).split()) for key, value in headers.items()}
    signed["host"] = parts.netloc
    signed["x-amz-date"] = amz_date
    signed["x-amz-content-sha256"] = payload_hash
    names = sorted(signed)
    query = sorted(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    canonical = "\n".join(
        [
            method,
            _quote(urllib.parse.unquote(parts.path or "/"), safe="/"),
            "&".join(f"{_quote(key)}={_quote(value)}" for key, value in query),
            "".join(f"{name}:{signed[name]}\n" for name in names),
            ";".join(names),
            payload_hash,
        ]
    )
    scope = f"{day}/{REGION}/s3/aws4_request"
    to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        ]
    )
    key = _hmac(("AWS4" + secret_key).encode("utf-8"), day)
    for part in (REGION, "s3", "aws4_request"):
        key = _hmac(key, part)
    signature = hmac.new(key, to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    out = {name: signed[name] for name in names if name != "host"}
    out["Authorization"] = (
        f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, "
        f"SignedHeaders={';'.join(names)}, Signature={signature}"
    )
    return out


def presign_url(
    method: str,
    url: str,
    headers: dict[str, str],
    access_key: str,
    secret_key: str,
    now: datetime,
    expires: int,
    region: str = REGION,
) -> str:
    """`url` with a signature in its query (AWS Signature Version 4, query string): anyone
    with the link may send this one request for `expires` seconds. `headers` must be sent
    with exactly these values (a Content-Length pins the file's size)."""
    parts = urllib.parse.urlsplit(url)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    day = amz_date[:8]
    scope = f"{day}/{region}/s3/aws4_request"
    signed = {key.lower(): " ".join(str(value).split()) for key, value in headers.items()}
    signed["host"] = parts.netloc
    names = sorted(signed)
    query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True) + [
        ("X-Amz-Algorithm", "AWS4-HMAC-SHA256"),
        ("X-Amz-Credential", f"{access_key}/{scope}"),
        ("X-Amz-Date", amz_date),
        ("X-Amz-Expires", str(expires)),
        ("X-Amz-SignedHeaders", ";".join(names)),
    ]
    canonical_query = "&".join(
        f"{name}={value}" for name, value in sorted((_quote(k), _quote(v)) for k, v in query)
    )
    path = _quote(urllib.parse.unquote(parts.path or "/"), safe="/")
    canonical = "\n".join(
        [
            method,
            path,
            canonical_query,
            "".join(f"{name}:{signed[name]}\n" for name in names),
            ";".join(names),
            "UNSIGNED-PAYLOAD",
        ]
    )
    to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            scope,
            hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        ]
    )
    key = _hmac(("AWS4" + secret_key).encode("utf-8"), day)
    for part in (region, "s3", "aws4_request"):
        key = _hmac(key, part)
    signature = hmac.new(key, to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{parts.scheme}://{parts.netloc}{path}?{canonical_query}&X-Amz-Signature={signature}"


def signed_link(method: str, key: str, expires: int, headers: dict[str, str] | None = None) -> str:
    """A link for one `method` request on `key` (presign_url), good for `expires` seconds."""
    config = settings()
    if config is None:
        raise R2Error("R2 isn't set up: " + ", ".join(SETTINGS) + " are needed.")
    return presign_url(
        method,
        f"{config.endpoint}/{config.bucket}/{_quote(key, safe='/')}",
        headers or {},
        config.access_key,
        config.secret_key,
        datetime.now(timezone.utc),
        expires,
    )


def _request(
    method: str,
    key: str = "",
    *,
    body: bytes = b"",
    headers: dict[str, str] | None = None,
    query: dict[str, str] | None = None,
    answer_headers: bool = False,
):
    config = settings()
    if config is None:
        raise R2Error("R2 isn't set up: " + ", ".join(SETTINGS) + " are needed.")
    url = f"{config.endpoint}/{config.bucket}"
    if key:
        url += "/" + _quote(key, safe="/")
    if query:
        url += "?" + "&".join(
            f"{_quote(name)}={_quote(value)}" for name, value in sorted(query.items())
        )
    payload_hash = hashlib.sha256(body).hexdigest() if body else EMPTY_SHA256
    signed = sign(
        method,
        url,
        headers or {},
        payload_hash,
        config.access_key,
        config.secret_key,
        datetime.now(timezone.utc),
    )
    request = urllib.request.Request(url, data=body or None, headers=signed, method=method)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            if answer_headers:
                return {name.lower(): value for name, value in response.headers.items()}
            return response.read()
    except urllib.error.HTTPError as error:
        # Never the response body or headers: only the status and the R2 error code.
        try:
            code = ElementTree.fromstring(error.read()).findtext("Code") or ""
        except Exception:
            code = ""
        finally:
            error.close()
        raise R2Error(f"R2 answered {error.code} {code}".strip(), error.code) from None
    except (urllib.error.URLError, OSError) as error:
        raise R2Error(f"R2 couldn't be reached ({type(error).__name__})") from None


def put(key: str, data: bytes, content_type: str) -> None:
    """Store `data` at `key`. R2 checks it arrived whole (Content-MD5) or refuses it."""
    md5 = base64.b64encode(hashlib.md5(data).digest()).decode("ascii")
    _request(
        "PUT",
        key,
        body=data,
        headers={"Content-Type": content_type, "Content-MD5": md5},
    )


def get(key: str) -> bytes | None:
    """The bytes at `key`, or None when there's nothing there."""
    try:
        return _request("GET", key)
    except R2Error as error:
        if error.status == 404:
            return None
        raise


def head(key: str) -> tuple[int, str] | None:
    """(size in bytes, content type) of the file at `key`, or None when there's none."""
    try:
        found = _request("HEAD", key, answer_headers=True)
    except R2Error as error:
        if error.status == 404:
            return None
        raise
    try:
        size = int(found.get("content-length", ""))
    except ValueError:
        raise R2Error("R2 sent no size") from None
    return size, found.get("content-type", "").split(";", 1)[0].strip().lower()


def get_part(key: str, start: int, length: int) -> bytes:
    """`length` bytes of the file at `key` from `start` (fewer at its end)."""
    return _request("GET", key, headers={"Range": f"bytes={start}-{start + length - 1}"})


def delete(key: str) -> None:
    """Remove `key`; nothing happens if it isn't there."""
    _request("DELETE", key)


def list_keys(prefix: str) -> list[tuple[str, datetime]]:
    """Every key under `prefix` with when it was stored, 1000 per request."""
    found = []
    token = None
    while True:
        query = {"list-type": "2", "prefix": prefix}
        if token:
            query["continuation-token"] = token
        root = ElementTree.fromstring(_request("GET", query=query))
        for item in root.iter(f"{S3_XML}Contents"):
            key = item.findtext(f"{S3_XML}Key") or ""
            stored = item.findtext(f"{S3_XML}LastModified") or ""
            when = datetime.fromisoformat(stored.replace("Z", "+00:00"))
            found.append((key, when))
        if root.findtext(f"{S3_XML}IsTruncated") != "true":
            return found
        token = root.findtext(f"{S3_XML}NextContinuationToken")
        if not token:
            return found
