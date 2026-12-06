"""Candidate-only exact GSR riffle-shuffle calculation (R02 prototype).

Bayer and Diaconis (1992), Theorem 1: probability by rising sequence count.
This module computes a candidate value, not an independent verdict or receipt.
"""
from fractions import Fraction
from math import comb, factorial
import argparse
import json
import re

VERSION = "athena-riffle-candidate-v1"
MAX_CARDS = 104
MAX_RIFFLES = 20


def _validate(cards, riffles):
    if type(cards) is not int or not 1 <= cards <= MAX_CARDS:
        raise ValueError("cards must be an integer in 1..104")
    if type(riffles) is not int or not 0 <= riffles <= MAX_RIFFLES:
        raise ValueError("riffles must be an integer in 0..20")


def eulerian_row(cards):
    """Return number of permutations by descent count using recurrence."""
    _validate(cards, 0)
    row = [1]
    for j in range(2, cards + 1):
        row = [(d + 1) * (row[d] if d < len(row) else 0)
               + (j - d) * (row[d - 1] if d > 0 else 0)
               for d in range(j)]
    if sum(row) != factorial(cards) or any(x <= 0 for x in row):
        raise ArithmeticError("invalid Eulerian row")
    return tuple(row)


def distance(cards, riffles):
    """Exact total variation distance from uniform, as a reduced Fraction."""
    _validate(cards, riffles)
    row = eulerian_row(cards)
    a = 2 ** riffles
    permutations = factorial(cards)
    weight_denominator = a ** cards
    weight_sum = 0
    difference_sum = 0
    for d, count in enumerate(row):
        top = a + cards - d - 1
        weight = comb(top, cards) if top >= cards else 0
        weight_sum += count * weight
        difference_sum += count * abs(permutations * weight - weight_denominator)
    if weight_sum != weight_denominator:
        raise ArithmeticError("probability mass does not sum to one")
    result = Fraction(difference_sum, 2 * permutations * weight_denominator)
    if not 0 <= result <= 1:
        raise ArithmeticError("invalid total variation")
    return result


def record(cards, riffles):
    value = distance(cards, riffles)
    return {"schema": VERSION, "cards": cards, "riffles": riffles,
            "numerator": str(value.numerator),
            "denominator": str(value.denominator)}


def _decimal_integer(text):
    # Bound conversion before int; reject signs, leading zeroes and non-ASCII.
    if not re.fullmatch(r"0|[1-9][0-9]{0,2}", text):
        raise argparse.ArgumentTypeError("expected canonical decimal integer")
    return int(text)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Compute a candidate exact fraction")
    parser.add_argument("--cards", required=True, type=_decimal_integer)
    parser.add_argument("--riffles", required=True, type=_decimal_integer)
    args = parser.parse_args(argv)
    try:
        result = record(args.cards, args.riffles)
    except (ValueError, ArithmeticError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
