# Makes the Parquet files that the tests read. Needs pyarrow.
import datetime as dt
import decimal
import os

import pyarrow as pa
import pyarrow.parquet as pq

os.chdir(os.path.dirname(os.path.abspath(__file__)))

pq.write_table(pa.table({
    "id": pa.array([1, 2, 3], pa.int64()),
    "small": pa.array([-1, None, 127], pa.int8()),
    "big": pa.array([1, 2**64 - 1, None], pa.uint64()),
    "x": pa.array([0.1, float("nan"), -2.5e300], pa.float64()),
    "half": pa.array([0.5, 1.25, None], pa.float32()),
    "ok": pa.array([True, None, False]),
    "name": pa.array(["Zoë", None, "a\nb"]),
    "day": pa.array([dt.date(2026, 12, 31), dt.date(1969, 2, 28), None]),
    "at": pa.array([dt.datetime(2026, 12, 31, 10, 0, 0, 500000), None, dt.datetime(1969, 12, 31, 23, 59, 59)],
                   pa.timestamp("us")),
    "price": pa.array([decimal.Decimal("12.34"), decimal.Decimal("-0.05"), None], pa.decimal128(9, 2)),
    "raw": pa.array([b"\x00\xff", b"text", None]),
}), "types.parquet", compression="snappy")

pq.write_table(pa.table({
    "title": ["One", "Two", "Three"],
    "chapters": pa.array([[{"title": "a", "pages": [1, 2]}, {"title": "b", "pages": []}], [], None],
                         pa.list_(pa.struct([("title", pa.string()), ("pages", pa.list_(pa.int32()))]))),
    "author": pa.array([{"name": "Ada", "born": 1815}, {"name": None, "born": None}, None]),
    "sales": pa.array([[("uk", 5), ("us", None)], [], None], pa.map_(pa.string(), pa.int32())),
}), "nested.parquet", compression="zstd", data_page_version="2.0")

# Several pages in several groups of rows, for each way of packing them.
rows = 5000
table = pa.table({
    "n": pa.array([i * 7 % 1000 - 500 for i in range(rows)], pa.int64()),
    "s": [f"item {i // 3}" if i % 10 else None for i in range(rows)],
    "d": [i / 4 for i in range(rows)],
    "k": [["red", "green", "blue"][i % 3] for i in range(rows)],
})
for name, codec, version, encodings in [
    ("plain", "snappy", "1.0", {"n": "PLAIN", "s": "PLAIN"}),
    ("delta", "gzip", "2.0", {"n": "DELTA_BINARY_PACKED", "s": "DELTA_BYTE_ARRAY", "k": "DELTA_LENGTH_BYTE_ARRAY"}),
    ("split", "lz4", "1.0", {"n": "BYTE_STREAM_SPLIT", "d": "BYTE_STREAM_SPLIT"}),
    ("dictionary", "zstd", "2.0", None),
]:
    pq.write_table(table, name + ".parquet", compression=codec, data_page_version=version, column_encoding=encodings,
                   use_dictionary=encodings is None, row_group_size=2000, data_page_size=4000, write_batch_size=500)
