"""Hotspots: (1) 1-D DBSCAN clusters and (2) fixed-length 1-km bins of crash positions (km chainage)
per highway section, each with corridor severe-rate baselines and year-forward stability tests.
If latitude/longitude columns exist, `find_geo_hotspots` offers the haversine DBSCAN upgrade."""
from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import binomtest
from sklearn.cluster import DBSCAN

from .evaluation import wilson_interval
from .paths import SEED

SEVERE_CODES = {"1", "2"}  # Fatal (1) + Grievous injury (2)
EARTH_RADIUS_KM = 6371.0088


def corridor_summary(d: pd.DataFrame, bin_km: float = 1.0) -> dict:
    """Full-corridor baseline counts and severe share (Fatal + Grievous) with Wilson 95% CI."""
    sub = d.dropna(subset=["chainage_km"])
    n = int(len(sub))
    k = int(sub["severity_code"].isin(SEVERE_CODES).sum())
    lo, hi = wilson_interval(k, n)
    bins = np.floor(sub["chainage_km"] / bin_km).astype(int) if n else pd.Series(dtype=int)
    return {
        "crashes": n,
        "severe": k,
        "severe_definition": "Fatal (1) + Grievous injury (2)",
        "severe_rate": (k / n if n else 0.0),
        "severe_rate_wilson95": [lo, hi],
        "min_km": (float(sub["chainage_km"].min()) if n else None),
        "max_km": (float(sub["chainage_km"].max()) if n else None),
        "active_1km_bins": int(bins.nunique()),
    }


def find_segments(d: pd.DataFrame, eps_km: float = 0.5, min_samples: int = 5) -> pd.DataFrame:
    """DBSCAN on chainage (1-D, km). Returns one row per cluster, ranked by severity lower bound then count."""
    x = d["chainage_km"].dropna().to_numpy().reshape(-1, 1)
    if len(x) < min_samples:
        return pd.DataFrame(columns=["start_km", "end_km", "length_km", "crashes", "severe", "severe_rate", "severe_rate_low95"])
    lab = DBSCAN(eps=eps_km, min_samples=min_samples).fit_predict(x)
    sub = d.loc[d["chainage_km"].notna()].copy()
    sub["cluster"] = lab
    rows = []
    for c, g in sub[sub["cluster"] >= 0].groupby("cluster"):
        k = int(g["severity_code"].isin(SEVERE_CODES).sum())
        n = int(len(g))
        lo, _ = wilson_interval(k, n)
        s0, s1 = float(g["chainage_km"].min()), float(g["chainage_km"].max())
        rows.append({"start_km": s0, "end_km": s1, "length_km": round(s1 - s0, 2),
                     "crashes": n, "severe": k, "severe_rate": k / n, "severe_rate_low95": lo})
    out = pd.DataFrame(rows)
    if len(out):
        out = out.sort_values(["severe_rate_low95", "crashes"], ascending=False).reset_index(drop=True)
    return out


def find_fixed_bins(d: pd.DataFrame, bin_km: float = 1.0, min_crashes: int = 5) -> pd.DataFrame:
    """Fixed-length chainage bins (default 1 km) to avoid DBSCAN corridor chaining.
    Ranked by crash count descending; also reports severe share, Wilson 95% lower bound, and corridor comparison."""
    cols = ["start_km", "end_km", "crashes", "severe", "severe_rate", "severe_rate_low95", "above_corridor_severe_rate"]
    sub = d.dropna(subset=["chainage_km"]).copy()
    if len(sub) == 0:
        return pd.DataFrame(columns=cols)
    base_rate = float(sub["severity_code"].isin(SEVERE_CODES).mean())
    sub["bin_idx"] = np.floor(sub["chainage_km"] / bin_km).astype(int)
    rows = []
    for b, g in sub.groupby("bin_idx"):
        n = int(len(g))
        if n < min_crashes:
            continue
        k = int(g["severity_code"].isin(SEVERE_CODES).sum())
        lo, _ = wilson_interval(k, n)
        rows.append({
            "start_km": float(b * bin_km),
            "end_km": float((b + 1) * bin_km),
            "crashes": n,
            "severe": k,
            "severe_rate": k / n,
            "severe_rate_low95": lo,
            "above_corridor_severe_rate": bool(lo > base_rate),
        })
    out = pd.DataFrame(rows, columns=cols)
    if len(out):
        out = out.sort_values(["crashes", "severe_rate_low95"], ascending=False).reset_index(drop=True)
    return out


