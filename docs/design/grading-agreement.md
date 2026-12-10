# Calibrating grading agreement

The diamond describes how closely the judges scored the same material. Its level uses sample standard
deviation in points on the 0–100 scale. An exact zero score is a valid observation. A single grading has
no measurable spread.

## Observations

The December 10, 2026 calibration used 1,318 completed Gemini 3.8 Flash gradings (low effort) from 21
archived studies of real desktop and mobile captures. They cover 284 distinct capture hashes and 62 rubric
prompts. Each retained grade matched the findings in a saved provider response with recorded output-token
usage. Each answered the full rubric with a score from 0 to 100. We computed the weighted mean of the answers
for each grading, using the criterion weights supplied to the judge.

We pooled repeats only for identical capture bytes, rubric prompt, grader instructions, response schema, model
and effort. We deduplicated provider response IDs, using a digest of the response when the ID was absent.
This produced 569 sets of repeat totals. The [anonymized repeat totals](../../spikes/scorecards/results/agreement-repeat-totals.json)
preserve one set per array. They omit identifiers, page content and model explanations.

## Thresholds and checks

Fit the scale on the 68 sets with at least three gradings. These contain 316 gradings of 49 captures with 22
rubric prompts in ten studies. Each evaluation counts once. The 20th, 40th, 60th and 80th percentiles of
sample SD were 0.513, 1.573, 3.160 and 4.581 points. Rounding each to the nearest half point gives the
inclusive thresholds below. The 501 two-grading sets were reserved for a distribution check because a
two-sample SD depends entirely on one difference.

| Agreement | Sample SD in points | Fit sets | Two-grading sets | Median error on an omitted grading, points |
| --- | --- | ---: | ---: | ---: |
| Very high | 0 to 0.5 | 14 | 170 | 0.00 |
| High | Over 0.5 to 1.5 | 12 | 78 | 0.58 |
| Moderate | Over 1.5 to 3 | 14 | 84 | 2.18 |
| Low | Over 3 to 4.5 | 13 | 52 | 2.96 |
| Very low | Over 4.5 | 15 | 117 | 4.79 |

For the last column, we used all 60 sets with four or more gradings. We omitted each grading in turn, assigned
the diamond from the remaining gradings, and measured the absolute difference between their mean and the
omitted score. The 292 omissions yielded 59, 55, 62, 50 and 66 observations across the five bands. This is
an internal repeatability check. Omissions from the same evaluation are correlated. Leaving one study out
of the threshold fit moved the four unrounded cutoffs through 0.38–0.74, 1.28–2.22, 2.74–3.51 and 4.29–5.23.

A separate completed three-model, nine-grading Persona Score panel returned weighted totals of 55.15, 49.5,
53.25, 36.5, 37.5, 38.25, 80, 76.25 and 75. Its sample SD of 17.44 points puts it in the very-low agreement
band. One panel checks how the scale handles substantial disagreement across models. The fitting corpus uses
a single model family and a single marketing domain. Treat the cutoffs as empirical reference points and
repeat this comparison as representative mixed-Judge and other-domain data accumulates.

## Reproducing the mapping

Run this from the repository root using the Python standard library.

```python
import json
from pathlib import Path
from statistics import quantiles, stdev

samples = json.loads(Path("spikes/scorecards/results/agreement-repeat-totals.json").read_text())
spreads = [stdev(scores) for scores in samples if len(scores) >= 3]
cuts = quantiles(spreads, n=5, method="inclusive")
print([round(point * 2) / 2 for point in cuts])
```

Use the same point scale for repeated criterion scores and AI improvement checks. The fitted cohort consists of
weighted card totals. Research confidence has a separate meaning. The model rates the evidence for a specific
claim, summary or estimate on an ordinal five-level scale and gives its reason. Neither measure estimates
the probability that a score or claim is correct.
