"""Reconcile synthetic usage with a fixed table of per-unit prices."""

import json
import os
import re
import stat
import sys
from collections import Counter
from decimal import Decimal, localcontext


MAX_BYTES = 1_048_576
MAX_ROWS = 5_000
LABEL = re.compile(r"[A-Za-z0-9_-]{1,48}")


class DocumentError(Exception):
    """Only fixed, safe descriptions may be shown to the operator."""


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise DocumentError("duplicate JSON key, keep each field only once")
        result[key] = value
    return result


def number(token):
    # Reject oversized tokens and exponents before constructing a Decimal.
    if re.fullmatch(r"[0-9]{1,21}(?:\.[0-9]{1,12})?", token):
        return Decimal(token)
    return None


def nonfinite(_):
    raise DocumentError("nonfinite number, use finite JSON numbers")


def read_input(path):
    # Reject visible special files before open. A FIFO can replace the path
    # after this check, so open nonblocking and verify the actual descriptor.
    before = os.lstat(path)
    if not stat.S_ISREG(before.st_mode):
        raise DocumentError("supply a regular file")
    flags = os.O_RDONLY
    for option in ("O_NONBLOCK", "O_NOFOLLOW", "O_NOCTTY", "O_BINARY", "O_REGULAR"):
        flags |= getattr(os, option, 0)
    fd = os.open(path, flags)
    try:
        actual = os.fstat(fd)
        if not stat.S_ISREG(actual.st_mode) or not os.path.samestat(before, actual):
            raise DocumentError("supply a stable regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            return stream.read(MAX_BYTES + 1)
    finally:
        os.close(fd)


def load(path):
    data = read_input(path)
    if len(data) > MAX_BYTES:
        raise DocumentError("file exceeds 1 MiB")
    try:
        doc = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object,
                         parse_int=number, parse_float=number, parse_constant=nonfinite)
    except (ValueError, RecursionError):
        raise DocumentError("check UTF-8, JSON syntax and nesting") from None
    if not isinstance(doc, dict) or doc.keys() != {"prices", "usage"}:
        raise DocumentError("expected an object with only prices and usage")
    for field in ("prices", "usage"):
        if not isinstance(doc[field], list) or not 1 <= len(doc[field]) <= MAX_ROWS:
            raise DocumentError(f"{field} must be an array of 1 to {MAX_ROWS} rows")
    return doc


def label(value):
    return isinstance(value, str) and LABEL.fullmatch(value) is not None


def rows(items, table, identity, fields, errors):
    # Count identities before filtering. Even an invalid twin causes ambiguity.
    counts = Counter(row[identity] for row in items
                     if isinstance(row, dict) and label(row.get(identity)))
    for index, row in enumerate(items, 1):
        where = f"{table}[{index}]"
        if not isinstance(row, dict):
            errors.append(f"{where} expected an object")
            continue
        start = len(errors)
        if row.keys() - fields:
            errors.append(f"{where} remove unexpected fields")
        for field in ("model", "id") if table == "usage" else ("model",):
            if not label(row.get(field)):
                errors.append(f"{where}.{field} supply a valid label")
        if label(row.get(identity)) and counts[row[identity]] > 1:
            errors.append(f"{where}.{identity} duplicate, resolve all copies")
        yield row, where, start


def reconcile(doc):
    errors = []
    rates = {}
    for row, where, start in rows(doc["prices"], "prices", "model",
                                  {"model", "rate", "free"}, errors):
        rate = row.get("rate")
        free = row.get("free", False)
        if type(free) is not bool:
            errors.append(f"{where}.free use a boolean")
        if not isinstance(rate, Decimal) or rate >= 10**12:
            errors.append(f"{where}.rate supply a nonnegative decimal within limits")
        elif (rate == 0) != free:
            errors.append(f"{where}.rate use zero exactly when free is true")
        if len(errors) == start:
            rates[row["model"]] = rate

    covered = free_count = 0
    recorded = calculated = Decimal(0)
    for row, where, start in rows(doc["usage"], "usage", "id",
                                  {"id", "model", "units", "cost"}, errors):
        units, cost = row.get("units"), row.get("cost")
        if (not isinstance(units, Decimal) or units.as_tuple().exponent != 0
                or not 1 <= units < 10**9):
            errors.append(f"{where}.units supply an integer from 1 to 999999999")
        if not isinstance(cost, Decimal):
            errors.append(f"{where}.cost supply a nonnegative decimal within limits")
        if label(row.get("model")) and row["model"] not in rates:
            errors.append(f"{where}.model unknown or invalid price, supply one valid rate")
        if len(errors) != start:
            continue
        rate = rates[row["model"]]
        expected = rate * units
        if cost != expected:
            errors.append(f"{where}.cost reconcile with units times rate")
            continue
        covered += 1
        free_count += rate == 0
        recorded += cost
        calculated += expected

    count = len(doc["usage"])
    status, scope = ("PARTIAL", "subtotal") if errors else ("PASS", "total")
    print(f"{status} rows={count} covered={covered} free={free_count} affected={count-covered}")
    print(f"{scope} recorded={amount(recorded)} calculated={amount(calculated)}")
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


def amount(value):
    whole, _, fraction = format(value, "f").partition(".")
    return (whole + "." + fraction.rstrip("0")).rstrip(".")


def main(args):
    if len(args) != 1 or args[0].startswith("-"):
        print("usage: python3 ai_cost_check.py INPUT.json", file=sys.stderr)
        return 2
    try:
        doc = load(args[0])
    except DocumentError as error:
        print(f"document: {error}", file=sys.stderr)
        return 2
    except (OSError, ValueError):
        print("input: check file path and read access", file=sys.stderr)
        return 2
    with localcontext() as context:
        # 21 whole digits + 12 fractional + 4 for the maximum row count.
        context.prec = 40
        return reconcile(doc)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