def bin_stability(d: pd.DataFrame, bin_km: float = 1.0, top_k: int = 10, min_train_years: int = 2) -> list[dict]:
    """Year-forward stability for fixed-length bins: pick the top-k crash-count bins on years < Y,
    then measure the share of year-Y crashes falling in those bins vs random selection among active bins."""
    sub = d.dropna(subset=["year", "chainage_km"]).copy()
    if len(sub) == 0:
        return []
    sub["bin_idx"] = np.floor(sub["chainage_km"] / bin_km).astype(int)
    n_active = int(sub["bin_idx"].nunique()) or 1
    years = sorted(sub["year"].unique())
    out = []
    for y in years:
        prior = sub[sub["year"] < y]
        if prior["year"].nunique() < min_train_years:
            continue
        later = sub[sub["year"] == y]
        if len(later) == 0:
            continue
        top_bins = prior["bin_idx"].value_counts().head(top_k).index
        k_used = int(len(top_bins))
        cap = float(later["bin_idx"].isin(top_bins).mean())
        rand = float(min(1.0, k_used / n_active))
        out.append({
            "test_year": int(y),
            "top_bins": k_used,
            "active_corridor_bins": n_active,
            "later_crashes": int(len(later)),
            "captured_share": cap,
            "random_expected_share": rand,
            "lift_over_random": (cap / rand if rand > 0 else None),
            "ranking_criterion": "prior_year_crash_count",
            "captured_metric": "next_year_all_crashes_share",
        })
    return out


def severe_bin_permutation_test(d: pd.DataFrame, bin_km: float = 1.0, min_crashes: int = 10,
                                n_perm: int = 1000, seed: int = SEED) -> dict:
    """Multiple-testing check for 1-km bins whose Wilson 95% lower bound exceeds the corridor severe rate.
    Shuffles severity labels across crashes (holding locations fixed) to count false positives expected by chance,
    and also computes Benjamini-Hochberg FDR adjusted p-values from one-sided exact binomial tests."""
    sub = d.dropna(subset=["chainage_km"]).copy()
    if len(sub) == 0:
        return {"bins_tested": 0, "observed_passing_wilson95": 0}
    sub["bin_idx"] = np.floor(sub["chainage_km"] / bin_km).astype(int)
    sev = sub["severity_code"].isin(SEVERE_CODES).to_numpy()
    base = float(sev.mean())
    counts_s = sub["bin_idx"].value_counts()
    tested_bins = sorted(counts_s[counts_s >= min_crashes].index.tolist())
    if not tested_bins:
        return {"bins_tested": 0, "observed_passing_wilson95": 0}
    bin_map = {b: i for i, b in enumerate(tested_bins)}
    mapped = sub["bin_idx"].map(bin_map).to_numpy()
    n_arr = np.array([int((mapped == i).sum()) for i in range(len(tested_bins))])

    def _count_pass(s_arr):
        passed = 0
        for i, n in enumerate(n_arr):
            k = int(s_arr[mapped == i].sum())
            lo, _ = wilson_interval(k, int(n))
            if lo > base:
                passed += 1
        return passed

    obs = _count_pass(sev)
    pvals = np.array([binomtest(int(sev[mapped == i].sum()), int(n_arr[i]), p=base, alternative="greater").pvalue
                      for i in range(len(tested_bins))])
    order = np.argsort(pvals)
    m = len(pvals)
    bh_q = np.empty(m)
    run_min = 1.0
    for rank in range(m - 1, -1, -1):
        idx = order[rank]
        run_min = min(run_min, pvals[idx] * m / (rank + 1))
        bh_q[idx] = run_min

    rng = np.random.default_rng(seed)
    perm_counts = np.array([_count_pass(rng.permutation(sev)) for _ in range(n_perm)])
    p_perm = float((int((perm_counts >= obs).sum()) + 1) / (n_perm + 1))
    fdr_pass = int((bh_q < 0.05).sum())
    return {
        "min_crashes": int(min_crashes),
        "bins_tested": int(m),
        "corridor_severe_rate": base,
        "observed_passing_wilson95": int(obs),
        "n_permutations": int(n_perm),
        "shuffled_mean_passing": float(perm_counts.mean()),
        "shuffled_p95_passing": float(np.percentile(perm_counts, 95)),
        "permutation_p_value": p_perm,
        "bh_fdr_passing_q05": fdr_pass,
        "bh_fdr_min_q": float(bh_q.min()),
        "confirmed_severe_hotspots": bool(fdr_pass > 0 and p_perm < 0.05),
    }


