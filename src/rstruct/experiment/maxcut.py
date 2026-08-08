"""Deterministic Max-Cut research program used by the benchmark.

The goal is not a state-of-the-art solver.  It is a controlled generator of a
real, evolving research record with fixed train/validation/test splits and
comparable candidate-move evaluation budgets.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
import hashlib
import math
import random
import statistics
import time
from typing import Any, Iterable


EXPERIMENT_VERSION = "maxcut-research/v1"
STRATEGIES = (
    "random_greedy",
    "spectral_greedy",
    "tabu",
    "iterated",
    "restart",
    "diversify",
    "age_tiebreak",
    "hybrid",
)
FAMILIES = (
    "erdos_sparse",
    "erdos_dense",
    "random_regular",
    "noisy_bipartite",
    "geometric",
    "barbell",
    "scale_free",
)
SPLIT_COUNTS = {"train": 8, "validation": 4, "test": 6}


@dataclass(frozen=True)
class Graph:
    graph_id: str
    family: str
    split: str
    seed: int
    n: int
    edges: tuple[tuple[int, int], ...]

    @property
    def adjacency(self) -> tuple[tuple[int, ...], ...]:
        rows: list[list[int]] = [[] for _ in range(self.n)]
        for u, v in self.edges:
            rows[u].append(v)
            rows[v].append(u)
        return tuple(tuple(row) for row in rows)

    @property
    def features(self) -> dict[str, str | int]:
        degrees = [len(row) for row in self.adjacency]
        possible = max(1, self.n * (self.n - 1) // 2)
        mean = statistics.fmean(degrees) if degrees else 0.0
        variance = statistics.fmean((d - mean) ** 2 for d in degrees) if degrees else 0.0
        return {
            "vertices": self.n,
            "edges": len(self.edges),
            "density": f"{len(self.edges) / possible:.6f}",
            "mean_degree": f"{mean:.4f}",
            "degree_variance": f"{variance:.4f}",
        }


def _edges(n: int, pairs: Iterable[tuple[int, int]]) -> tuple[tuple[int, int], ...]:
    return tuple(sorted({(min(u, v), max(u, v)) for u, v in pairs if u != v and 0 <= u < n and 0 <= v < n}))


def _connected_backbone(n: int, rng: random.Random) -> list[tuple[int, int]]:
    order = list(range(n))
    rng.shuffle(order)
    return [(order[i - 1], order[i]) for i in range(1, n)]


def generate_graph(family: str, split: str, seed: int, index: int) -> Graph:
    rng = random.Random(seed)
    n = 48 + 4 * (index % 7)
    pairs: list[tuple[int, int]] = _connected_backbone(n, rng)
    if family in {"erdos_sparse", "erdos_dense"}:
        p = (3.5 / n) if family == "erdos_sparse" else 0.42
        pairs.extend((u, v) for u in range(n) for v in range(u + 1, n) if rng.random() < p)
    elif family == "random_regular":
        target = 6
        degrees = [0] * n
        candidates = [(u, v) for u in range(n) for v in range(u + 1, n)]
        rng.shuffle(candidates)
        for u, v in candidates:
            if degrees[u] < target and degrees[v] < target:
                pairs.append((u, v)); degrees[u] += 1; degrees[v] += 1
    elif family == "noisy_bipartite":
        half = n // 2
        pairs.extend((u, v) for u in range(half) for v in range(half, n) if rng.random() < 0.22)
        pairs.extend((u, v) for start, end in ((0, half), (half, n)) for u in range(start, end) for v in range(u + 1, end) if rng.random() < 0.025)
    elif family == "geometric":
        points = [(rng.random(), rng.random()) for _ in range(n)]
        radius2 = 0.19 ** 2
        pairs.extend((u, v) for u in range(n) for v in range(u + 1, n)
                     if (points[u][0] - points[v][0]) ** 2 + (points[u][1] - points[v][1]) ** 2 <= radius2)
    elif family == "barbell":
        third = n // 3
        pairs.extend((u, v) for u in range(third) for v in range(u + 1, third))
        pairs.extend((u, v) for u in range(n - third, n) for v in range(u + 1, n))
        pairs.extend((i, i + 1) for i in range(third - 1, n - third))
        for _ in range(n // 3):
            pairs.append((rng.randrange(third), rng.randrange(n - third, n)))
    elif family == "scale_free":
        degree = [1, 1]
        pairs.append((0, 1))
        for v in range(2, n):
            chosen: set[int] = set()
            while len(chosen) < min(3, v):
                total = sum(degree)
                pick = rng.randrange(total)
                acc = 0
                for u, weight in enumerate(degree):
                    acc += weight
                    if pick < acc:
                        chosen.add(u); break
            degree.append(len(chosen))
            for u in chosen:
                pairs.append((u, v)); degree[u] += 1
    else:
        raise ValueError(f"unknown graph family: {family}")
    graph_id = f"mc-{split}-{family}-{index:02d}-{seed}"
    return Graph(graph_id, family, split, seed, n, _edges(n, pairs))


def generate_suite(base_seed: int = 104729) -> list[Graph]:
    graphs: list[Graph] = []
    split_offset = {"train": 0, "validation": 1000, "test": 2000}
    for family_index, family in enumerate(FAMILIES):
        for split, count in SPLIT_COUNTS.items():
            for index in range(count):
                seed = base_seed + family_index * 10000 + split_offset[split] + index * 37
                graphs.append(generate_graph(family, split, seed, index))
    return graphs


def cut_value(edges: Iterable[tuple[int, int]], side: list[int]) -> int:
    return sum(1 for u, v in edges if side[u] != side[v])


def _spectral_side(graph: Graph) -> list[int]:
    rng = random.Random(graph.seed ^ 0x51EC7A1)
    vector = [rng.uniform(-1.0, 1.0) for _ in range(graph.n)]
    adjacency = graph.adjacency
    for _ in range(45):
        # Power iteration on the Laplacian targets a high-frequency direction,
        # a conventional spectral relaxation for cut initialization.
        nxt = [len(adjacency[v]) * vector[v] - sum(vector[u] for u in adjacency[v]) for v in range(graph.n)]
        mean = statistics.fmean(nxt)
        nxt = [x - mean for x in nxt]
        norm = math.sqrt(sum(x * x for x in nxt)) or 1.0
        vector = [x / norm for x in nxt]
    return [1 if x >= 0 else 0 for x in vector]


def _gain(v: int, side: list[int], adjacency: tuple[tuple[int, ...], ...]) -> int:
    return sum(1 if side[u] == side[v] else -1 for u in adjacency[v])


def solve(graph: Graph, strategy: str, algorithm_seed: int, budget: int = 1200) -> dict[str, Any]:
    if strategy not in STRATEGIES:
        raise ValueError(strategy)
    rng = random.Random(algorithm_seed)
    started = time.perf_counter_ns()
    spectral = strategy in {"spectral_greedy", "hybrid"}
    side = _spectral_side(graph) if spectral else [rng.randrange(2) for _ in range(graph.n)]
    adjacency = graph.adjacency
    current = cut_value(graph.edges, side)
    best = current
    best_side = side[:]
    evaluations = 0
    moves = 0
    restarts = 0
    kicks = 0
    tabu_until = [0] * graph.n
    last_flip = [-1] * graph.n
    flip_count = [0] * graph.n
    iteration = 0

    while evaluations < budget:
        remaining = budget - evaluations
        vertices = list(range(graph.n))[:remaining]
        gains = [(v, _gain(v, side, adjacency)) for v in vertices]
        evaluations += len(vertices)
        if not gains:
            break
        iteration += 1
        positive = [(v, g) for v, g in gains if g > 0]
        chosen: tuple[int, int] | None = None

        if strategy in {"random_greedy", "spectral_greedy"}:
            if positive:
                top = max(g for _, g in positive)
                chosen = rng.choice([(v, g) for v, g in positive if g == top])
            else:
                break
        elif strategy == "age_tiebreak":
            if positive:
                top = max(g for _, g in positive)
                chosen = min(((v, g) for v, g in positive if g == top), key=lambda item: (last_flip[item[0]], item[0]))
            else:
                break
        elif strategy in {"tabu", "hybrid"}:
            allowed = [(v, g) for v, g in gains if iteration >= tabu_until[v] or current + g > best]
            chosen = max(allowed or gains, key=lambda item: (item[1], -flip_count[item[0]], -item[0]))
        elif strategy == "diversify":
            top = max(g for _, g in gains)
            near = [(v, g) for v, g in gains if g >= top - 1]
            chosen = min(near, key=lambda item: (flip_count[item[0]], last_flip[item[0]], item[0]))
        elif strategy in {"iterated", "restart"}:
            if positive:
                top = max(g for _, g in positive)
                chosen = rng.choice([(v, g) for v, g in positive if g == top])
            else:
                if strategy == "restart":
                    side = [rng.randrange(2) for _ in range(graph.n)]
                    current = cut_value(graph.edges, side)
                    restarts += 1
                else:
                    width = max(2, graph.n // 12)
                    for v in rng.sample(range(graph.n), width):
                        delta = _gain(v, side, adjacency); side[v] ^= 1; current += delta
                    kicks += 1
                continue

        if chosen is None:
            break
        v, delta = chosen
        side[v] ^= 1
        current += delta
        moves += 1
        flip_count[v] += 1
        last_flip[v] = iteration
        if strategy in {"tabu", "hybrid"}:
            tabu_until[v] = iteration + 4 + rng.randrange(5)
            if strategy == "hybrid" and iteration % 17 == 0 and current < best:
                for kick_v in rng.sample(range(graph.n), max(2, graph.n // 16)):
                    d = _gain(kick_v, side, adjacency); side[kick_v] ^= 1; current += d
                kicks += 1
        if current > best:
            best = current
            best_side = side[:]

    elapsed = time.perf_counter_ns() - started
    digest = hashlib.sha256(bytes(best_side)).hexdigest()
    return {
        "schema": EXPERIMENT_VERSION,
        "graph_id": graph.graph_id,
        "family": graph.family,
        "split": graph.split,
        "graph_seed": graph.seed,
        "algorithm_seed": algorithm_seed,
        "strategy": strategy,
        "budget_type": "candidate_move_evaluations",
        "budget_limit": budget,
        "candidate_evaluations": evaluations,
        "moves": moves,
        "restarts": restarts,
        "kicks": kicks,
        "cut": best,
        "edge_count": len(graph.edges),
        "cut_fraction": f"{best / max(1, len(graph.edges)):.8f}",
        "assignment_sha256": digest,
        "elapsed_ns": elapsed,
    }


def run_trials(graphs: Iterable[Graph], repetitions: int = 4, budget: int = 1200) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for graph in graphs:
        for strategy_index, strategy in enumerate(STRATEGIES):
            for repetition in range(repetitions):
                algorithm_seed = graph.seed * 101 + strategy_index * 1009 + repetition * 7919
                rows.append(solve(graph, strategy, algorithm_seed, budget))
    return rows


def _bootstrap_ci(values: list[float], seed: int, samples: int = 1000) -> tuple[float, float]:
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    means = sorted(statistics.fmean(rng.choice(values) for _ in values) for _ in range(samples))
    return means[int(0.025 * samples)], means[min(samples - 1, int(0.975 * samples))]


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_cell: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    by_graph: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_cell[(row["split"], row["family"], row["strategy"])].append(row)
        by_graph[row["graph_id"]].append(row)
    best_by_graph = {graph_id: max(int(row["cut"]) for row in graph_rows) for graph_id, graph_rows in by_graph.items()}
    cells: list[dict[str, Any]] = []
    for (split, family, strategy), cell_rows in sorted(by_cell.items()):
        ratios = [int(row["cut"]) / max(1, best_by_graph[row["graph_id"]]) for row in cell_rows]
        fractions = [float(row["cut_fraction"]) for row in cell_rows]
        low, high = _bootstrap_ci(ratios, seed=int(hashlib.sha256(f"{split}:{family}:{strategy}".encode()).hexdigest()[:8], 16))
        cells.append({
            "split": split,
            "family": family,
            "strategy": strategy,
            "runs": len(cell_rows),
            "graphs": len({row["graph_id"] for row in cell_rows}),
            "mean_cut_fraction": f"{statistics.fmean(fractions):.8f}",
            "mean_ratio_to_best_observed": f"{statistics.fmean(ratios):.8f}",
            "bootstrap_95_low": f"{low:.8f}",
            "bootstrap_95_high": f"{high:.8f}",
            "mean_candidate_evaluations": f"{statistics.fmean(int(row['candidate_evaluations']) for row in cell_rows):.2f}",
        })

    training_choice: dict[str, str] = {}
    for family in FAMILIES:
        candidates = [cell for cell in cells if cell["split"] == "train" and cell["family"] == family]
        training_choice[family] = max(candidates, key=lambda cell: (float(cell["mean_ratio_to_best_observed"]), cell["strategy"]))["strategy"]

    adaptive_rows = [row for row in rows if row["split"] == "test" and row["strategy"] == training_choice[row["family"]]]
    fixed_test: dict[str, float] = {}
    for strategy in STRATEGIES:
        values = [int(row["cut"]) / max(1, best_by_graph[row["graph_id"]]) for row in rows if row["split"] == "test" and row["strategy"] == strategy]
        fixed_test[strategy] = statistics.fmean(values)
    adaptive_values = [int(row["cut"]) / max(1, best_by_graph[row["graph_id"]]) for row in adaptive_rows]
    adaptive_mean = statistics.fmean(adaptive_values)
    best_fixed_name = max(fixed_test, key=fixed_test.get)
    paired_by_graph: dict[str, list[float]] = defaultdict(list)
    for row in adaptive_rows:
        paired_by_graph[row["graph_id"]].append(int(row["cut"]))
    fixed_by_graph: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        if row["split"] == "test" and row["strategy"] == best_fixed_name:
            fixed_by_graph[row["graph_id"]].append(int(row["cut"]))
    diffs = [statistics.fmean(paired_by_graph[g]) - statistics.fmean(fixed_by_graph[g]) for g in sorted(paired_by_graph)]
    diff_low, diff_high = _bootstrap_ci(diffs, 99173)
    return {
        "schema": "maxcut-analysis/v1",
        "normalization": "cut divided by best cut observed for the same graph across all fixed strategies and repetitions",
        "cells": cells,
        "adaptive": {
            "selection_rule": "choose the best mean training strategy independently for each declared graph family",
            "training_choice": training_choice,
            "test_mean_ratio_to_best_observed": f"{adaptive_mean:.8f}",
            "best_fixed_strategy": best_fixed_name,
            "best_fixed_test_mean_ratio": f"{fixed_test[best_fixed_name]:.8f}",
            "paired_mean_cut_difference": f"{statistics.fmean(diffs):.6f}",
            "paired_bootstrap_95_low": f"{diff_low:.6f}",
            "paired_bootstrap_95_high": f"{diff_high:.6f}",
            "interpretation": "confirmatory only if the paired interval excludes zero; best-observed normalization is descriptive, not an approximation-ratio claim",
        },
        "fixed_test": {name: f"{value:.8f}" for name, value in sorted(fixed_test.items())},
    }


def graph_manifest(graphs: Iterable[Graph]) -> list[dict[str, Any]]:
    result = []
    for graph in graphs:
        item = {key: value for key, value in asdict(graph).items() if key != "edges"}
        item["edge_count"] = len(graph.edges)
        item["edge_sha256"] = hashlib.sha256("\n".join(f"{u},{v}" for u, v in graph.edges).encode()).hexdigest()
        item["features"] = graph.features
        result.append(item)
    return result
