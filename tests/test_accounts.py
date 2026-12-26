"""Account storage and sign-in checks."""

from concurrent.futures import ThreadPoolExecutor
from stat import S_IMODE
from threading import Barrier

import pytest
from argon2 import PasswordHasher
from sqlalchemy import select

from wardline import access, models
from wardline.models import open_database


@pytest.mark.parametrize("existing", [False, True])
def test_database_is_private(database, existing):
    """New and reopened databases must be accessible only to the owner."""
    if existing:
        database.parent.mkdir()
        database.parent.chmod(0o755)
        database.touch()
        database.chmod(0o644)

    open_database(database)
    assert S_IMODE(database.parent.stat().st_mode) == 0o700
    assert S_IMODE(database.stat().st_mode) == 0o600


def test_database_rejects_file_links(database, tmp_path):
    """Opening storage must leave a linked file alone."""
    database.parent.mkdir()
    target = tmp_path / "other.db"
    target.touch()
    database.symlink_to(target)
    with pytest.raises(ValueError):
        open_database(database)
    assert target.read_bytes() == b""


MONA = {
    "name": "Mona Adel",
    "email": "mona.adel@nilecrest.example",
    "password": "practice",
    "account_id": "001000000000000001",
    "customer": "Nile Crest Hospital",
    "branch": "Cairo",
    "product": "PACS",
    "version": "5.0.3.1123",
}


def test_saved_account(database, sessions):
    """Reopen the file and verify all fields and the stored password hash."""
    with sessions.begin() as session:
        person_id = access.add_person(session, **MONA).id
    assert b"practice" not in database.read_bytes()
    with open_database(database)() as session:
        person = session.get(models.Person, person_id)
        assert person.name == "Mona Adel"
        assert person.email == "mona.adel@nilecrest.example"
        assert person.account_id == "001000000000000001"
        assert person.customer == "Nile Crest Hospital"
        assert person.branch == "Cairo"
        assert person.product == "PACS"
        assert person.version == "5.0.3.1123"
        assert PasswordHasher().verify(person.password_hash, "practice")


@pytest.mark.parametrize("name", ["منى عادل", "a" * 80])
def test_save_without_version(sessions, name):
    """Allow an empty version and preserve valid names and email addresses."""
    email = "A" * 78 + "@b"
    with sessions.begin() as session:
        access.add_person(
            session, **(MONA | {"name": name, "email": email, "version": ""})
        )
    with sessions() as session:
        person = session.scalars(select(models.Person)).one()
        assert person.name == name
        assert person.email == email
        assert person.version == ""


def test_duplicate_email(sessions):
    """Changing case must not create a second account."""
    with sessions.begin() as session:
        access.add_person(session, **MONA)
        with pytest.raises(access.FieldError) as error:
            access.add_person(session, **(MONA | {"email": MONA["email"].upper()}))
        assert error.value.field == "email"
        assert error.value.message == "This email already has an account."


def test_simultaneous_signups(sessions):
    """Concurrent transactions must produce one account and one field error."""
    ready = Barrier(2)

    def sign_up(email):
        """Start both attempts together in independent sessions."""
        with sessions.begin() as session:
            ready.wait(timeout=5)
            try:
                access.add_person(session, **(MONA | {"email": email}))
            except access.FieldError as error:
                return error.field, error.message
            return "saved"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(sign_up, ["new@example.org"] * 2))
    assert "saved" in results
    assert ("email", "This email already has an account.") in results
    with sessions() as session:
        assert session.scalars(select(models.Person)).one().email == "new@example.org"


@pytest.mark.parametrize(
    "name", ["", "   ", "a" * 81, pytest.param("م" * 10000, id="long")]
)
def test_invalid_name(sessions, name):
    """Reject blank and overlong names."""
    with sessions.begin() as session, pytest.raises(access.FieldError) as error:
        access.add_person(session, **(MONA | {"name": name}))
    assert error.value.field == "name"
    assert error.value.message == "Enter your full name, up to 80 characters."


@pytest.mark.parametrize(
    "email",
    [
        "",
        "mona",
        "mona@",
        "@b",
        "a@@b",
        "a b@c.example",
        "a@b\n",
        "a" * 79 + "@b",
        pytest.param("é" * 10000 + "@b", id="long"),
    ],
)
def test_invalid_email(sessions, email):
    """Require one separator, both parts, no whitespace and at most 80 characters."""
    with sessions.begin() as session, pytest.raises(access.FieldError) as error:
        access.add_person(session, **(MONA | {"email": email}))
    assert error.value.field == "email"
    assert error.value.message == "Enter a work email, up to 80 characters."


@pytest.mark.parametrize(
    "password", ["", "1234567", "م" * 7], ids=["empty", "seven", "arabic"]
)
def test_short_password(sessions, password):
    """Reject passwords below eight characters."""
    with sessions.begin() as session, pytest.raises(access.FieldError) as error:
        access.add_person(session, **(MONA | {"password": password}))
    assert error.value.field == "password"
    assert error.value.message == "Use at least 8 characters."


def test_repeated_signup_preserves_account(sessions):
    """Reject case variants across sessions without replacing the original account."""
    original = MONA | {"name": "Élodie عادل", "email": "Élodie@nilecrest.example"}
    del original["version"]
    with sessions.begin() as session:
        person_id = access.add_person(session, **original).id

    for email in (original["email"].lower(), original["email"].upper()):
        retry = MONA | {"email": email, "password": "different", "product": "RIS"}
        with sessions.begin() as session, pytest.raises(access.FieldError) as error:
            access.add_person(session, **retry)
        assert error.value.field == "email"
        assert error.value.message == "This email already has an account."

    with sessions() as session:
        person = access.check_password(session, original["email"].lower(), "practice")
        assert person.id == person_id
        assert person.name == original["name"]
        assert person.email == original["email"]
        assert person.product == "PACS"
        assert not person.version


def test_long_password(sessions):
    """Require the last character of a long password on every sign-in."""
    password = "مé" * 5000
    with sessions.begin() as session:
        person_id = access.add_person(session, **(MONA | {"password": password})).id
    with sessions() as session:
        assert access.check_password(session, MONA["email"], password[:-1]) is None
        assert access.check_password(session, MONA["email"], password).id == person_id


def test_sign_in_ignores_email_case(sessions):
    """Find the right account even when the sign-in email is capitalized."""
    with sessions.begin() as session:
        person_id = access.add_person(session, **MONA).id
    with sessions() as session:
        person = access.check_password(
            session, "MONA.ADEL@NILECREST.EXAMPLE", "practice"
        )
        assert person.id == person_id
        assert person.name == "Mona Adel"


@pytest.mark.parametrize(
    "email,password",
    [
        (MONA["email"], "incorrect"),
        ("unknown@example.org", "practice"),
        (MONA["email"], ""),
        ("", "practice"),
    ],
    ids=["wrong-password", "unknown-email", "empty-password", "empty-email"],
)
def test_failed_sign_in_verifies_once(sessions, monkeypatch, email, password):
    """Count real Argon2 checks for both ways a sign-in can fail."""
    with sessions.begin() as session:
        access.add_person(session, **MONA)

    verify = PasswordHasher.verify
    checks = 0

    def count_verify(self, *args, **kwargs):
        """Count each verification while preserving its result or exception."""
        nonlocal checks
        checks += 1
        return verify(self, *args, **kwargs)

    monkeypatch.setattr(PasswordHasher, "verify", count_verify)
    with sessions() as session:
        assert access.check_password(session, email, password) is None
    assert checks == 1
