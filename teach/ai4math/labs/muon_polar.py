#!/usr/bin/env python3
"""Measure Muon's approximate polar update on a matrix with a chosen spectrum.

Requires NumPy. Run, for example:
    python3 muon_polar.py --shape 8 4 --singular-values 1 0.1 0.01 0 --seed 7

Unlisted singular values are zero. Replace muon_quintic with a candidate
iteration and compare it with the same SVD reference at equal product budgets.
The baseline uses Jordan's coefficients and normalization in float64 on CPU:
https://kellerjordan.github.io/posts/muon/#definition
"""

import argparse
import json

import numpy as np


def make_matrix(rows, cols, values, rng):
    """Choose random singular vectors for the specified nonzero spectrum."""
    values = values[values > 0]
    rank = len(values)
    if rank == 0:
        return np.zeros((rows, cols))
    left, _ = np.linalg.qr(rng.standard_normal((rows, rank)))
    right, _ = np.linalg.qr(rng.standard_normal((cols, rank)))
    return (left * values) @ right.T


def polar_reference(matrix, rank):
    """The partial polar factor from the nonzero singular directions."""
    left, _, right_t = np.linalg.svd(matrix, full_matrices=False)
    return left[:, :rank] @ right_t[:rank]


def muon_quintic(matrix):
    """Five quintic iterations, forming the smaller of the two Gram matrices."""
    transposed = matrix.shape[0] > matrix.shape[1]
    x = matrix.T if transposed else matrix
    # Rescale numerator and denominator together before computing the norm.
    eps = 1e-7
    scale = max(float(np.max(np.abs(x))), eps)
    x = x / scale
    x /= np.linalg.norm(x, ord="fro") + eps / scale
    a, b, c = 3.4445, -4.7750, 2.0315
    steps = 5
    for _ in range(steps):
        gram = x @ x.T
        correction = b * gram + c * (gram @ gram)
        x = a * x + correction @ x
    return (x.T if transposed else x), 3 * steps


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--shape", nargs=2, type=int, default=(8, 4),
                        metavar=("ROWS", "COLS"))
    parser.add_argument("--singular-values", nargs="+", type=float, required=True,
                        metavar="VALUE", help="nonnegative values, e.g. 1 0.1 0.01 0")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    rows, cols = args.shape
    values = np.asarray(args.singular_values)
    if min(rows, cols) < len(values):
        parser.error("the spectrum must fit both positive matrix dimensions")
    if not np.all(np.isfinite(values)) or np.any(values < 0):
        parser.error("singular values must be finite and nonnegative")
    if args.seed < 0:
        parser.error("the seed must be nonnegative")
    positive = values[values > 0]
    if positive.size and positive.min() / positive.max() <= max(rows, cols) * np.finfo(float).eps:
        parser.error("positive singular values must be resolvable in float64")

    matrix = make_matrix(rows, cols, values, np.random.default_rng(args.seed))
    reference = polar_reference(matrix, positive.size)
    candidate, products = muon_quintic(matrix)
    print(json.dumps({
        "shape": [rows, cols], "singular_values": values.tolist(), "seed": args.seed,
        "rank": int(positive.size), "iteration_matrix_products": products,
        "spectral_error": float(np.linalg.norm(candidate - reference, ord=2)),
    }, indent=2))


if __name__ == "__main__":
    main()
