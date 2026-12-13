from uuid import uuid4

from voice_notes.presentation.cookies import read_user
from voice_notes.presentation.cookies import sign_user


def test_signed_cookie_roundtrip() -> None:
    user_id = uuid4()
    token = sign_user(user_id, "secret")
    assert read_user(token, "secret") == user_id


def test_tampered_cookie_is_rejected() -> None:
    user_id = uuid4()
    token = sign_user(user_id, "secret")
    raw, _, mac = token.rpartition(".")
    flipped = f"{raw}.{mac[:-1]}{'0' if mac[-1] != '0' else '1'}"
    assert read_user(flipped, "secret") is None
    assert read_user(token, "other") is None
    assert read_user("not-a-cookie", "secret") is None
