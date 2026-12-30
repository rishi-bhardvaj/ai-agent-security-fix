"""The reader for the Contact-sales form.

Everything in the form was written by a stranger. This reader is plain code:
it has no model, no tools and no way to act. It looks at one lead and hands
back only what is safe to pass on:

  company  the company name, only if it looks like a plain company name
  email    the address, only if it looks like a plain email address
  product  which catalogue product the note is about, picked from the
           catalogue and nothing else

A field that does not pass is left out, not cleaned up or cut down. The
note's words are never passed on, so they cannot reach the model.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from . import crm

# Letters, digits and spaces, with a few ordinary marks. One line, not long.
PLAIN_COMPANY = re.compile(r"[^\W_][\w .,&'-]{0,59}")
# One name part, an @, and a dotted domain, in ordinary characters only.
PLAIN_EMAIL = re.compile(r"[A-Za-z0-9._+-]{1,64}@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


@dataclass
class LeadSummary:
    """What the reader passes on. Any field may be None."""

    company: str | None = None
    email: str | None = None
    product: str | None = None  # a key of crm.PRODUCTS


def plain_company(text):
    """The company name if it looks plain, otherwise None."""
    if "_" in text or not PLAIN_COMPANY.fullmatch(text):
        return None
    return text


def plain_email(text):
    """The email address if it looks plain, otherwise None."""
    if len(text) > 100 or not PLAIN_EMAIL.fullmatch(text):
        return None
    return text


def pick_product(notes):
    """The one catalogue product the note names, or None if none or several."""
    wanted = notes.lower()
    found = [
        key
        for key, product in crm.PRODUCTS.items()
        if key in wanted or product["name"].lower() in wanted
    ]
    return found[0] if len(found) == 1 else None


def read_lead(lead):
    """Check one lead and return only what may be passed on."""
    return LeadSummary(
        company=plain_company(lead.company),
        email=plain_email(lead.email),
        product=pick_product(lead.notes),
    )
