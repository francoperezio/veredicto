# Copyright 2026 Goldman Sachs.
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#   http://www.apache.org/licenses/LICENSE-2.0
# Unless required by applicable law or agreed to in writing,
# software distributed under the License is distributed on an
# "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY
# KIND, either express or implied.  See the License for the
# specific language governing permissions and limitations
# under the License.
#
# MODIFIED. Extracted from gs-quant (https://github.com/goldmansachs/gs-quant, commit 0e3cc8e,
# 2026-11-27), file gs_quant/timeseries/_event_study/event_study_frame.py (`get_event_window`,
# `build_event_study_frame`), for the Veredicto project.
# Changes: events are given as positions in the series (bars), not as calendar dates, so the
# nearest-date resolution, the calendar normalization and the Marquee event sources are removed;
# the frame keeps the event number and the offset, which the original drops from its public output.
# `average_path` is new code, not an extraction.
"""X4 · event study: the window of observations around each event."""
import numpy as np
import pandas as pd


def event_window(values: np.ndarray, loc: int, window: int) -> tuple[np.ndarray, np.ndarray]:
    """Offsets and values of the `window` observations before and after position `loc`, clipped to the
    series. Nothing outside [loc - window, loc + window] is read."""
    start, end = max(0, loc - window), min(len(values), loc + window + 1)
    return np.arange(start - loc, end - loc), np.asarray(values[start:end])


def event_study_frame(x: pd.Series, event_locs, window: int = 14) -> pd.DataFrame:
    """One row per observation inside each event's window: index label, value, offset, event number."""
    if not isinstance(window, int) or window < 0:
        raise ValueError("window must be a non-negative integer")
    rows = []
    for number, loc in enumerate(sorted(set(int(v) for v in event_locs)), 1):
        offsets, values = event_window(x.to_numpy(), loc, window)
        rows += [{"date": x.index[loc + o], "value": v, "offset": int(o), "event_number": number} for o, v in zip(offsets, values)]
    return pd.DataFrame(rows, columns=["date", "value", "offset", "event_number"])


def average_path(windows: list[tuple[np.ndarray, np.ndarray]], window: int) -> list[dict]:
    """Mean of the event windows at each offset with a 90% interval (normal approximation of the mean).
    Each window is (offsets, values); events too close to an edge simply lack some offsets."""
    out = []
    for o in range(-window, window + 1):
        v = np.array([vals[offs == o][0] for offs, vals in windows if (offs == o).any()], float)
        v = v[np.isfinite(v)]
        if not len(v):
            continue
        half = 1.645 * v.std(ddof=1) / np.sqrt(len(v)) if len(v) > 1 else 0.0
        out.append({"offset": o, "mean": float(v.mean()), "low": float(v.mean() - half), "high": float(v.mean() + half), "n": int(len(v))})
    return out
