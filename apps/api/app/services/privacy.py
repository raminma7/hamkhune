"""Restricted access to personal data in the administration (Phase 5; owner's choice: masked everywhere, revealed one
value at a time by holders of `pii.reveal`, with an activity-log row)."""


def mask_email(email: str | None) -> str | None:
    """r***@y***.com: the first letter of the name and of the domain, and the top-level domain."""
    if not email:
        return email
    name, _, domain = email.partition("@")
    if not domain:
        return name[:1] + "***"
    host, dot, tld = domain.rpartition(".")
    if not dot:
        host, tld = domain, ""
    return f"{name[:1]}***@{host[:1]}***{'.' + tld if tld else ''}"


def mask_phone(phone: str | None) -> str | None:
    """Keeps a leading + and the last two digits."""
    if not phone:
        return phone
    digits = [c for c in phone if c.isdigit()]
    if len(digits) <= 2:
        return "***"
    return ("+" if phone.strip().startswith("+") else "") + "*** *** " + "".join(digits[-2:])


def mask_ip(ip: str | None) -> str | None:
    """The network part only: 203.0.113.x, or the first two groups of an IPv6 address."""
    if not ip:
        return ip
    if ":" in ip:
        parts = ip.split(":")
        return ":".join(parts[:2]) + ":…"
    parts = ip.split(".")
    return ".".join(parts[:3]) + ".x" if len(parts) == 4 else "…"
