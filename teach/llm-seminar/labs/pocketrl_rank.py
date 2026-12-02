#!/usr/bin/env python3
"""Measure gradient retention in activation-fitted and random subspaces.

Requires NumPy and runs on a CPU. For example:
    python3 pocketrl_rank.py --csv concentrated.csv
    python3 pocketrl_rank.py --demo isotropic --csv isotropic.csv
    python3 pocketrl_rank.py --input layer.npz --ranks 8 16 32

For your own layer, save two arrays in the NPZ file: 'activations' with
shape (tokens, input width) and 'gradient' with shape (output width, input
width). The demo uses a single synthetic linear-regression batch.

The fitted basis follows PocketRL, Section 2.1:
https://arxiv.org/html/2611.37942v1
"""

import argparse
import csv
from pathlib import Path

import numpy as np


def demo_batch(mode, seed):
    """Build input activations and an exact one-batch least-squares gradient."""
    rng = np.random.default_rng(seed)
    tokens, input_width, output_width = 256, 128, 64
    activations = rng.standard_normal((tokens, input_width))
    if mode == "concentrated":
        activations[:, 12:] *= 0.1

    weights = rng.standard_normal((output_width, input_width)) / np.sqrt(input_width)
    targets = rng.standard_normal((tokens, output_width))
    residual = activations @ weights.T - targets
    gradient = residual.T @ activations / tokens
    return activations, gradient


def retention_rows(activations, gradient, ranks, trials=12, seed=7):
    """Return mean fractions of squared gradient norm retained at each rank."""
    activations = np.asarray(activations, dtype=np.float64)
    gradient = np.asarray(gradient, dtype=np.float64)
    if activations.ndim != 2 or gradient.ndim != 2 or not (activations.size and gradient.size):
        raise ValueError("activations and gradient must be nonempty matrices")
    tokens, input_width = activations.shape
    output_width, gradient_width = gradient.shape
    if gradient_width != input_width:
        raise ValueError("activations and gradient must have the same input width")
    if not (np.isfinite(activations).all() and np.isfinite(gradient).all()):
        raise ValueError("activations and gradient must contain finite values")

    ranks = sorted(set(ranks))
    max_rank = min(tokens, input_width)
    if not ranks or ranks[0] < 1 or ranks[-1] > max_rank:
        raise ValueError(f"ranks must lie between 1 and {max_rank}")
    if trials < 1:
        raise ValueError("trials must be positive")

    activation_scale = np.max(np.abs(activations))
    gradient_scale = np.max(np.abs(gradient))
    if activation_scale == 0 or gradient_scale == 0:
        raise ValueError("activations and gradient must each be nonzero")
    activations = activations / activation_scale
    gradient = gradient / gradient_scale
    total_energy = np.sum(gradient**2)

    rng = np.random.default_rng(seed)
    rank_indices = np.asarray(ranks) - 1
    retained = np.zeros((2, len(ranks)))
    for _ in range(trials):
        # The first r QR columns contain the first r mixtures in their span.
        mixtures = activations.T @ rng.standard_normal((tokens, ranks[-1]))
        random_columns = rng.standard_normal((input_width, ranks[-1]))
        for method, columns in enumerate((mixtures, random_columns)):
            basis, _ = np.linalg.qr(columns, mode="reduced")
            column_energies = np.sum((gradient @ basis) ** 2, axis=0)
            retained[method] += np.cumsum(column_energies)[rank_indices] / total_energy
    retained /= trials

    return [
        {
            "rank": rank,
            "fitted": float(retained[0, index]),
            "random": float(retained[1, index]),
            "random_expected": rank / input_width,
            "momentum_bytes_fp32": 4 * output_width * rank,
            "dense_momentum_bytes_fp32": 4 * output_width * input_width,
        }
        for index, rank in enumerate(ranks)
    ]


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--demo", choices=("concentrated", "isotropic"), default="concentrated")
    source.add_argument("--input", type=Path, help="NPZ capture from a decoder layer")
    parser.add_argument("--ranks", nargs="+", type=int, default=(8, 16, 32, 64))
    parser.add_argument("--trials", type=int, default=12)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--csv", type=Path, help="optional CSV file for plotting")
    args = parser.parse_args()

    try:
        data_seed, basis_seed = np.random.SeedSequence(args.seed).spawn(2)
        if args.input:
            if args.csv and args.input.resolve() == args.csv.resolve():
                parser.error("choose a CSV output path different from the NPZ input")
            capture = np.load(args.input, allow_pickle=False)
            if isinstance(capture, np.ndarray):
                parser.error("--input requires an NPZ archive with activations and gradient")
            with capture:
                activations = capture["activations"]
                gradient = capture["gradient"]
        else:
            activations, gradient = demo_batch(args.demo, data_seed)
        rows = retention_rows(activations, gradient, args.ranks, args.trials, basis_seed)

        if args.csv:
            with args.csv.open("w", encoding="utf-8", newline="") as output:
                writer = csv.DictWriter(output, fieldnames=rows[0].keys())
                writer.writeheader()
                writer.writerows(rows)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))

    print(f"Input {activations.shape}, gradient {gradient.shape}, {args.trials} trials per rank")
    print("Memory columns count the FP32 first-moment buffer only.")
    print("rank    fitted    random    r/width    momentum bytes    dense bytes")
    for row in rows:
        print(
            "{rank:4d}  {fitted:8.4f}  {random:8.4f}  {random_expected:9.4f}"
            "  {momentum_bytes_fp32:16d}  {dense_momentum_bytes_fp32:13d}".format(**row)
        )


if __name__ == "__main__":
    main()
