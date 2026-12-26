"""Accounts and passwords."""

import re
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from wardline.models import Person

_hasher = PasswordHasher()
_dummy_hash = _hasher.hash(secrets.token_urlsafe())


class FieldError(ValueError):
    """A validation message for one sign-up field."""

    def __init__(self, field: str, message: str):
        """Identify the field that needs correction."""
        super().__init__(message)
        self.field = field
        self.message = message


def add_person(
    session: Session,
    name: str,
    email: str,
    password: str,
    account_id: str,
    customer: str,
    branch: str,
    product: str,
    version: str | None = "",
) -> Person:
    """Save a person without replacing a concurrent sign-up."""
    if not name.strip() or len(name) > 80:
        raise FieldError("name", "Enter your full name, up to 80 characters.")
    if len(email) > 80 or not re.fullmatch(r"[^@\s]+@[^@\s]+", email):
        raise FieldError("email", "Enter a work email, up to 80 characters.")
    if len(password) < 8:
        raise FieldError("password", "Use at least 8 characters.")

    statement = (
        insert(Person)
        .values(
            name=name,
            email=email,
            _email_key=email.casefold(),
            password_hash=_hasher.hash(password),
            account_id=account_id,
            customer=customer,
            branch=branch,
            product=product,
            version=version,
        )
        .on_conflict_do_nothing(index_elements=[Person._email_key])
        .returning(Person)
    )
    person = session.scalar(statement)
    if person is None:
        raise FieldError("email", "This email already has an account.")
    return person


def check_password(session: Session, email: str, password: str) -> Person | None:
    """Perform one Argon2 verification even for an unknown email."""
    person = session.scalar(select(Person).where(Person._email_key == email.casefold()))
    try:
        _hasher.verify(person.password_hash if person else _dummy_hash, password)
    except VerifyMismatchError:
        return None
    return person
