# Copyright (c) Meta Platforms, Inc. and affiliates.
#
# This source code is licensed under the MIT license found in the
# LICENSE file in the root directory of this source tree.

"""Recompute held-out table cue-loss rates from recorded aggregate counts."""

from __future__ import annotations

import csv
import json
import sys
from fractions import Fraction
from pathlib import Path

CONDITIONS: dict[str, tuple[str, ...]] = {
    "docling_std": (
        "bpc3",
        "bpc3l",
        "chonkie_tab",
        "dl_hybrid",
        "lc_rcts",
        "li_sentence",
    ),
    "pymupdf4llm": ("bpc3", "bpc3l", "chonkie_tab", "lc_rcts", "li_sentence"),
    "pypdf": ("bpc3", "bpc3l", "chonkie_tab", "lc_rcts", "li_sentence"),
    "ref_md": ("bpc3", "bpc3l", "chonkie_tab", "lc_rcts", "li_sentence"),
}
PREDICTION_INPUTS: tuple[str, ...] = ("docling_std", "pymupdf4llm", "ref_md")
FIELDS: tuple[str, ...] = ("input", "chunker", "judged", "missing", "articles")


def derive(path: Path) -> dict[str, object]:
    with path.open(encoding="ascii", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        if rows.fieldnames != list(FIELDS):
            raise ValueError("invalid count columns")
        claims = {}
        rates = {}
        for row in rows:
            if set(row) != set(FIELDS) or any(v is None for v in row.values()):
                raise ValueError("invalid count row")
            source, chunker = row["input"], row["chunker"]
            key = (source, chunker)
            if chunker not in CONDITIONS.get(source, ()) or key in rates:
                raise ValueError("unexpected or duplicate condition")
            fields = [row[name] for name in FIELDS[2:]]
            if any(
                not v.isascii() or not v.isdecimal() or v != str(int(v)) for v in fields
            ):
                raise ValueError("invalid count")
            judged, missing, articles = map(int, fields)
            if not 0 < articles <= min(judged, 150) or not 0 <= missing <= judged:
                raise ValueError("invalid count bounds")
            rate = missing / judged
            rates[key] = Fraction(missing, judged)
            claims[f"{source}/{chunker}"] = {
                "articles": articles,
                "judged": judged,
                "loss_rate": rate,
                "loss_percent_display": f"{100 * rate:.1f}",
            }
    if rates.keys() != {
        (source, ch) for source, chs in CONDITIONS.items() for ch in chs
    }:
        raise ValueError("missing condition")
    half_recursive = {}
    at_most_ten_percent = {}
    for source in PREDICTION_INPUTS:
        bpc = rates[source, "bpc3"]
        half_recursive[source] = (
            2 * bpc <= rates[source, "lc_rcts"] and bpc <= rates[source, "li_sentence"]
        )
        at_most_ten_percent[source] = bpc <= Fraction(1, 10)
    return {
        "conditions": claims,
        "predictions": {
            label: {"by_input": votes, "met": sum(votes.values()), "total": len(votes)}
            for label, votes in (
                ("half_recursive_and_no_worse_than_sentence", half_recursive),
                ("at_most_ten_percent", at_most_ten_percent),
            )
        },
    }


if __name__ == "__main__":
    print(
        json.dumps(derive(Path(sys.argv[1])), sort_keys=True, indent=2, allow_nan=False)
    )
