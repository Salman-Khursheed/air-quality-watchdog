# Evaluation

Made by `python -m aqwatch report` from `metrics.json`, `validation.json` and `realworld.json` in
this folder. The test period was scored once, on 2026-12-22, after every choice was fixed.

## In short

- **Large faults are found, small ones often are not.** When PM2.5 readings are halved for three
  days, 86% (83 to 88) of cases are flagged. At 30% too low it is
  52% (49 to 56), and at 20% too low only 31% (28 to 34). A station that
  reads a little low for a few days will usually go unnoticed.
- **It works in cities it was not built on.** In Kolkata, Jaipur, Pune, which were kept
  out of every choice, the first two are caught 86% and 50% of the time.
- **Flags are a reason to look, not proof.** Of the 30 strongest real alerts of 2026,
  one reviewer judged 12 to be clear faults, 9 possible and
  9 probably real readings.

Figures in brackets are 95% ranges, found by drawing the stations again at random many times.

## How it was tested

| Data | Used for |
|---|---|
| 2023-01-01 to 2025-07-01 (end not included) | building methods 1, 2 and 6 |
| 2025-07-01 to 2026-01-01 | comparing methods and choosing limits |
| 2026-01-01 to 2026-12-17 | one final test |
| Kolkata, Jaipur, Pune, all dates | kept out until the final test |

Real readings were damaged on purpose, in µg/m³, at 13,645 moments at
169 stations (1,881 moments at 20 stations in the
unseen cities). Each method was asked to tell the damaged readings from the untouched ones. The same
moments without damage give the false alarms.

**AUC** is the chance that a damaged case gets a higher score than an untouched one: 0.5 is
guessing, 1 is perfect. **The 5% limit** is the score that 5% of untouched validation cases passed,
and gives the status "needs checking". It is set separately for low and for high readings, so
together about twice as many are flagged. **The 1% limit** gives "probably faulty" for low readings.

## Six methods compared

| Method | PM2.5 validation | PM2.5 test | PM2.5 unseen cities | PM10 validation | PM10 test | PM10 unseen cities |
| --- | --- | --- | --- | --- | --- | --- |
| 1. Own usual level for the hour and month | 0.746 | 0.764 | 0.762 | 0.770 | 0.775 | 0.778 |
| 2. Fixed gap from the city median | 0.813 | 0.840 | 0.833 | 0.843 | 0.859 | 0.862 |
| 3. Adaptive gap | 0.891 | 0.905 | 0.909 | 0.917 | 0.930 | 0.937 |
| 4. Adaptive gap, scaled (used) | 0.892 | 0.902 | 0.906 | 0.916 | 0.927 | 0.934 |
| 5. The same with distance weights | 0.889 | 0.898 | 0.901 | 0.911 | 0.925 | 0.929 |
| 6. Gradient-boosted classifier | 0.888 | 0.898 | 0.895 | 0.907 | 0.922 | 0.919 |

![Average AUC of six methods](images/method_comparison.png)

The rule was to take the simplest method whose validation AUC is within 0.01 of the best. Methods 3
and 4 tie on that measure, and method 3 is simpler. Method 4 is used anyway, because the detector
has to work at fixed limits, and there it catches more of the hard cases:

| Method (validation, PM2.5) | 30% low at 5% | 50% low at 5% | 30% low at 1% | 50% low at 1% |
| --- | --- | --- | --- | --- |
| 3. Adaptive gap | 38% | 92% | 5% | 32% |
| 4. Adaptive gap, scaled (used) | 50% | 82% | 16% | 52% |
| 6. Gradient-boosted classifier | 40% | 77% | 14% | 42% |

Method 3 is better at one thing, halved readings at the 5% limit. Distance weights (method 5) and a
learned classifier (method 6) did not beat it on this comparison, so neither is used.

**A catch with the classifier.** Trained only on faults of the test's own length, it looked best at
three days and did badly at other lengths. Trained on random lengths, it was fairer everywhere and
clearly better than the chosen method on faults of one day. AUC by length of fault:

| Method | 24h | 72h | 168h | 336h |
| --- | --- | --- | --- | --- |
| 4. Adaptive gap, scaled | 0.66 | 0.89 | 0.86 | 0.81 |
| 6. Boosted, trained on the test lengths | 0.69 | 0.93 | 0.81 | 0.76 |
| 6. Boosted, trained on random lengths | 0.89 | 0.88 | 0.88 | 0.84 |

The chosen method looks at three days at a time, so it is slow to see one-day faults.

## Test results for the chosen method

### PM2.5, 169 stations in the cities used for design

