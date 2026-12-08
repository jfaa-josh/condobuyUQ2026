"""The holding time in months, split into HOLDING YEARS (year 1 = the 12 months from closing, ...). A holding time
that isn't a whole number of years (e.g. 18 months; user, 2026-12-07) ends with a SHORT final year: every yearly
figure (carrying costs, rent, taxes, the difference fund) covers only that year's months, and a yearly amount
stated per full year is prorated by months / 12.
"""

from __future__ import annotations


def year_count(horizon_months: int) -> int:
    """How many holding years the horizon touches (the last may be short): ceil(horizon_months / 12)."""
    return -(-int(horizon_months) // 12)


def holding_years(horizon_months: int) -> range:
    """1 .. year_count(horizon_months)."""
    return range(1, year_count(horizon_months) + 1)


def months_in_year(year: int, horizon_months: int) -> int:
    """How many of holding year `year`'s months fall before the sale: 12, or fewer in a short final year."""
    return max(0, min(12, int(horizon_months) - 12 * (year - 1)))


def year_fraction(year: int, horizon_months: int) -> float:
    """months_in_year / 12: the share of a full year's amount that falls in holding year `year`."""
    return months_in_year(year, horizon_months) / 12


def year_end_month(year: int, horizon_months: int) -> int:
    """The month offset at which holding year `year` ends (its yearly taxes are paid): 12 x year, or the sale month
    for a short final year."""
    return min(12 * year, int(horizon_months))


def holding_text(horizon_months: int) -> str:
    """Plain words for a holding time: "5 years", "1 year 6 months", "6 months"."""
    years, months = divmod(int(horizon_months), 12)
    parts = [f"{years} year{'s' * (years != 1)}"] * bool(years) + [f"{months} month{'s' * (months != 1)}"] * bool(months)
    return " ".join(parts) or "0 months"


def months_from_years(horizon_years: float) -> int:
    """A holding time stated in (possibly fractional) years, back in whole months: plot data passes horizon_years =
    horizon_months / 12 (whole years in runs before 2026-12-07)."""
    return int(round(float(horizon_years) * 12))
