"""SYNTHETIC fixture. Generated only to exercise code paths; it says NOTHING about real crashes."""
import numpy as np
import pandas as pd


def make_synthetic_crash(n_per_section=700, seed=0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for sec, (lo, hi, years) in enumerate([(144.4, 249.0, range(2013, 2019)), (398.24, 521.12, range(2015, 2020))]):
        hot = lo + (hi - lo) * 0.3  # planted persistent hotspot
        for _ in range(n_per_section):
            y = int(rng.choice(list(years)))
            in_hot = rng.random() < 0.3
            ch = rng.normal(hot, 0.2) if in_hot else rng.uniform(lo, hi)
            hour = int(rng.integers(0, 24))
            night = hour >= 21 or hour <= 4
            p_f = 0.07 + 0.08 * night + 0.05 * in_hot
            r = rng.random()
            sev = "1" if r < p_f else ("2" if r < p_f + 0.25 else ("3" if r < p_f + 0.6 else "4"))
            rows.append({
                "Accident_Index": f"S{sec}-{len(rows)}", "Date": f"{int(rng.integers(1,28)):02d}/{int(rng.integers(1,13)):02d}/{y}",
                "Day_of_Week": str(int(rng.integers(1, 8))), "Time_of_Accident": f"{hour:02d}:{int(rng.integers(0,60)):02d}",
                "Accident_Location_A": str(int(rng.integers(1, 4))), "Accident_Location_A_Chainage_km": f"{ch:.2f}",
                "Nature_of_Accident_B1": str(rng.choice(["1", "2", "3", "6", "7a"])), "Classification_of_Accident_C1": sev,
                "Causes_D1": str(rng.choice(["1", "2", "3"])), "Road_Feature_E": str(rng.choice(["2", "4"])),
                "Road_Condition_F": str(rng.choice(["1", "2", "3"])), "Intersection_Type_G": str(rng.choice(["1", "3"])),
                "Weather_Conditions_H": str(rng.choice(["1", "2", "4"])), "Vehicle_Type_Involved_J_V1": str(rng.choice(["1", "5", "6"])),
                "Vehicle_Type_Involved_J_V2": str(rng.choice(["1", "5", "6", "11"])), "Number_of_Vehicles": str(int(rng.integers(1, 4))),
                "Number_of_Casualties": str(int(rng.integers(0, 5))), "Remarks": "", "Mystery_Column": str(int(rng.integers(0, 3))),
                "Accident_Severity_C": sev,
            })
    return pd.DataFrame(rows)
