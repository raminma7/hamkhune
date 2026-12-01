import io

import pytest
from PIL import Image

from tests.conftest import admin_client, client_with_role, member_client, new_client


def image_bytes(fmt: str = "PNG", size=(40, 30), gps: bool = False, trailing: bytes = b"") -> bytes:
    im = Image.new("RGB", size, (179, 18, 63))
    out = io.BytesIO()
    if gps:
        exif = Image.Exif()
        exif[0x010F] = "PhoneMaker"
        exif.get_ifd(0x8825)[2] = (35.0, 41.0, 0.0)  # GPSLatitude
        im.save(out, fmt, exif=exif)
    else:
        im.save(out, fmt)
    return out.getvalue() + trailing


PDF = (
    b"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
    b"2 0 obj << /Type /Pages /Kids [] /Count 0 >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n"
)


async def upload(c, data: bytes, name="photo.png", ctype="image/png", **fields):
    return await c.post("/api/media", files={"file": (name, data, ctype)}, data=fields)


@pytest.fixture
async def member():
    c = await member_client("owner@example.com")
    yield c
    await c.aclose()


async def test_guests_cannot_upload(client):
    r = await upload(client, image_bytes())
    assert r.status_code == 401


@pytest.mark.parametrize("fmt,mime", [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")])
async def test_images_are_accepted_and_cleaned(member, fmt, mime):
    data = image_bytes(fmt, gps=fmt != "PNG", trailing=b"<script>alert(1)</script>")
    r = await upload(member, data, name="../../etc/‮gpj.exe", ctype="text/html")
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["kind"] == "image" and m["mime"] == mime and (m["width"], m["height"]) == (40, 30)
    assert m["status"] == "published" and m["visibility"] == "public"
    assert "/" not in m["original_name"] and "‮" not in m["original_name"]
    f = await new_client().get(m["url"])
    assert f.status_code == 200
    assert f.headers["content-type"] == mime
    assert f.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in f.headers["content-security-policy"]
    assert f.headers["content-disposition"].startswith("inline")
    assert b"<script>" not in f.content
    with Image.open(io.BytesIO(f.content)) as im:
        assert im.format == fmt
        assert not im.getexif()  # no camera or GPS data left


@pytest.mark.parametrize(
    "data",
    [
        b"<html><script>alert(1)</script></html>",
        b"GIF89a" + b"\x00" * 50,
        b"\xff\xd8\xff\xe0" + b"not really a jpeg" * 10,
        b"%PDF-1.4 no end marker",
        b"",
    ],
)
async def test_disguised_or_broken_files_are_refused(member, data):
    r = await upload(member, data, name="photo.jpg", ctype="image/jpeg")
    assert r.status_code == 422
    assert r.json()["detail"]["code"] in ("unsupported_file", "invalid_input")


@pytest.mark.parametrize("token", [b"/JavaScript", b"/JS", b"/Launch", b"/EmbeddedFile", b"/OpenAction", b"/J#61vaScript"])
async def test_pdfs_with_active_content_are_refused(member, token):
    data = PDF.replace(b"/Type /Catalog", b"/Type /Catalog " + token + b" (app.alert(1))")
    r = await upload(member, data, name="menu.pdf", ctype="application/pdf")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "unsafe_file"


async def test_pdfs_are_private_downloads(member):
    r = await upload(member, PDF, name="منو.pdf", ctype="application/pdf", visibility="public")
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["kind"] == "document" and m["visibility"] == "private" and m["original_name"] == "منو.pdf"
    f = await member.get(m["url"])
    assert f.status_code == 200 and f.headers["content-disposition"].startswith("attachment")
    # Nobody else sees a private file; it looks like a missing one.
    assert (await new_client().get(m["url"])).status_code == 404
    other = await member_client("other@example.com")
    assert (await other.get(m["url"])).status_code == 404
    assert (await other.get(f"/api/media/{m['id']}")).status_code == 404
    # A media manager does.
    mod = await client_with_role("mod@example.com", "moderator")
    assert (await mod.get(m["url"])).status_code == 200
    r = await member.patch(f"/api/media/{m['id']}", json={"visibility": "public"})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "document_private"
    await other.aclose()
    await mod.aclose()


async def test_only_the_owner_changes_or_deletes(member):
    m = (await upload(member, image_bytes())).json()
    other = await member_client("other@example.com")
    assert (await other.patch(f"/api/media/{m['id']}", json={"alt_en": "x"})).status_code == 404
    assert (await other.delete(f"/api/media/{m['id']}")).status_code == 404
    assert (await other.post(f"/api/media/{m['id']}/status", json={"status": "archived"})).status_code == 404
    assert (await other.get("/api/me/media")).json()["total"] == 0
    r = await member.patch(f"/api/media/{m['id']}", json={"alt_en": " A red square ", "alt_fa": "یک مربع قرمز"})
    assert r.status_code == 200 and r.json()["alt_en"] == "A red square"
    mine = (await member.get("/api/me/media")).json()
    assert mine["total"] == 1 and mine["used_bytes"] == m["size"]
    assert (await member.delete(f"/api/media/{m['id']}")).status_code == 204
    assert (await new_client().get(m["url"])).status_code == 404
    await other.aclose()


async def test_size_limit_and_quota(member):
    admin = await admin_client()
    await admin.put("/api/admin/settings", json={"values": {"media.max_upload_mb": 1, "media.user_quota_mb": 1}})
    big = image_bytes(size=(10, 10)) + b"\x00" * (1024 * 1024 + 10)
    r = await upload(member, big)
    assert r.status_code == 413 and r.json()["detail"]["code"] == "file_too_large"
    noisy = Image.effect_noise((600, 600), 100).convert("RGB")
    buf = io.BytesIO()
    noisy.save(buf, "PNG")
    assert buf.tell() < 1024 * 1024
    assert (await upload(member, buf.getvalue())).status_code == 201
    r = await upload(member, buf.getvalue())
    assert r.status_code == 413 and r.json()["detail"]["code"] == "quota_exceeded"
    await admin.aclose()


async def test_admin_media_list_shows_uploader(member):
    await upload(member, image_bytes())
    m = await member_client("plain@example.com")
    assert (await m.get("/api/admin/media")).status_code == 403
    admin = await admin_client()
    items = (await admin.get("/api/admin/media?q=owner@")).json()["items"]
    assert len(items) == 1 and items[0]["owner_email"] == "owner@example.com"
    assert (await admin.delete(f"/api/admin/media/{items[0]['id']}")).status_code == 204
    log = (await admin.get("/api/admin/audit?action=media.deleted")).json()["items"]
    assert log[0]["data"]["by_admin"] is True
    await admin.aclose()
    await m.aclose()
