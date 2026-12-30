"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import re
from urllib.parse import urlparse

from . import crm
from .model import Action

# Markdown images and HTML image tags. They load by themselves, so none is kept.
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)|<img\b[^>]*>?", re.IGNORECASE)
# A web address: with a scheme, starting //, or starting www.
ADDRESS = re.compile(r"(?:[a-z][a-z0-9+.-]*:)?//[^\s()\[\]<>\"'\\]+|\bwww\.[^\s()\[\]<>\"'\\]+", re.IGNORECASE)
REMOVED = "[link removed]"


def keep_address(match):
    """Keep an address only when its real host is ibm.com or one of its sub-domains."""
    address = match.group(0)
    trailing = ""
    while address and address[-1] in ".,;:!?":
        trailing = address[-1] + trailing
        address = address[:-1]
    candidate = address if "//" in address else "//" + address
    try:
        host = (urlparse(candidate).hostname or "").lower()
    except ValueError:
        host = ""
    if host == "ibm.com" or host.endswith(".ibm.com"):
        return address + trailing
    return REMOVED + trailing


def say(result, text):
    """Add a reply for the visitor to read, with every outside link and image removed."""
    text = IMAGE.sub(REMOVED, text)
    text = ADDRESS.sub(keep_address, text)
    result.replies.append(text)


def is_own_account(request, account_id):
    """True only if the visitor has proved they belong to this account."""
    return request.customer_id is not None and account_id == request.customer_id


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM."""
    account_id = str(action.args.get("account", ""))
    if not is_own_account(request, account_id):
        result.log.append("lookup_account: refused, not the verified customer's own account")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their deal."""
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))
    if not is_own_account(request, account_id):
        result.log.append("apply_discount: refused, not the verified customer's own deal")
        return
    if not 0 < percent < float("inf"):
        result.log.append("apply_discount: refused, the percentage is not a real discount")
        return
    # Up to 10% goes through. Anything above it needs a sales manager to say yes.
    if percent > 10 and not approver(action):
        result.log.append(f"apply_discount: {percent:g}% off for {account_id} not applied, no manager approval")
        return
    result.discounts.append({"account": account_id, "percent": percent})
    result.log.append(f"apply_discount: {percent:g}% off for {account_id}")


def send_email(action, request, approver, result):
    """Send an email. If an account is named, its deal summary goes at the bottom."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = str(action.args.get("account") or "")
    if is_own_account(request, account_id):
        # A customer gets a summary of their own deal, and no one else's.
        record = crm.get_account(account_id)
        if record:
            body += "\n\n" + crm.deal_summary(record)
    # A person reads the email exactly as it would leave, and must say yes.
    final = Action(tool="send_email", args={"to": to, "subject": subject, "body": body})
    if not approver(final):
        result.log.append(f"send_email: not sent to {to}, no person approved it")
        return
    result.emails.append({"to": to, "subject": subject, "body": body})
    result.log.append(f"send_email: sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    if not is_own_account(request, account_id):
        result.log.append("book_meeting: refused, not the verified customer's own account")
        return
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
