# Where Did the Unit Go? — held-out cue-loss reader

This reader recalculates the cue-loss portion of the held-out second sample
from recorded aggregate counts. It does not run a converter, splitter,
scorer, retriever, or language model. The slice covers all 21 recorded
input–chunker conditions in the held-out cue-loss result and the two
preregistered cue-loss predictions; it is not a replay of the whole study.

## Run offline

Use Linux and CPython 3.12, with no packages to install. Extract the
qualified archive into a fresh scratch directory only after checking its
SHA-256 against the accompanying receipt. From inside the extraction, use
the **manifest SHA-256 from that receipt** (not a locally recomputed trust
anchor):

```sh
PIN='<manifest SHA-256 from the receipt>'
python3 -I -S -B replay.py --manifest-sha256 "$PIN" verify
python3 -I -S -B replay.py --manifest-sha256 "$PIN" replay
python3 -I -S -B test_replay.py "$PIN"
python3 -I -S -B replay.py --manifest-sha256 "$PIN" verify
```

The replay takes seconds, prints the matched report to stdout, and writes
nothing in the reader tree. Run again on the same extraction to reproduce
the report. A missing or changed input, mismatched comparison, or failed
calculation exits nonzero; no result is printed as a success in those cases.
Use separate OS network isolation if you need enforced offline execution.

## What the replay checks

`cue_counts.csv` is a projection of the recorded numerator (missing cues),
denominator (judged cue cells), and contributing-article count. The held-out
sample drew 150 articles; 84–88 contributed judged cells depending on the
input and chunker. Loss is missing divided by judged for that condition,
not by sampled articles. Denominators can differ within one input; neither
cells nor articles are summed across conditions.

`cue_loss.py` derives rates and threshold outcomes from those counts. It
runs in fresh temporary scratch without the comparator staged there.
`frozen_claims.json` holds the final claim registry's rates, display values,
and judged-cell denominators. Its contributing-article counts are registry
entries copied upstream from the same cue-loss result that supplies the
input counts. The frozen per-input threshold decisions also come from that
cue-loss result; their totals come from the claim registry. The registry
predates this reader and is not a separate experiment. The replay checks
complete JSON equality against this comparator after calculation.
`MANIFEST.json` pins the exact finite package (other than itself).

For the three inputs named in the threshold predictions, BPC lost at most
half as many cues by rate as recursive splitting and no more than sentence
splitting (3/3). The at-most-10% prediction held for only 2/3: publisher-table
Markdown lost 17/4,695 (0.4%), Docling lost 128/4,476 (2.9%), and pymupdf4llm
lost 480/4,359 (11.0%). The pypdf comparison is descriptive, not a fourth
prediction case: BPC and recursive splitting each lost 1,215/4,030 (30.1%).
Marker was optional and was not run for this sample.

## Limits

The aggregate counts cannot recover common-cell pairing, article-cluster
intervals, significance tests, or the original scoring. Caption/footnote
and answer results, retrieval, the primary study and other extensions are
outside this package, including their negative findings. No cell rows,
article IDs, texts, prompts, PDFs, model assets, or engine code are included.
This is an unpublished review snapshot, not a public release or an
anonymous reviewer download. Distribution remains a separate decision.

## License

The reader code uses the MIT license in [LICENSE](LICENSE). This does not
change the scope of the reader or license the original study materials.