| Fault | AUC | Caught at the 5% limit | Caught at the 1% limit | Hours until found (median, 5% limit) |
| --- | --- | --- | --- | --- |
| 20% too low, 3 days | 0.80 (0.79 to 0.81) | 31% (28 to 34) | 8% (6 to 9) | 45 |
| 30% too low, 3 days | 0.89 (0.88 to 0.90) | 52% (49 to 56) | 20% (17 to 24) | 42 |
| 50% too low, 3 days | 0.97 (0.96 to 0.97) | 86% (83 to 88) | 56% (52 to 60) | 36 |
| 30% too high, 3 days | 0.84 (0.82 to 0.85) | 45% (41 to 48) | 17% (15 to 20) | 45 |
| 50% too high, 3 days | 0.91 (0.90 to 0.92) | 67% (63 to 70) | 37% (33 to 41) | 39 |
| 100% too high, 3 days | 0.97 (0.97 to 0.98) | 90% (88 to 92) | 70% (66 to 74) | 36 |
| Slow drift to 50% too low, 14 days | 0.94 (0.93 to 0.95) | 72% (68 to 75) | 38% (34 to 43) | 186 |

### PM2.5, 20 stations in the unseen cities

| Fault | AUC | Caught at the 5% limit | Caught at the 1% limit | Hours until found (median, 5% limit) |
| --- | --- | --- | --- | --- |
| 20% too low, 3 days | 0.80 (0.78 to 0.83) | 27% (21 to 32) | 5% (3 to 7) | 42 |
| 30% too low, 3 days | 0.89 (0.87 to 0.92) | 50% (40 to 59) | 16% (11 to 21) | 45 |
| 50% too low, 3 days | 0.98 (0.97 to 0.98) | 86% (80 to 91) | 54% (42 to 66) | 36 |
| 30% too high, 3 days | 0.84 (0.81 to 0.87) | 41% (32 to 49) | 12% (8 to 16) | 45 |
| 50% too high, 3 days | 0.91 (0.89 to 0.93) | 66% (57 to 74) | 33% (22 to 43) | 42 |
| 100% too high, 3 days | 0.97 (0.96 to 0.98) | 90% (85 to 94) | 68% (57 to 78) | 36 |
| Slow drift to 50% too low, 14 days | 0.95 (0.93 to 0.96) | 71% (63 to 79) | 33% (23 to 42) | 195 |

### PM10, cities used for design

| Fault | AUC | Caught at the 5% limit | Caught at the 1% limit | Hours until found (median, 5% limit) |
| --- | --- | --- | --- | --- |
| 20% too low, 3 days | 0.84 (0.83 to 0.85) | 40% (37 to 44) | 15% (12 to 17) | 45 |
| 30% too low, 3 days | 0.92 (0.91 to 0.93) | 66% (62 to 69) | 35% (30 to 40) | 39 |
| 50% too low, 3 days | 0.98 (0.98 to 0.99) | 94% (92 to 95) | 77% (73 to 80) | 36 |
| 30% too high, 3 days | 0.87 (0.86 to 0.88) | 51% (47 to 54) | 21% (18 to 24) | 42 |
| 50% too high, 3 days | 0.94 (0.93 to 0.94) | 73% (70 to 76) | 43% (38 to 47) | 39 |
| 100% too high, 3 days | 0.98 (0.98 to 0.99) | 94% (92 to 95) | 76% (72 to 79) | 36 |
| Slow drift to 50% too low, 14 days | 0.96 (0.96 to 0.97) | 84% (81 to 86) | 59% (54 to 63) | 174 |

### PM10, unseen cities

| Fault | AUC | Caught at the 5% limit | Caught at the 1% limit | Hours until found (median, 5% limit) |
| --- | --- | --- | --- | --- |
| 20% too low, 3 days | 0.84 (0.82 to 0.86) | 35% (31 to 40) | 9% (7 to 10) | 48 |
| 30% too low, 3 days | 0.93 (0.91 to 0.94) | 66% (59 to 73) | 28% (22 to 33) | 42 |
| 50% too low, 3 days | 0.99 (0.98 to 0.99) | 96% (94 to 98) | 83% (75 to 89) | 36 |
| 30% too high, 3 days | 0.88 (0.86 to 0.89) | 47% (41 to 52) | 11% (8 to 14) | 48 |
| 50% too high, 3 days | 0.95 (0.93 to 0.96) | 77% (71 to 82) | 34% (27 to 40) | 39 |
| 100% too high, 3 days | 0.99 (0.98 to 0.99) | 96% (94 to 98) | 83% (76 to 88) | 36 |
| Slow drift to 50% too low, 14 days | 0.97 (0.96 to 0.98) | 87% (81 to 91) | 60% (51 to 68) | 183 |

### Simple rules, PM2.5

