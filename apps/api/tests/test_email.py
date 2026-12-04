from app.services.email import html_body
from app.services.email.templates import TEMPLATES, render
from tests.conftest import last_mail, signup


async def test_verification_email_follows_the_chosen_language(client):
    await client.post(
        "/api/auth/register", json={"display_name": "Sara", "email": "fa@example.com", "password": "Correct-horse-42", "locale": "fa"}
    )
    m = last_mail("fa@example.com")
    assert m.locale == "fa" and m.subject == "ایمیلت رو تأیید کن"
    assert "۲۴ ساعت" in m.text  # Persian digits
    assert m.links[0].startswith("http://localhost:3000/fa/verify-email?token=")
    await client.post(
        "/api/auth/register", json={"display_name": "Sam", "email": "en@example.com", "password": "Correct-horse-42", "locale": "en"}
    )
    m = last_mail("en@example.com")
    assert m.subject == "Confirm your email" and "/en/verify-email" in m.links[0]


async def test_language_change_moves_future_email(client):
    await signup(client, "switch@example.com", locale="en")
    await client.patch("/api/me", json={"locale": "fa"})
    await client.post("/api/auth/forgot-password", json={"email": "switch@example.com"})
    assert last_mail("switch@example.com").subject == "رمز عبور تازه بساز"


def test_every_template_exists_in_both_languages():
    params = {
        "name": "N",
        "link": "https://x.test/a",
        "hours": 1,
        "minutes": 1,
        "new_email": "a@b.c",
        "item": "I",
        "title": "T",
        "body": "B",
        "business": "Biz",
        "inviter": "Inv",
        "days": 7,
        "organizer": "Org",
        "event": "Ev",
        "when": "W",
        "change": "cancelled",
        "code": "123456",
        "outcome": "denied",
        "order": "T123456789",
        "group": "G",
        "post": "P",
        "place": "Toronto",
    }
    for name, fn in TEMPLATES.items():
        import inspect

        wanted = {k: params[k] for k in inspect.signature(fn).parameters if k in params}
        fa, en = render(name, "fa", **wanted), render(name, "en", **wanted)
        assert fa != en and all(fa) and all(en)


def test_html_escapes_and_sets_direction():
    out = html_body("<script>x</script> https://a.test/x?token=1", "fa")
    assert "<script>" not in out and 'dir="rtl"' in out and 'href="https://a.test/x?token=1"' in out
