"""PostgreSQL result-set Exact Match comparator (multiset/ordered, numeric tolerance, PG types)."""

from __future__ import annotations

import math
from collections import Counter, deque
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

NUMERIC_TOLERANCE = Decimal("0.01")


def _is_numeric(value: Any) -> bool:
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def _to_decimal(value: int | float | Decimal) -> Decimal | None:
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        try:
            return Decimal(str(value))
        except InvalidOperation:
            return None
    return Decimal(value)


def _numbers_match(left: int | float | Decimal, right: int | float | Decimal) -> bool:
    dec_left = _to_decimal(left)
    dec_right = _to_decimal(right)
    if dec_left is not None and dec_right is not None:
        return abs(dec_left - dec_right) <= NUMERIC_TOLERANCE
    # A finite value never matches a non-finite value (NaN / +/-Infinity).
    if dec_left is not None or dec_right is not None:
        return False

    f_left = float(left)
    f_right = float(right)
    if math.isnan(f_left) or math.isnan(f_right):
        return False
    return f_left == f_right


def _datetimes_match(left: datetime, right: datetime) -> bool:
    left_aware = left.tzinfo is not None and left.utcoffset() is not None
    right_aware = right.tzinfo is not None and right.utcoffset() is not None
    if left_aware != right_aware:
        return False
    if left_aware:
        return left.astimezone(UTC) == right.astimezone(UTC)
    return left == right


