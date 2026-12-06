"""R02 evaluator scaffold; separate algorithm, not independently approved evidence."""
from collections import Counter
from fractions import Fraction
from itertools import permutations, product
from math import comb, factorial, gcd
import json
import re

SCHEMA = "athena-riffle-candidate-v1"
MAX_OUTPUT = 8192
MAX_DIGITS = 1200


def validate_inputs(cards, riffles):
    if type(cards) is not int or not 1 <= cards <= 104:
        raise ValueError("invalid cards")
    if type(riffles) is not int or not 0 <= riffles <= 20:
        raise ValueError("invalid riffles")


def oracle(cards, riffles):
    """Inclusion-exclusion counts; sum positive excess over uniform."""
    validate_inputs(cards, riffles)
    a = 1 << riffles
    total = factorial(cards)
    denom = a ** cards
    mass = 0
    classes = 0
    excess = 0
    for d in range(cards):
        count = sum((-1)**k * comb(cards + 1, k) * (d + 1 - k)**cards
                    for k in range(d + 2))
        if count <= 0:
            raise ArithmeticError("invalid class count")
        top = a + cards - d - 1
        weight = comb(top, cards) if top >= cards else 0
        classes += count
        mass += count * weight
        excess += count * max(0, total * weight - denom)
    if classes != total or mass != denom:
        raise ArithmeticError("oracle mass mismatch")
    result = Fraction(excess, total * denom)
    if not 0 <= result <= 1:
        raise ArithmeticError("oracle range mismatch")
    return result


def enumerate_inverse(cards, riffles):
    """Tiny exact independent control, no Eulerian or binomial formula."""
    validate_inputs(cards, riffles)
    if cards > 6 or riffles > 2:
        raise ValueError("enumeration scope exceeded")
    a = 1 << riffles
    assignments = a ** cards
    total = factorial(cards)
    if assignments > 4096 or total > 720:
        raise ValueError("enumeration budget exceeded")
    counts = Counter()
    for labels in product(range(a), repeat=cards):
        order = tuple(sorted(range(cards), key=labels.__getitem__))
        counts[order] += 1
    if sum(counts.values()) != assignments:
        raise ArithmeticError("enumeration mass mismatch")
    absolute = sum(abs(counts[p] * total - assignments)
                   for p in permutations(range(cards)))
    return Fraction(absolute, 2 * total * assignments)


def _unique(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate field")
        obj[key] = value
    return obj


def _small_int(text):
    if not re.fullmatch(r"0|[1-9][0-9]{0,2}", text):
        raise ValueError("invalid integer field")
    return int(text)


def _reject_number(text):
    raise ValueError("unexpected numeric representation")


def _fraction_part(value):
    if (type(value) is not str or len(value) > MAX_DIGITS
            or not re.fullmatch(r"0|[1-9][0-9]*", value)):
        raise ValueError("invalid fraction part")
    return int(value)


def parse_candidate(output, cards, riffles):
    """Parse bounded untrusted bytes. Trusted expected inputs are external."""
    validate_inputs(cards, riffles)
    if type(output) is not bytes or len(output) > MAX_OUTPUT:
        raise ValueError("candidate output must be bounded bytes")
    try:
        obj = json.loads(output.decode("utf-8"), object_pairs_hook=_unique,
                         parse_int=_small_int, parse_float=_reject_number,
                         parse_constant=_reject_number)
    except (ValueError, RecursionError) as exc:
        raise ValueError("malformed candidate output") from exc
    if type(obj) is not dict or set(obj) != {
            "schema", "cards", "riffles", "numerator", "denominator"}:
        raise ValueError("unexpected record fields")
    if obj["schema"] != SCHEMA or type(obj["schema"]) is not str:
        raise ValueError("wrong schema")
    validate_inputs(obj["cards"], obj["riffles"])
    if (obj["cards"], obj["riffles"]) != (cards, riffles):
        raise ValueError("wrong input identity")
    n = _fraction_part(obj["numerator"])
    d = _fraction_part(obj["denominator"])
    if not 0 <= n <= d or d == 0 or gcd(n, d) != 1:
        raise ValueError("noncanonical or out-of-range fraction")
    return Fraction(n, d)


def verify_candidate(output, cards, riffles, *, exit_code):
    """Pure computation; caller must verify actual pins and process evidence."""
    validate_inputs(cards, riffles)
    if type(exit_code) is not int or exit_code != 0:
        return {"passed": False, "reason": "process_failure"}
    try:
        candidate = parse_candidate(output, cards, riffles)
    except ValueError:
        return {"passed": False, "reason": "invalid_candidate"}
    expected = oracle(cards, riffles)
    passed = candidate == expected
    return {"passed": passed, "reason": "exact_match" if passed else "wrong_fraction"}


def compare_rounded(exact, reference, decimal_places):
    """Compare exact fractions to a published rounded decimal; ties unresolved.

    This is not an exact-oracle acceptance replacement.
    """
    if type(exact) is not Fraction or not 0 <= exact <= 1:
        raise ValueError("invalid exact distance")
    if type(decimal_places) is not int or not 1 <= decimal_places <= 9:
        raise ValueError("invalid reference precision")
    if type(reference) is not str or not re.fullmatch(
            rf"(?:0|1)\.[0-9]{{{decimal_places}}}", reference):
        raise ValueError("reference must be a fixed decimal string")
    rounded = Fraction(reference)
    if not 0 <= rounded <= 1:
        raise ValueError("reference outside unit interval")
    error = abs(exact - rounded)
    half_unit = Fraction(1, 2 * 10**decimal_places)
    if error == half_unit:
        return "rounding_tie_review"
    return "within_rounding" if error < half_unit else "outside_rounding"
