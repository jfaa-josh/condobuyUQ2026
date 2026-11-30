"""Exact, type-preserving serialization of result data for the run database (see store.py).

`pack(obj) -> bytes` / `unpack(bytes) -> obj` round-trip the values stages and plots work with: dicts, lists,
tuples, str/int/float/bool/None, numpy scalars and arrays, pandas DataFrame/Series (with their index, including
datetime and period indexes), Timestamps and dates. Floats round-trip EXACTLY (Python's float repr is the shortest
string that reads back to the same double; NaN/inf are kept), so a plot drawn from saved data is the plot the run
would have drawn. Encoded as tagged JSON, then zlib-compressed.

Anything else raises TypeError instead of being silently stringified -- a stage result that holds an object
(e.g. a TaxJurisdiction) must say what to keep (see store.RunHandle.save_stage_result's `exclude`).
"""

from __future__ import annotations

import datetime as dt
import json
import zlib
from typing import Any

import numpy as np
import pandas as pd

_TAG = "__t__"


def _encode_index(index: pd.Index) -> dict[str, Any]:
    if isinstance(index, pd.MultiIndex):
        raise TypeError("MultiIndex is not supported")
    if isinstance(index, pd.DatetimeIndex):
        return {_TAG: "dtindex", "values": [ts.isoformat() for ts in index], "name": index.name,
                "freq": index.freqstr}
    if isinstance(index, pd.PeriodIndex):
        return {_TAG: "pindex", "values": [str(p) for p in index], "freq": index.freqstr, "name": index.name}
    if isinstance(index, pd.RangeIndex):
        return {_TAG: "rindex", "start": int(index.start), "stop": int(index.stop), "step": int(index.step),
                "name": index.name}
    return {_TAG: "index", "values": [encode(v) for v in index], "dtype": str(index.dtype), "name": index.name}


def _decode_index(data: dict[str, Any]) -> pd.Index:
    kind = data[_TAG]
    if kind == "dtindex":
        index = pd.DatetimeIndex([pd.Timestamp(v) for v in data["values"]], name=data["name"])
        if data.get("freq"):
            index.freq = data["freq"]
        return index
    if kind == "pindex":
        return pd.PeriodIndex(data["values"], freq=data["freq"], name=data["name"])
    if kind == "rindex":
        return pd.RangeIndex(data["start"], data["stop"], data["step"], name=data["name"])
    values = [decode(v) for v in data["values"]]
    dtype = data["dtype"]
    return pd.Index(values, dtype=None if dtype == "object" else dtype, name=data["name"])


def encode(obj: Any) -> Any:
    """obj -> a JSON-serializable structure (tagged where JSON would lose the type)."""
    if obj is None or isinstance(obj, (str, bool)):
        return obj
    if isinstance(obj, (int, float)) and not isinstance(obj, (np.integer, np.floating)):
        return obj
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    if isinstance(obj, dict):
        if all(isinstance(k, str) for k in obj) and _TAG not in obj:
            return {k: encode(v) for k, v in obj.items()}
        return {_TAG: "dict", "items": [[encode(k), encode(v)] for k, v in obj.items()]}
    if isinstance(obj, list):
        return [encode(v) for v in obj]
    if isinstance(obj, tuple):
        return {_TAG: "tuple", "items": [encode(v) for v in obj]}
    if isinstance(obj, np.ndarray):
        if obj.dtype == object:
            return {_TAG: "ndarray_obj", "shape": list(obj.shape), "items": [encode(v) for v in obj.ravel().tolist()]}
        return {_TAG: "ndarray", "dtype": obj.dtype.str, "shape": list(obj.shape), "items": obj.ravel().tolist()}
    if isinstance(obj, pd.DataFrame):
        return {_TAG: "dataframe", "columns": _encode_index(obj.columns), "index": _encode_index(obj.index),
                "dtypes": [str(t) for t in obj.dtypes],
                "data": [[encode(v) for v in col] for col in (obj[c].tolist() for c in obj.columns)]}
    if isinstance(obj, pd.Series):
        return {_TAG: "series", "index": _encode_index(obj.index), "dtype": str(obj.dtype), "name": encode(obj.name),
                "data": [encode(v) for v in obj.tolist()]}
    if isinstance(obj, pd.Index):
        return _encode_index(obj)
    if isinstance(obj, pd.Timestamp):
        return {_TAG: "timestamp", "value": obj.isoformat()}
    if isinstance(obj, pd.Period):
        return {_TAG: "period", "value": str(obj), "freq": obj.freqstr}
    if isinstance(obj, dt.datetime):
        return {_TAG: "datetime", "value": obj.isoformat()}
    if isinstance(obj, dt.date):
        return {_TAG: "date", "value": obj.isoformat()}
    raise TypeError(f"can't serialize {type(obj).__module__}.{type(obj).__name__}")


