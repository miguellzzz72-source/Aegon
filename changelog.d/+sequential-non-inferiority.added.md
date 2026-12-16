**Core:** `SequentialTest` implements the anytime-valid non-inferiority test
with two betting wallets, `scene_difference` reduces one scene's paired
attempts to an oriented difference, and `shuffled_order` draws a seeded scene
order without duplicate ids. The test validates its parameters, returns the
four guide states, estimates remaining scenes with the unguaranteed heuristic,
and round-trips its full state through JSON.

**New plugin commands:** `aegon-robots-gate sequential` validates a fixed
parameters file, initializes a seeded scene order with alternating first
versions, records one scene at a time into atomic JSON state, and reports the
state, wallets as capital multiples, drops and caveats as Markdown or JSON.
Multi-metric tests split `alpha_down = alpha / k` across wallet metrics,
safety metrics block on any new failure and require `ceil(3 / r)` clean scenes,
and `sequential simulate` repeats the guide's synthetic validation including
the hard case. Real-hardware A/A remains a documented manual step before
release decisions.
