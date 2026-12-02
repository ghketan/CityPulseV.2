"""Chronological splits. No shuffling. Training targets must be observed before the test block starts."""
from __future__ import annotations

import pandas as pd


def final_split(df: pd.DataFrame, test_days: int = 56) -> tuple[pd.DataFrame, pd.DataFrame, pd.Timestamp]:
    """Dev = everything before the final `test_days`; Test = final block (used once)."""
    end = df["target_time"].max()
    test_start = end - pd.Timedelta(days=test_days)
    dev = df[df["target_time"] <= test_start]
    test = df[df["target_time"] > test_start]
    return dev, test, test_start


def rolling_origin_folds(dev: pd.DataFrame, n_folds: int = 4, fold_days: int = 28):
    """Expanding-window folds inside dev. Yields (train_idx, test_idx, test_start, test_end)."""
    end = dev["target_time"].max()
    for k in range(n_folds, 0, -1):
        test_end = end - pd.Timedelta(days=fold_days * (k - 1))
        test_start = test_end - pd.Timedelta(days=fold_days)
        train = dev[dev["target_time"] <= test_start]
        test = dev[(dev["target_time"] > test_start) & (dev["target_time"] <= test_end)]
        if len(train) and len(test):
            yield train.index.to_numpy(), test.index.to_numpy(), test_start, test_end
