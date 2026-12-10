"""S8: retrieving ground leaf area index from the reprocessed HF365 archive.

The target is HF069's plot measurement, not a satellite product. Every earlier
forecasting attempt in this project predicted MODIS ``Lai_500m`` from HF365
indices, which is one optical retrieval predicting another; S8 predicts the
thing on the ground.

**Three findings shape the design, and each was measured before any model was
fitted.**

*Day-of-year is most of the answer.* HF069 samples March to December, so 79 % of
plant-area-index variance is seasonal. A calendar with no satellite input at all
scores R2 0.7315 under leave-campaign-out (``results.main_scores()``). That is the baseline every
configuration is reported against, because a model that does not beat it has learned nothing about vegetation.

*Plot offsets are a separate signal the satellite cannot see.* 13.1 % of LAI variance lies between
plots on the same date, and the satellite cannot see it -- S1-06 measured
between-pixel spread inside a plot footprint at 2.1 % of the seasonal signal.
Added to the calendar, plot offsets raise R2 from 0.7315 to 0.7774 and the three
indices raise it to 0.8677 (``results.model_ladder()``). On top of both, the
offsets add a further 0.0322, to 0.8999. They are therefore a declared part of the model,
not a nuisance term. Four evaluations each answer their own question
(``s8.model`` defines them):

  1. **leave-campaign-out** -- hide field campaigns; every plot keeps its offset
  2. **leave-year-out** -- hide a calendar year; every plot keeps its offset
  3. **leave-plot-out** -- hide one plot; it has no offset of its own
  4. **leave-year-and-plot-out** -- hide a year and a fifth of the plots; training keeps
     only the other plots in the other years

*Zenith angle belongs to S4, not here.* SZA regressed on a day-of-year harmonic
returns R2 0.9927 with a residual sd of 1.21 degrees, so at this latitude and
near nadir it is the calendar wearing a hat. It is carried in the pair table for
inspection and is deliberately not a model feature. Illumination geometry earns
its keep where it varies within a day at a fixed canopy, which is S4's design.

**MODIS is excluded, by measurement.** Adding ``Lai_500m`` and ``Fpar_500m``
moved R2 from 0.9379 to 0.9376 on the 1,393 pairs it reaches
(``results.rejected_inputs()``). Its five cells differ by 0.152 LAI on a typical
date, so it cannot resolve plots; 35 % of its good-quality retrievals are flagged
saturated; 69 used the backup empirical algorithm, which is itself an NDVI
regression and circular against HLS predictors; and the data ordered ends 2020-12-26 (the product continues), costing
half the pairs.

**The target is derived, not observed.** HF069 measures plant area index -- the
instrument cannot tell a leaf from a branch. S8's LAI is ``PAI - min(PAI)`` per
plot, with the minimum taken over the LAI-2200 readings only (2015 on; see
``s8.data``). Under leave-plot-out the held-out plot's own minimum is not used:
its LAI is predicted PAI minus the mean minimum of the training plots. Both series
are fitted and reported, because with plot offsets in the model they differ only by
a constant the offsets already absorb, and saying so is cheaper than letting a reader
assume otherwise.

**Model.** Ridge regression, kept for its readable coefficients. Continuous inputs
are standardised and the penalty tuned inside each round. SVR, random forest and
gradient boosting are scored the same way by ``python -m s8 compare`` for
comparison; none beats ridge by more than 0.016 R2 on LAI. On PAI under
leave-plot-out the tree models beat it by up to 0.043.

**Day of year** enters as four columns: sine and cosine over one year and over half a
year (``s8.model.CALENDAR``), the same for every regressor. The raw day number is not
used: it jumps from 365 to 1 at New Year.
"""

__version__ = "0.1.0"