| Fault | Caught | Caught, unseen cities | False alarms |
| --- | --- | --- | --- |
| Stuck on one value, 6 hours | 100% (100 to 100) | 100% (100 to 100) | 0.3% (0.0 to 0.8) |
| Stuck on one value, 24 hours | 100% (100 to 100) | 100% (100 to 100) | 0.4% (0.1 to 1.0) |
| Stuck on one value, 3 days | 100% (100 to 100) | 100% (100 to 100) | 0.8% (0.4 to 1.5) |
| Spike to 5 times, 1 hour | 77% (75 to 78) | 80% (76 to 83) | 0.2% (0.1 to 0.3) |
| Spike to 5 times, 2 hours | 83% (81 to 84) | 85% (82 to 88) | 0.2% (0.1 to 0.4) |
| Silent, 12 hours | 100% (100 to 100) | 100% (100 to 100) | 0.0% (0.0 to 0.0) |
| Silent, 48 hours | 100% (100 to 100) | 100% (100 to 100) | 0.3% (0.2 to 0.5) |

### Simple rules, PM10

| Fault | Caught | Caught, unseen cities | False alarms |
| --- | --- | --- | --- |
| Stuck on one value, 6 hours | 100% (100 to 100) | 100% (100 to 100) | 0.2% (0.1 to 0.4) |
| Stuck on one value, 24 hours | 100% (100 to 100) | 100% (100 to 100) | 0.4% (0.2 to 0.7) |
| Stuck on one value, 3 days | 100% (100 to 100) | 100% (100 to 100) | 0.8% (0.4 to 1.2) |
| Spike to 5 times, 1 hour | 86% (85 to 87) | 90% (87 to 92) | 0.4% (0.2 to 0.5) |
| Spike to 5 times, 2 hours | 90% (89 to 91) | 92% (90 to 94) | 0.5% (0.3 to 0.8) |
| Silent, 12 hours | 100% (100 to 100) | 100% (100 to 100) | 0.0% (0.0 to 0.0) |
| Silent, 48 hours | 100% (100 to 100) | 100% (100 to 100) | 0.4% (0.2 to 0.6) |

Stuck and silent stations are always caught because the rule looks for exactly what was added. Their
false alarms are real stuck or silent runs already in the data. Spikes are missed when the air was
so clean that five times the reading is still less than 50 µg/m³ above it.

![Share of faults caught](images/faults_caught.png)

### False alarms on the test period, PM2.5

| Limit | Low side | High side |
| --- | --- | --- |
| 5% | 4.7% (4.2 to 5.2) | 6.0% (5.6 to 6.4) |
| 1% | 0.9% (0.8 to 1.1) | 1.4% (1.1 to 1.6) |

The limits held on new data on the low side. The high side gave slightly more alarms than intended.

## By city, PM2.5 at the 5% limit

| City | Stations | 30% too low | 50% too low | 50% too high |
| --- | --- | --- | --- | --- |
| Agra | 6 | 50% (36 to 64) | 87% (80 to 94) | 64% (47 to 80) |
| Ahmedabad | 8 | 41% (34 to 47) | 83% (77 to 88) | 57% (50 to 63) |
| Bengaluru | 11 | 36% (27 to 44) | 79% (70 to 87) | 60% (52 to 69) |
| Chennai | 7 | 45% (29 to 56) | 80% (61 to 93) | 56% (40 to 68) |
| Delhi | 38 | 72% (65 to 78) | 93% (88 to 97) | 83% (76 to 88) |
| Ghaziabad | 4 | 56% (45 to 65) | 97% (93 to 100) | 72% (62 to 82) |
| Howrah | 5 | 61% (50 to 70) | 96% (94 to 98) | 74% (61 to 84) |
| Hyderabad | 14 | 44% (35 to 55) | 84% (75 to 94) | 62% (49 to 75) |
| Indore | 5 | 75% (60 to 89) | 99% (98 to 100) | 89% (80 to 96) |
| Jaipur * | 6 | 40% (25 to 58) | 79% (70 to 91) | 55% (43 to 72) |
| Jodhpur | 5 | 52% (36 to 62) | 93% (86 to 98) | 68% (55 to 78) |
| Kolkata * | 7 | 62% (47 to 76) | 92% (86 to 97) | 76% (63 to 88) |
| Lucknow | 6 | 28% (23 to 32) | 70% (60 to 81) | 45% (38 to 53) |
| Meerut | 3 | 71% (11 to 100) | 88% (56 to 100) | 41% (22 to 50) |
| Moradabad | 6 | 72% (54 to 86) | 95% (87 to 100) | 83% (72 to 93) |
| Mumbai | 28 | 37% (31 to 43) | 76% (69 to 83) | 55% (48 to 62) |
| Navi Mumbai | 6 | 27% (22 to 34) | 70% (60 to 81) | 46% (37 to 57) |
| Noida | 4 | 72% (62 to 79) | 96% (89 to 100) | 85% (78 to 90) |
| Patna | 6 | 33% (26 to 40) | 75% (67 to 83) | 44% (38 to 51) |
| Pimpri-Chinchwad | 7 | 40% (31 to 48) | 86% (75 to 94) | 58% (46 to 71) |
| Pune * | 7 | 46% (31 to 57) | 85% (70 to 94) | 65% (51 to 76) |

