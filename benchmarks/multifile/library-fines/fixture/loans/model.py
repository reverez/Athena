from collections import namedtuple

from .dates import parse_date

Loan = namedtuple("Loan", "item borrower kind due returned")


def make_loan(item, borrower, kind, due, returned=None):
    """Build a Loan; due/returned are 'YYYY-MM-DD' strings, returned None while the item is out."""
    return Loan(item, borrower, kind, parse_date(due), parse_date(returned) if returned else None)