def _cells_match(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is None and right is None
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if _is_numeric(left) and _is_numeric(right):
        return _numbers_match(left, right)
    if _is_numeric(left) or _is_numeric(right):
        return False
    if isinstance(left, datetime) or isinstance(right, datetime):
        return (
            isinstance(left, datetime)
            and isinstance(right, datetime)
            and _datetimes_match(left, right)
        )
    if isinstance(left, date) or isinstance(right, date):
        return isinstance(left, date) and isinstance(right, date) and left == right
    if isinstance(left, dict) and isinstance(right, dict):
        if left.keys() != right.keys():
            return False
        return all(_cells_match(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _cells_match(a, b) for a, b in zip(left, right, strict=True)
        )
    return bool(type(left) is type(right) and left == right)


def _rows_match(left: tuple[Any, ...], right: tuple[Any, ...]) -> bool:
    if len(left) != len(right):
        return False
    return all(_cells_match(a, b) for a, b in zip(left, right, strict=True))


def _bucket_key_for_cell(cell: Any) -> tuple[Any, ...]:
    if cell is None:
        return ("none",)
    if isinstance(cell, bool):
        return ("bool", cell)
    if _is_numeric(cell):
        return ("num",)
    if isinstance(cell, datetime):
        if cell.tzinfo is not None and cell.utcoffset() is not None:
            return ("dt_aware", cell.astimezone(UTC))
        return ("dt_naive", cell)
    if isinstance(cell, date):
        return ("date", cell)
    if isinstance(cell, (dict, list)):
        return ("complex", type(cell).__name__)
    try:
        hash(cell)
        return ("val", type(cell).__name__, cell)
    except TypeError:
        return ("complex", type(cell).__name__)


def _row_bucket_key(row: tuple[Any, ...]) -> tuple[tuple[Any, ...], ...]:
    return tuple(_bucket_key_for_cell(cell) for cell in row)


def _exact_numeric_signature(row: tuple[Any, ...], num_cols: Sequence[int]) -> tuple[Decimal, ...] | None:
    """Return canonical exact Decimal tuple for finite numeric columns, or None if non-finite."""
    values: list[Decimal] = []
    for col in num_cols:
        dec = _to_decimal(row[col])
        if dec is None:
            return None
        values.append(dec.normalize() if dec != 0 else Decimal(0))
    return tuple(values)


def _cancel_exact_matches(
    left_rows: Sequence[tuple[Any, ...]],
    right_rows: Sequence[tuple[Any, ...]],
    num_cols: Sequence[int],
) -> tuple[list[tuple[Any, ...]], list[tuple[Any, ...]]]:
    """Cancel zero-difference numeric rows in O(N) before tolerance matching."""
    right_by_sig: dict[tuple[Decimal, ...], list[tuple[Any, ...]]] = {}
    rem_right: list[tuple[Any, ...]] = []
    for row in right_rows:
        sig = _exact_numeric_signature(row, num_cols)
        if sig is None:
            rem_right.append(row)
        else:
            right_by_sig.setdefault(sig, []).append(row)

    rem_left: list[tuple[Any, ...]] = []
    for row in left_rows:
        sig = _exact_numeric_signature(row, num_cols)
        bucket = right_by_sig.get(sig) if sig is not None else None
        if bucket:
            bucket.pop()
        else:
            rem_left.append(row)

    for leftovers in right_by_sig.values():
        rem_right.extend(leftovers)
    return rem_left, rem_right


def _has_perfect_bipartite_matching(
    left_rows: Sequence[tuple[Any, ...]],
    right_rows: Sequence[tuple[Any, ...]],
    bucket_key: tuple[tuple[Any, ...], ...],
) -> bool:
    """Return True iff every left row can be paired 1-to-1 with a matching right row."""
    if len(left_rows) != len(right_rows):
        return False
    if not left_rows:
        return True

    has_complex = any(cell_key[0] == "complex" for cell_key in bucket_key)
    num_cols = [idx for idx, cell_key in enumerate(bucket_key) if cell_key[0] == "num"]

    # When a bucket has no numeric or complex cells, identical bucket_key already proves equality.
    if not has_complex and not num_cols:
        return True

    if not has_complex:
        left_rows, right_rows = _cancel_exact_matches(left_rows, right_rows, num_cols)
        if not left_rows:
            return True

    n = len(left_rows)

    # Optimal O(N log N) sorted pairing when rows vary along a single finite numeric column.
    if not has_complex and len(num_cols) == 1:
        col = num_cols[0]
        left_decs = [_to_decimal(row[col]) for row in left_rows]
        right_decs = [_to_decimal(row[col]) for row in right_rows]
        if all(d is not None for d in left_decs) and all(d is not None for d in right_decs):
            sorted_left = sorted(d for d in left_decs if d is not None)
            sorted_right = sorted(d for d in right_decs if d is not None)
            return all(
                abs(a - b) <= NUMERIC_TOLERANCE
                for a, b in zip(sorted_left, sorted_right, strict=True)
            )

    adjacency: list[list[int]] = [
        [j for j, r_row in enumerate(right_rows) if _rows_match(l_row, r_row)]
        for l_row in left_rows
    ]
    if any(not edges for edges in adjacency):
        return False

    # Iterative BFS augmenting-path maximum bipartite matching (avoids recursion limits).
    match_left: list[int] = [-1] * n
    match_right: list[int] = [-1] * n

    for start in range(n):
        parent_left: list[int] = [-1] * n
        parent_right: list[int] = [-1] * n
        visited_right: list[bool] = [False] * n
        queue: deque[int] = deque([start])
        found_right = -1

        while queue and found_right == -1:
            u = queue.popleft()
            for v in adjacency[u]:
                if visited_right[v]:
                    continue
                visited_right[v] = True
                parent_right[v] = u
                if match_right[v] == -1:
                    found_right = v
                    break
                next_u = match_right[v]
                parent_left[next_u] = v
                queue.append(next_u)

        if found_right == -1:
            return False

        cur_v = found_right
        while cur_v != -1:
            cur_u = parent_right[cur_v]
            prev_v = parent_left[cur_u]
            match_right[cur_v] = cur_u
            match_left[cur_u] = cur_v
            cur_v = prev_v

    return Counter(match_left)[-1] == 0


def results_equal(
    predicted_rows: tuple[tuple[Any, ...], ...],
    oracle_rows: tuple[tuple[Any, ...], ...],
    *,
    ordered: bool,
) -> bool:
    """Compare predicted and oracle PostgreSQL result sets ignoring column aliases."""
    if len(predicted_rows) != len(oracle_rows):
        return False
    if not predicted_rows:
        return True
    if ordered:
        return all(
            _rows_match(pred, oracle)
            for pred, oracle in zip(predicted_rows, oracle_rows, strict=True)
        )

    pred_buckets: dict[tuple[tuple[Any, ...], ...], list[tuple[Any, ...]]] = {}
    oracle_buckets: dict[tuple[tuple[Any, ...], ...], list[tuple[Any, ...]]] = {}
    for row in predicted_rows:
        pred_buckets.setdefault(_row_bucket_key(row), []).append(row)
    for row in oracle_rows:
        oracle_buckets.setdefault(_row_bucket_key(row), []).append(row)

    if pred_buckets.keys() != oracle_buckets.keys():
        return False

    for key, p_rows in pred_buckets.items():
        o_rows = oracle_buckets[key]
        if len(p_rows) != len(o_rows):
            return False
        if not _has_perfect_bipartite_matching(p_rows, o_rows, key):
            return False
    return True
