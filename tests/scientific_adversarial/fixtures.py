"""
Deterministic programmatic fixture generators for Avishkar's scientific adversarial
validation suite (Campaigns A-E). All datasets are reproducible via explicit seeds.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def make_normal_mixed_pair(
    n: int = 400,
    seed_real: int = 101,
    seed_synth: int = 202,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate two independent samples from the exact same mixed-type distribution."""
    def _sample(seed: int) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        x1 = rng.normal(0.0, 1.0, size=n)
        x2 = 0.7 * x1 + rng.normal(0.0, 0.7, size=n)
        x3 = rng.normal(50.0, 10.0, size=n)
        cat = rng.choice(["A", "B", "C"], size=n, p=[0.5, 0.3, 0.2])
        logit = 1.6 * x1 - 0.8 * x2 + 0.6 * (cat == "B")
        prob = 1.0 / (1.0 + np.exp(-logit))
        y = (rng.uniform(0.0, 1.0, size=n) < prob).astype(int)
        return pd.DataFrame({
            "x1": np.round(x1, 5),
            "x2": np.round(x2, 5),
            "x3": np.round(x3, 5),
            "cat": cat,
            "y": y,
        })

    return _sample(seed_real), _sample(seed_synth)


def make_independent_pair(
    n: int = 400,
    seed_real: int = 11,
    seed_synth: int = 22,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Generate independent numerical and categorical features with no target signal."""
    def _sample(seed: int) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        return pd.DataFrame({
            "n1": rng.normal(0.0, 1.0, size=n),
            "n2": rng.normal(10.0, 2.0, size=n),
            "c1": rng.choice(["P", "Q", "R"], size=n, p=[0.4, 0.4, 0.2]),
            "c2": rng.choice(["X", "Y"], size=n, p=[0.5, 0.5]),
            "y": rng.choice([0, 1], size=n, p=[0.5, 0.5]),
        })

    return _sample(seed_real), _sample(seed_synth)


def make_bimodal_pair(
    n: int = 400,
    shift_second_mode: float = 0.0,
    seed_real: int = 31,
    seed_synth: int = 32,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Mixture of two Gaussian modes with optional distortion to the upper mode."""
    def _sample(seed: int, mode_shift: float) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        comp = rng.choice([0, 1], size=n, p=[0.5, 0.5])
        vals = np.where(
            comp == 0,
            rng.normal(-5.0, 1.0, size=n),
            rng.normal(5.0 + mode_shift, 1.0, size=n),
        )
        return pd.DataFrame({"x": vals, "cat": np.where(comp == 0, "low", "high")})

    return _sample(seed_real, 0.0), _sample(seed_synth, shift_second_mode)


def make_bank_like_domain_pair(
    n: int = 300,
    seed_real: int = 41,
    seed_synth: int = 42,
    inject_neg_duration: bool = False,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Dataset with Bank-like age/duration/pdays columns to exercise domain rules."""
    def _sample(seed: int, neg_dur: bool) -> pd.DataFrame:
        rng = np.random.default_rng(seed)
        age = rng.integers(18, 75, size=n)
        duration = rng.integers(10, 600, size=n).astype(float)
        if neg_dur:
            duration[: max(5, n // 10)] = -50.0
        pdays = rng.choice([-1, 5, 10, 30, 90], size=n, p=[0.7, 0.08, 0.08, 0.07, 0.07])
        contact = rng.choice(["cellular", "telephone", "unknown"], size=n, p=[0.6, 0.1, 0.3])
        return pd.DataFrame({
            "age": age,
            "duration": duration,
            "pdays": pdays,
            "contact": contact,
        })

    return _sample(seed_real, False), _sample(seed_synth, inject_neg_duration)
