"""DATA ACQUISITION (pipeline stage S1): the external API fetchers the run/manual/build_*.py scripts use (BLS,
FRED, Yahoo Finance). Never called by a run (no live API calls from runs or tests); a run only reads what these
scripts saved (raw_data.py) and the founding fits they wrote.

One fetch_<source>_* function per API, all returning the same row shape -- a list of {"year", "period"
("M01".."M12"), "periodName", "value"} dicts -- so everything downstream (filter_monthly here, then
raw_data.save_raw_csv / load_raw_csv / to_monthly_series, then models.ou.fit_annual_ou) works identically
whatever the source. Files go to the workspace (workspace.Workspace.raw_csv_path / model_fit_path).
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import requests
import yfinance as yf


BLS_API_URL = "https://api.bls.gov/publicAPI/v2/timeseries/data/"
# BLS API v2's per-request limits: a registration key raises them, but doesn't require them —
# a small one-off historical pull (a handful of requests) works fine without a key at all.
BLS_MAX_YEARS_WITH_KEY = 20
BLS_MAX_YEARS_WITHOUT_KEY = 10


def _year_chunks(start_year: int, end_year: int, max_span: int) -> list[tuple[int, int]]:
    """Splits [start_year, end_year] into chunks no wider than max_span years, to respect the
    BLS API's per-request span limit."""
    chunks = []
    chunk_start = start_year
    while chunk_start <= end_year:
        chunk_end = min(chunk_start + max_span - 1, end_year)
        chunks.append((chunk_start, chunk_end))
        chunk_start = chunk_end + 1
    return chunks


def fetch_bls_series(series_id: str, start_year: int, end_year: int, api_key: str | None = None) -> list[dict[str, Any]]:
    """Pulls one BLS series over [start_year, end_year], transparently chunking requests to
    respect the API's per-request year-span limit. Works with or without a registration key
    (pass api_key if you have one) — omits it from the request entirely if none is given, using
    the lower unregistered limits instead of failing. Returns every observation (all
    periodicities BLS reports for this series — filter with filter_monthly() if you only want
    monthly points), sorted chronologically ascending regardless of how BLS ordered each chunk
    internally.
    """
    max_span = BLS_MAX_YEARS_WITH_KEY if api_key else BLS_MAX_YEARS_WITHOUT_KEY
    all_points: list[dict[str, Any]] = []
    for chunk_start, chunk_end in _year_chunks(start_year, end_year, max_span):
        payload = {
            "seriesid": [series_id],
            "startyear": str(chunk_start),
            "endyear": str(chunk_end),
        }
        if api_key:
            payload["registrationkey"] = api_key
        response = requests.post(BLS_API_URL, json=payload, timeout=30)
        response.raise_for_status()
        body = response.json()
        if body.get("status") != "REQUEST_SUCCEEDED":
            raise RuntimeError(
                f"BLS API request failed for {series_id} {chunk_start}-{chunk_end}: {body.get('message')}"
            )
        series_list = body["Results"]["series"]
        if not series_list or not series_list[0].get("data"):
            raise RuntimeError(f"BLS API returned no data for {series_id} {chunk_start}-{chunk_end}")
        all_points.extend(series_list[0]["data"])

    all_points.sort(key=lambda p: (int(p["year"]), p["period"]))
    return all_points


FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"


def fetch_fred_series(series_id: str) -> list[dict[str, Any]]:
    """Pulls one FRED series' entire available history via its CSV endpoint -- no API key, no
    rate limit, no date-range parameter (FRED always returns everything it has; slice the result
    afterward if you need less). Returns the same year/period/periodName/value row shape
    fetch_bls_series does (see module docstring), so the rest of a manual script's pipeline
    (filter_monthly, save_raw_csv/load_raw_csv, to_monthly_series, models.ou.fit_annual_ou, ...)
    doesn't need to know or care which source a series came from.

    Values are kept as FRED wrote them, unconverted -- including FRED's own placeholder for a
    missing/not-yet-published observation ("."), which parse_numeric_value (used by
    to_monthly_series) already treats as NaN the same way it does BLS's "-". This keeps workspace/data/raw/'s
    CSV a faithful copy of what the source actually returned, same as for BLS.

    Only meaningfully supports series FRED reports at MONTHLY-or-finer frequency -- period is
    always written as "M<month>", so a quarterly/annual series would be mislabeled.
    """
    series = pd.read_csv(f"{FRED_CSV_URL}?id={series_id}", index_col=0, parse_dates=True).iloc[:, 0]
    if series.empty:
        raise RuntimeError(f"FRED returned no data for series {series_id!r}")
    return [
        {
            "year": str(date.year),
            "period": f"M{date.month:02d}",
            "periodName": date.strftime("%B"),
            "value": str(value),
        }
        for date, value in series.items()
    ]


def fetch_yfinance_series(ticker: str, start: str) -> list[dict[str, Any]]:
    """Pulls one ticker's monthly closing price history via yfinance, from `start` (an ISO
    "YYYY-MM-DD" date) through today -- no API key, no rate limit, one request regardless of span.
    Returns the same year/period/periodName/value row shape fetch_bls_series/fetch_fred_series do
    (see module docstring), so the rest of a manual script's pipeline doesn't need to know or care
    which source a series came from.

    Normalizes yfinance's own bar-date index (a monthly bar's date is whatever day yfinance
    happened to stamp it, not necessarily the 1st) to month-start Timestamps before reindexing to
    a complete monthly calendar via asfreq("MS") -- same reasoning as to_monthly_series's own
    reindex: keeps a later .shift(12) meaning "12 months," not "12 rows."

    Uses raw (auto_adjust=False) Close, not dividend/split-adjusted -- for an index ticker like
    "^GSPC" this is just the index's own price level, not a total-return series (no dividend
    stream is associated with the index itself for yfinance to adjust). If you need a dividends-
    reinvested return, pull a total-return ticker (e.g. "^SP500TR") instead -- that's a modeling
    choice for the caller, not something this function decides.
    """
    close = yf.download(ticker, start=start, interval="1mo", auto_adjust=False, progress=False)["Close"].squeeze()
    close.index = close.index.to_period("M").to_timestamp()
    close = close.asfreq("MS")
    if close.empty:
        raise RuntimeError(f"yfinance returned no data for ticker {ticker!r}")
    return [
        {
            "year": str(date.year),
            "period": f"M{date.month:02d}",
            "periodName": date.strftime("%B"),
            "value": str(value),
        }
        for date, value in close.items()
    ]


def filter_monthly(data_points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Keeps only monthly observations (period M01-M12), dropping annual averages (M13) and any
    other non-monthly periodicity a source might include for a given series. A no-op for sources
    that only ever report monthly periods to begin with (e.g. fetch_fred_series, fetch_yfinance_
    series with interval="1mo") -- kept in the pipeline anyway so every manual script follows the
    same fetch -> filter_monthly -> save_raw_csv shape regardless of source."""
    return [p for p in data_points if p["period"].startswith("M") and p["period"] != "M13"]
