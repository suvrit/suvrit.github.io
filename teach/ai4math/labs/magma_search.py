#!/usr/bin/env python3
"""Find finite countermodels to implications between magma laws.

    python3 magma_search.py search E4 E5 --order 2 --seed 7 > run.json
    python3 magma_search.py replay run.json

A magma on {0, ..., n-1} is given by its operation table, with x ⋄ y at
table[x][y]. The Equational Theories Project numbers the laws below:
https://teorth.github.io/equational_theories/blueprint/subgraph-eq.html
E1286 and a linear countermodel are in Example 5.2 of the project paper:
https://arxiv.org/html/2512.07087v1#S5.SS2
"""

import argparse
import json
import random
from itertools import product


def eq1286(table, x, y):
    """x = y ⋄ (((x ⋄ y) ⋄ x) ⋄ y)."""
    xy = table[x][y]
    xyx = table[xy][x]
    return x == table[y][table[xyx][y]]


# Each predicate is universally quantified over the listed variables.
LAWS = {
    "E2": ("xy", lambda t, x, y: x == y),
    "E3": ("x", lambda t, x: x == t[x][x]),
    "E4": ("xy", lambda t, x, y: x == t[x][y]),
    "E5": ("xy", lambda t, x, y: x == t[y][x]),
    "E1286": ("xy", eq1286),
    "assoc": ("xyz", lambda t, x, y, z: t[t[x][y]][z] == t[x][t[y][z]]),
}


def violations(table, law):
    variables, holds = LAWS[law]
    for values in product(range(len(table)), repeat=len(variables)):
        if not holds(table, *values):
            yield values


def propose_table(rng, order, elites):
    if not elites:
        return [[rng.randrange(order) for _ in range(order)] for _ in range(order)]

    # Each cell has one vote for each possible value, plus one per elite.
    # This smoothing keeps every finite table reachable.
    table = []
    for row in range(order):
        new_row = []
        for col in range(order):
            votes = list(range(order)) + [elite[row][col] for elite in elites]
            new_row.append(rng.choice(votes))
        table.append(new_row)
    return table


def search(args):
    rng = random.Random(args.seed)
    log = dict(premise=args.premise, conclusion=args.conclusion, order=args.order,
               strategy=args.strategy, seed=args.seed, budget=args.budget,
               tried=0, status="unknown", batches=[])
    elites = []
    # The affine family has exactly order^2 coefficient pairs in this parameterization.
    limit = min(args.order ** 2, args.budget) if args.strategy == "affine" else args.budget
    while log["tried"] < limit:
        batch = []
        for _ in range(min(16, limit - log["tried"])):
            if args.strategy == "affine":
                a, b = divmod(log["tried"], args.order)
                table = [[(a * x + b * y) % args.order for y in range(args.order)]
                         for x in range(args.order)]
            else:
                table = propose_table(rng, args.order, elites)
            misses = sum(1 for _ in violations(table, args.premise))
            failure = next(violations(table, args.conclusion), None)
            # Prefer fewer false premise instances, then a violated conclusion.
            batch.append(((misses, failure is None), table))
            log["tried"] += 1
            if misses == 0 and failure is not None:
                variables, _ = LAWS[args.conclusion]
                log.update(status="witness", table=table, valuation=dict(zip(variables, failure)))
                if args.strategy == "affine":
                    log["coefficients"] = {"a": a, "b": b}
                break
        batch.sort(key=lambda candidate: candidate[0])
        log["batches"].append({"through": log["tried"], "fewest_premise_violations": batch[0][0][0]})
        if log["status"] == "witness":
            break
        if args.strategy == "elite":
            elites = [table for _, table in batch[:4]]
    return log


def replay(record):
    if not isinstance(record, dict) or record.get("status") != "witness":
        raise ValueError("replay requires a witness record containing a table and a valuation")
    order = record.get("order")
    if type(order) is not int or order < 1:
        raise ValueError("order must be a positive integer")

    def in_domain(value):
        return type(value) is int and 0 <= value < order

    table = record.get("table")
    if not isinstance(table, list) or len(table) != order:
        raise ValueError("table must have exactly order rows")
    for row in table:
        if not isinstance(row, list) or len(row) != order or not all(map(in_domain, row)):
            raise ValueError("each row needs exactly order entries in the domain")
    premise, conclusion = record.get("premise"), record.get("conclusion")
    if any(not isinstance(law, str) or law not in LAWS for law in (premise, conclusion)):
        raise ValueError("unknown or missing law")

    bad = next(violations(table, premise), None)
    if bad is not None:
        raise ValueError(f"{premise} fails at {bad}")
    variables, holds = LAWS[conclusion]
    valuation = record.get("valuation")
    if not isinstance(valuation, dict) or set(valuation) != set(variables):
        raise ValueError(f"valuation must assign exactly {', '.join(variables)}")
    if not all(map(in_domain, valuation.values())):
        raise ValueError("valuation lies outside the domain")
    if holds(table, *(valuation[v] for v in variables)):
        raise ValueError(f"{conclusion} holds at the submitted valuation")
    return dict(status="verified", premise=premise, conclusion=conclusion,
                order=order, premise_assignments=order ** len(LAWS[premise][0]), valuation=valuation)


def positive_int(raw):
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def main():
    parser = argparse.ArgumentParser(description="Search for and replay finite magma countermodels.")
    commands = parser.add_subparsers(dest="command", required=True)
    generate = commands.add_parser("search", help="sample tables under a proposal budget")
    generate.add_argument("premise", choices=LAWS)
    generate.add_argument("conclusion", choices=LAWS)
    generate.add_argument("--order", type=positive_int, default=2)
    generate.add_argument("--budget", type=positive_int, default=128)
    generate.add_argument("--seed", type=int, default=7)
    generate.add_argument("--strategy", choices=["uniform", "elite", "affine"], default="uniform")
    verify = commands.add_parser("replay", help="check the submitted witness from scratch")
    verify.add_argument("record", help="path to a JSON witness record")
    args = parser.parse_args()
    if args.command == "search":
        result = search(args)
    else:
        try:
            with open(args.record, encoding="utf-8") as handle:
                result = replay(json.load(handle))
        except (OSError, ValueError) as error:
            parser.error(str(error))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