def decode(obj: Any) -> Any:
    """The inverse of encode."""
    if isinstance(obj, list):
        return [decode(v) for v in obj]
    if not isinstance(obj, dict):
        return obj
    kind = obj.get(_TAG)
    if kind is None:
        return {k: decode(v) for k, v in obj.items()}
    if kind == "dict":
        return {_hashable(decode(k)): decode(v) for k, v in obj["items"]}
    if kind == "tuple":
        return tuple(decode(v) for v in obj["items"])
    if kind == "ndarray":
        return np.array(obj["items"], dtype=np.dtype(obj["dtype"])).reshape(obj["shape"])
    if kind == "ndarray_obj":
        return np.array([decode(v) for v in obj["items"]], dtype=object).reshape(obj["shape"])
    if kind == "dataframe":
        columns = _decode_index(obj["columns"])
        index = _decode_index(obj["index"])
        frame = pd.DataFrame({i: [decode(v) for v in col] for i, col in enumerate(obj["data"])}, index=index)
        frame.columns = columns
        for column, dtype in zip(frame.columns, obj["dtypes"], strict=True):
            if dtype != "object" and str(frame[column].dtype) != dtype:
                frame[column] = frame[column].astype(dtype)
        return frame
    if kind == "series":
        series = pd.Series([decode(v) for v in obj["data"]], index=_decode_index(obj["index"]), name=decode(obj["name"]))
        if obj["dtype"] != "object" and str(series.dtype) != obj["dtype"]:
            series = series.astype(obj["dtype"])
        return series
    if kind in ("index", "dtindex", "pindex", "rindex"):
        return _decode_index(obj)
    if kind == "timestamp":
        return pd.Timestamp(obj["value"])
    if kind == "period":
        return pd.Period(obj["value"], freq=obj["freq"])
    if kind == "datetime":
        return dt.datetime.fromisoformat(obj["value"])
    if kind == "date":
        return dt.date.fromisoformat(obj["value"])
    raise ValueError(f"unknown serialized type {kind!r}")


def _hashable(value: Any) -> Any:
    return tuple(_hashable(v) for v in value) if isinstance(value, (list, tuple)) else value


def pack(obj: Any) -> bytes:
    """obj -> compressed bytes (exact float round-trip)."""
    return zlib.compress(json.dumps(encode(obj), separators=(",", ":"), allow_nan=True).encode("utf-8"), 6)


def unpack(data: bytes) -> Any:
    """The inverse of pack."""
    return decode(json.loads(zlib.decompress(data).decode("utf-8")))


def pack_json(obj: Any) -> bytes:
    """PLAIN JSON (no type tags), compressed -- for model fits, which the code has always written and read back as
    plain JSON (json.dump / json.load); keeps the loaded values exactly what the stages saw from fit.json files."""
    return zlib.compress(json.dumps(obj).encode("utf-8"), 6)


def unpack_json(data: bytes) -> Any:
    return json.loads(zlib.decompress(data).decode("utf-8"))
