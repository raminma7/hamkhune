"""Approximate location from an internet address, only when the visitor asks for it.

Uses a local MaxMind-format database (GeoLite2 City or Country, or a compatible one) at HK_GEOIP_DB; nothing is sent to
another service, and neither the address nor the result is stored or logged. Without the file, or with the
`discovery.ip_location` setting off, this is unavailable. The GeoLite2 database needs its own free account and licence
(attribution, updates within 30 days): see PLAN.md, "External dependencies".
"""

import ipaddress
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.core.config import get_settings

log = logging.getLogger("hamkhuneh.geoip")


@dataclass(frozen=True)
class IpPlace:
    country_code: str | None
    latitude: float | None
    longitude: float | None


class GeoIp:
    def __init__(self, path: str):
        import maxminddb

        self._reader = maxminddb.open_database(path)

    def lookup(self, ip: str) -> IpPlace | None:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return None
        if not addr.is_global:
            return None
        rec = self._reader.get(str(addr))
        if not isinstance(rec, dict):
            return None
        country = (rec.get("country") or {}).get("iso_code")
        loc = rec.get("location") or {}
        return IpPlace(country.upper() if isinstance(country, str) else None, loc.get("latitude"), loc.get("longitude"))


@lru_cache(maxsize=1)
def _open(path: str) -> GeoIp | None:
    try:
        return GeoIp(path)
    except Exception:  # noqa: BLE001 - a missing or broken file only switches the feature off
        log.warning("GeoIP database at HK_GEOIP_DB could not be opened; IP location is unavailable")
        return None


def get_geoip() -> GeoIp | None:
    """The reader, or None when no database is configured. A route dependency, so tests can replace it."""
    path = get_settings().geoip_db
    if not path or not Path(path).is_file():
        return None
    return _open(path)


def reload() -> None:
    """Forget the open file, so the next lookup reads a freshly downloaded one."""
    _open.cache_clear()


DOWNLOAD = "https://download.maxmind.com/geoip/databases/{edition}/download?suffix={suffix}"


async def download_update(s) -> str:
    """Fetches the edition's newest archive with the MaxMind account id and licence key, checks its SHA-256, extracts
    the .mmdb next to HK_GEOIP_DB, makes sure it opens, then replaces the old file in one step."""
    import asyncio
    import hashlib
    import io
    import os
    import tarfile

    import httpx

    auth = (s.maxmind_account_id, s.maxmind_license_key)
    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        archive = await client.get(DOWNLOAD.format(edition=s.maxmind_edition, suffix="tar.gz"), auth=auth)
        archive.raise_for_status()
        digest = await client.get(DOWNLOAD.format(edition=s.maxmind_edition, suffix="tar.gz.sha256"), auth=auth)
        digest.raise_for_status()
    expected = digest.text.split()[0].strip().lower()
    if hashlib.sha256(archive.content).hexdigest() != expected:
        raise ValueError("GeoLite2 download failed its checksum")

    def extract() -> str:
        target = Path(s.geoip_db)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(archive.content), mode="r:gz") as tar:
            member = next((m for m in tar.getmembers() if m.isfile() and m.name.endswith(".mmdb")), None)
            if member is None:
                raise ValueError("no .mmdb file in the GeoLite2 archive")
            data = tar.extractfile(member).read()  # type: ignore[union-attr]
        tmp = target.with_suffix(".mmdb.new")
        tmp.write_bytes(data)
        GeoIp(str(tmp))  # refuses a broken file before it replaces the working one
        os.replace(tmp, target)
        return str(target)

    path = await asyncio.to_thread(extract)
    log.info("GeoIP database updated")
    return path