\* not used for any choice. Cities with few stations have wide ranges. Not scored, because too few
stations there have readings from the build period: Greater Noida.

![Share caught in each city](images/caught_by_city.png)

## Main weakness

Nobody has marked which past readings were faulty. The "untouched" periods almost certainly contain
real faults, so some of what counts here as a false alarm is a correct one, and the true false-alarm
rate is not known. Artificial faults are also tidier than real ones.

## Checks against the real world

### The 30 strongest alerts of 2026

At most one alert per station, PM2.5, LOW and HIGH. Verdicts are one reviewer's judgement from
charts, not confirmed with the station operators. Every verdict and its reason is in
[real_alerts_review.csv](real_alerts_review.csv), with charts in
[1](images/real_alerts_1.png), [2](images/real_alerts_2.png), [3](images/real_alerts_3.png),
[4](images/real_alerts_4.png) and [5](images/real_alerts_5.png).

|  | Clear fault | Possible | Looks real |
| --- | --- | --- | --- |
| LOW | 9 | 3 | 2 |
| HIGH | 3 | 6 | 7 |

LOW alerts were far more often clear faults than HIGH ones, which is why HIGH never goes above
"needs checking". Some alerts were wrong for a telling reason: when a station recovers from a long
fault, its return to normal can look like a new problem.

### US Embassy and consulate monitors

What the neighbours suggest at each monitor's location (with distance weights) against what the
monitor read, PM2.5 in µg/m³:

| City | Hours | Dates | Correlation, hourly | Correlation, daily | Monitor average | Average gap |
| --- | --- | --- | --- | --- | --- | --- |
| Delhi | 33,391 | 2023-01-01 to 2026-11-23 | 0.958 | 0.987 | 93.2 | -1.7 |
| Chennai | 24,120 | 2023-01-01 to 2026-11-23 | 0.856 | 0.955 | 31.8 | -6.2 |
| Kolkata | 17,731 | 2023-01-01 to 2025-02-21 | 0.93 | 0.966 | 79.5 | -31.1 |
| Mumbai | 20,392 | 2023-01-01 to 2026-11-23 | 0.664 | 0.866 | 49.1 | -10.3 |
| Hyderabad | 23,967 | 2023-01-01 to 2026-04-06 | 0.68 | 0.812 | 49.2 | -14.8 |

The estimate follows the independent monitors well from day to day. It is lower than the monitor
in every city, most of all in Kolkata, so it is better for spotting change than for
giving an exact level.

### What flagged stations do to a city's average

Average PM2.5 with every station, and without stations that were probably faulty that day. Only
readings that are too low, stuck or impossible can be "probably faulty", so leaving them out mostly
raises the average.

Largest effect on the 2026 average:

| City | All stations | Without flagged | Days with a flag |
| --- | --- | --- | --- |
| Bengaluru | 32.3 | 34.5 | 72.3% |
| Ahmedabad | 43.3 | 45.6 | 85.0% |
| Agra | 43.3 | 45.3 | 70.6% |
| Indore | 38.6 | 40.2 | 45.6% |
| Mumbai | 31.8 | 33.1 | 100.0% |

Largest effect on one day:

| City | Day | All stations | Without flagged | Change | Flagged |
| --- | --- | --- | --- | --- | --- |
| Bengaluru | 2026-06-07 | 10.0 | 14.9 | +49.6% | 3 of 6 |
| Meerut | 2026-09-25 | 17.0 | 9.8 | -42.3% | 1 of 4 |
| Navi Mumbai | 2026-09-25 | 19.0 | 27.1 | +42.2% | 2 of 5 |
| Indore | 2026-08-01 | 5.9 | 8.1 | +37.0% | 2 of 5 |
| Patna | 2026-11-30 | 58.7 | 80.2 | +36.5% | 2 of 6 |
| Ahmedabad | 2026-07-07 | 19.2 | 26.0 | +35.4% | 3 of 8 |
| Ghaziabad | 2026-09-20 | 53.0 | 71.3 | +34.6% | 2 of 6 |
| Pimpri-Chinchwad | 2026-01-11 | 61.0 | 79.6 | +30.5% | 1 of 4 |

Over a year the effect is small. On a single day in a city with few stations it can be large.
