"""Schema checks for impression files."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

CRITEO_COLUMNS = [
    "timestamp",
    "uid",
    "campaign",
    "conversion",
    "conversion_timestamp",
    "conversion_id",
    "attribution",
    "click",
    "click_pos",
    "click_nb",
    "cost",
    "cpo",
    "time_since_last_click",
    "cat1",
    "cat2",
    "cat3",
    "cat4",
    "cat5",
    "cat6",
    "cat7",
    "cat8",
    "cat9",
]

# Headerless Criteo attribution file column order.
CRITEO_HEADERLESS_ORDER = CRITEO_COLUMNS


@dataclass
class ValidationResult:
    ok: bool
    row_count: int
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    invalid_row_count: int = 0

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "row_count": self.row_count,
            "errors": self.errors,
            "warnings": self.warnings,
            "invalid_row_count": self.invalid_row_count,
        }


def _flag_invalid(mask: pd.Series) -> pd.Series:
    return mask.fillna(True)


def validate_impressions(frame: pd.DataFrame, *, source: str = "synthetic") -> tuple[ValidationResult, pd.DataFrame]:
    """Validate impression rows and return the rows that pass.

    Synthetic input must be clean. Criteo input may drop a small invalid
    tail; those rows are counted and the load continues when some rows remain.
    """
    errors: list[str] = []
    warnings: list[str] = []
    missing = [column for column in CRITEO_COLUMNS if column not in frame.columns]
    if missing:
        return (
            ValidationResult(
                ok=False,
                row_count=int(len(frame)),
                errors=[f"Missing required columns: {', '.join(missing)}"],
            ),
            frame.iloc[0:0].copy(),
        )

    data = frame.copy()
    invalid = pd.Series(False, index=data.index)

    for column in ("click", "conversion", "attribution"):
        values = pd.to_numeric(data[column], errors="coerce")
        bad = _flag_invalid(~values.isin([0, 1]))
        if bad.any():
            warnings.append(f"{int(bad.sum())} rows have {column} outside {{0, 1}}")
        invalid = invalid | bad
        data[column] = values

    for column in ("timestamp", "cost", "cpo", "conversion_timestamp", "conversion_id"):
        data[column] = pd.to_numeric(data[column], errors="coerce")

    bad_time = _flag_invalid(data["timestamp"].isna() | (data["timestamp"] < 0))
    if bad_time.any():
        warnings.append(f"{int(bad_time.sum())} rows have a negative or missing timestamp")
    invalid = invalid | bad_time

    bad_cost = _flag_invalid(data["cost"].isna() | (data["cost"] < 0))
    if bad_cost.any():
        warnings.append(f"{int(bad_cost.sum())} rows have a negative or missing cost")
    invalid = invalid | bad_cost

    bad_cpo = _flag_invalid(data["cpo"].isna() | (data["cpo"] < 0))
    if bad_cpo.any():
        warnings.append(f"{int(bad_cpo.sum())} rows have a negative or missing cpo")
    invalid = invalid | bad_cpo

    no_conv = data["conversion"] == 0
    bad_sentinel = no_conv & (
        (data["conversion_id"] != -1) | (data["conversion_timestamp"] != -1)
    )
    has_conv = data["conversion"] == 1
    bad_event = has_conv & (
        data["conversion_id"].isna()
        | (data["conversion_id"] <= 0)
        | data["conversion_timestamp"].isna()
        | (data["conversion_timestamp"] < data["timestamp"])
    )
    bad_keys = _flag_invalid(bad_sentinel | bad_event)
    if bad_keys.any():
        warnings.append(f"{int(bad_keys.sum())} rows break conversion-id sentinel rules")
    invalid = invalid | bad_keys

    bad_campaign = data["campaign"].isna()
    if bad_campaign.any():
        warnings.append(f"{int(bad_campaign.sum())} rows have no campaign id")
    invalid = invalid | bad_campaign.fillna(True)

    # Same conversion id must share one timestamp and one user.
    keyed = data.loc[(~invalid) & (data["conversion_id"] > 0), ["conversion_id", "conversion_timestamp", "uid"]]
    if not keyed.empty:
        counts = keyed.groupby("conversion_id").agg(
            timestamps=("conversion_timestamp", "nunique"),
            users=("uid", "nunique"),
        )
        bad_ids = set(counts.index[(counts["timestamps"] > 1) | (counts["users"] > 1)])
        if bad_ids:
            inconsistent = data["conversion_id"].isin(bad_ids)
            warnings.append(
                f"{len(bad_ids)} conversion ids have inconsistent timestamp or user keys"
            )
            invalid = invalid | inconsistent.fillna(False)

    invalid_count = int(invalid.sum())
    cleaned = data.loc[~invalid].copy()
    if invalid_count and source == "synthetic":
        errors.append(f"Synthetic data contains {invalid_count} invalid rows")
    elif invalid_count and cleaned.empty:
        errors.append("Every row failed validation")
    elif invalid_count:
        warnings.append(f"Dropped {invalid_count} invalid rows from {source} input")

    ok = not errors
    return (
        ValidationResult(
            ok=ok,
            row_count=int(len(frame)),
            errors=errors,
            warnings=warnings,
            invalid_row_count=invalid_count,
        ),
        cleaned,
    )
