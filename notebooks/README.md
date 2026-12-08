# Notebooks

Start with [00-start-here](00-start-here.ipynb). It gives the question, the data, the results
and the weak spots in one place. The others each go deeper into one part.

| # | Notebook | Question it answers |
|---|---|---|
| 0 | [00-start-here](00-start-here.ipynb) | What was asked, what was found, and how well it works |
| 1 | [01-the-data](01-the-data.ipynb) | What are the ground and satellite records, and what had to be fixed in them? |
| 2 | [02-predicting-leaf-area](02-predicting-leaf-area.ipynb) | How was the model built and tested, and how far ahead can it forecast? |
| 3 | [03-how-noisy-is-each-measurement](03-how-noisy-is-each-measurement.ipynb) | How much error does each measurement carry, with none treated as truth? |
| 4 | [04-open-questions](04-open-questions.ipynb) | Sun angle, the unfinished studies, and report numbers no code makes yet |

Every number in these notebooks is printed by a function in [`results/`](../results/__init__.py).
`python -m results` prints all the headline numbers with the function behind each one, and
`python -m results --code NAME` prints that function's code.

The older notebooks inside each package folder (`wp0/`, `s1/`, `s7/`, `s8/`, `study2/`) are the
detailed working record. They use the project's internal study codes and some of their saved
outputs predate the last data update. Read these five first.

## Running them

From the repository folder, with `HF_DATA_ROOT` set and the package outputs built (see
[docs/recreating-the-results.md](../docs/recreating-the-results.md)):

```
py -3 -m pip install -r requirements.txt
py -3 -m jupyter nbconvert --to notebook --execute --inplace notebooks/*.ipynb
```

## Words used

| # | Word | Meaning here |
|---|---|---|
| 1 | Cross-validation | Fit on part of the data, test on the rest, repeat so every pair is tested once |
| 2 | EMS tower | The Environmental Measurement Station at Harvard Forest; the plots are a grid around it |
| 3 | EVI2, NDVI, NIRv | Three ways of combining red and near-infrared reflectance into a greenness number |
| 4 | Field campaign | Ground visits within 3 days of each other, treated as one trip |
| 5 | HF069, HF365, HF375 | Harvard Forest archive datasets: ground leaf area, the published satellite record, plot locations |
| 6 | HLS v2.0 | NASA's Harmonized Landsat Sentinel-2 surface reflectance, 30 m |
| 7 | LAI, PAI | Leaf area index; plant area index (leaves plus branches), which is what the ground instrument reads |
| 8 | MODIS | A 500 m satellite leaf area product, used here only as the third measurement in notebook 3 |
| 9 | Pair | One ground reading matched to the nearest clear satellite pass within 3 days |
| 10 | R², RMSE | Share of the variation the model explains; typical size of its error, in LAI units |
| 11 | Ridge regression | A straight-line fit with a penalty that keeps any one input from dominating |
| 12 | Solar zenith angle (SZA) | How far the sun is from straight overhead |
| 13 | Triple collocation | Estimating each of three measurements' error from how they agree, with no truth needed |
