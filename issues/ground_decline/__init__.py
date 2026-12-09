"""Why does ground LAI fall from 2015 on while the satellite indices stay flat?

Raised by review step 3 (``results.ground_satellite_drift``): the model reads low
in 2015-2020 and high in 2021-2025 because peak-season ground LAI falls about
0.056 per year and EVI2/NDVI do not. This package splits the decline into the
leafless (wood + evergreen) part and the leaf part, checks it against the longer
record, the tree census and litterfall, and compares hemlock-rich plots with the
rest. See README.md in this folder.

    python -m issues.ground_decline fetch   # download the two extra HF069 tables
    python -m issues.ground_decline run     # print every table, write out/*.csv
"""