def _merged_coverage_km(intervals: list[tuple[float, float]], lo_bound: float, hi_bound: float) -> float:
    """Merge overlapping [start, end] intervals clamped to [lo_bound, hi_bound] and return total covered km."""
    clamped = sorted((max(lo_bound, a), min(hi_bound, b)) for a, b in intervals if min(hi_bound, b) > max(lo_bound, a))
    if not clamped:
        return 0.0
    merged = [list(clamped[0])]
    for a, b in clamped[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return float(sum(b - a for a, b in merged))


def stability(d: pd.DataFrame, eps_km: float = 0.5, min_samples: int = 5, min_train_years: int = 2) -> list[dict]:
    """For each year Y with enough earlier years: fit segments on years < Y, then measure the share of
    year-Y crashes that fall within eps of a segment, versus the share expected if segments were placed at random."""
    d = d.dropna(subset=["year", "chainage_km"])
    if len(d) == 0:
        return []
    years = sorted(d["year"].unique())
    out = []
    min_km, max_km = float(d["chainage_km"].min()), float(d["chainage_km"].max())
    span = (max_km - min_km) or 1.0
    for y in years:
        prior = d[d["year"] < y]
        if prior["year"].nunique() < min_train_years:
            continue
        seg = find_segments(prior, eps_km, min_samples)
        later = d[d["year"] == y]
        if len(seg) == 0 or len(later) == 0:
            out.append({"test_year": int(y), "segments": 0, "later_crashes": int(len(later)), "captured_share": 0.0, "random_expected_share": 0.0})
            continue
        inside = np.zeros(len(later), dtype=bool)
        intervals = []
        for _, s in seg.iterrows():
            lo_i, hi_i = float(s.start_km) - eps_km, float(s.end_km) + eps_km
            inside |= (later["chainage_km"].to_numpy() >= lo_i) & (later["chainage_km"].to_numpy() <= hi_i)
            intervals.append((lo_i, hi_i))
        covered = _merged_coverage_km(intervals, min_km, max_km)
        out.append({"test_year": int(y), "segments": int(len(seg)), "later_crashes": int(len(later)),
                    "captured_share": float(inside.mean()), "random_expected_share": float(min(1.0, covered / span)),
                    "covered_km": round(covered, 3)})
    return out


def find_geo_hotspots(d: pd.DataFrame, lat_col: str, lon_col: str, eps_km: float = 0.5, min_samples: int = 5) -> pd.DataFrame:
    """Optional upgrade when real coordinates exist: haversine DBSCAN."""
    g = d.dropna(subset=[lat_col, lon_col]).copy()
    g[lat_col] = pd.to_numeric(g[lat_col], errors="coerce")
    g[lon_col] = pd.to_numeric(g[lon_col], errors="coerce")
    g = g.dropna(subset=[lat_col, lon_col])
    if len(g) < min_samples:
        return pd.DataFrame()
    xy = np.radians(g[[lat_col, lon_col]].to_numpy())
    g["cluster"] = DBSCAN(eps=eps_km / EARTH_RADIUS_KM, min_samples=min_samples, metric="haversine", algorithm="ball_tree").fit_predict(xy)
    rows = []
    for c, h in g[g["cluster"] >= 0].groupby("cluster"):
        k = int(h["severity_code"].isin(SEVERE_CODES).sum())
        rows.append({"lat": float(h[lat_col].mean()), "lon": float(h[lon_col].mean()), "crashes": int(len(h)), "severe": k})
    return pd.DataFrame(rows).sort_values("crashes", ascending=False).reset_index(drop=True)
