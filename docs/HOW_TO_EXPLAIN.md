# How to explain this project

Figures are from [the evaluation](../reports/evaluation.md).

## In 30 seconds

India has hundreds of public air-quality stations, and some of their readings are wrong. Nothing in the
data says which. This project compares each station with the others in its city and learns the usual gap
between them. When that gap suddenly changes, it flags the station and says why. It catches 86% of
three-day faults that halve the reading. Small faults are much harder, and the site says so.

## In 2 minutes

**The problem.** A sensor can get stuck, clog, drift or fall silent. The reading is still published,
still goes into the city's average, and people still act on it.

**The idea.** You cannot judge a reading alone, but you can compare it. A station beside a road always
reads higher than one in a park, so a simple comparison would blame the wrong one. What matters is
whether the gap has changed. On Diwali every station rises together, the gap hardly moves, and nothing
is flagged for it.

**How it decides.** It takes the gap over the last three days, subtracts that station's usual gap, and
divides by how much the gap normally varies there. Past one limit the station "needs checking". Past a
second one, on the low side, it is "probably faulty". Simple rules catch stuck, silent, impossible and
spiking readings.

**Does it work?** Nobody has marked which past readings were wrong, so faults were added on purpose to
real 2026 data. Six methods were compared on earlier data first, and the test was run once. Halved
readings were caught in 86% of cases, also in three cities kept out of the design. Readings 30% too low
were caught in only 52%.

**In real life.** Of the 30 strongest real alerts of 2026, 12 looked like clear faults, 9 were possible
and 9 looked like real pollution or a sensor recovering. A flag is a reason to look, not proof.

## Twelve likely questions

**1. How do you know it's a fault and not real pollution?**
Often you can't be certain, and the app says so. But direction helps. A fire or building work can push
one station up, so high readings are only ever "needs checking". Hardly anything real makes one station
read far below its whole city for days. Among the reviewed alerts, 9 of 14 low ones were clear faults,
against 3 of 16 high ones.

**2. Why not deep learning?**
There are no labelled faults to learn from. A learned classifier was tested anyway, a gradient-boosted
one, and it did not beat the simple method overall (average test AUC 0.898 against 0.902). The simple one
can also explain every alert in a sentence. The classifier was better on one-day faults, and the
evaluation says so.

**3. How can you test it without knowing the real faults?**
By adding faults to real readings, where the right answer is then known. The weakness is that artificial
faults are tidier than real ones. That is why 30 real alerts were also reviewed by eye.

**4. What if several stations fail at once?**
The median copes with a few broken neighbours. If more than half of a city's stations disagree, the site
shows a warning for the city and judges none of them.

**5. Why three days?**
It suits the faults the project aims for, of about three days. On validation data (PM2.5) it beat a
one-day window on three-day faults (AUC 0.89 against 0.86) and on seven-day faults (0.86 against 0.83).
The cost is that faults of only one day are often missed. A one-day window is much better at those (0.87
against 0.66), and so has the better average over all three lengths (0.85 against 0.81).

**6. How often is it wrong?**
At the "needs checking" limit about 5% of ordinary moments were flagged as low and 6% as high. Some of
those were probably real faults already in the data, so the true rate is unknown.

**7. Isn't a slow drift invisible, if "normal" keeps adapting?**
It is harder. A second comparison sets the last 30 days against the 180 before them. A drift to half
over 14 days was caught in 72% of cases, typically after about 8 days.

**8. Does it work in a city it has not seen?**
Yes. Kolkata, Jaipur and Pune were left out of every choice. Halved readings were caught there in 86% of
cases too, though the range is wider because there are only 20 stations.

**9. Do faulty stations change a city's average?**
Over a year, a little: at most from 32.3 to 34.5 in 2026, in Bengaluru. On one day in a city with few
stations it can be a lot, up to 50%.

**10. Did you check it against an independent source?**
Yes, against US Embassy and consulate monitors in five cities. What the neighbours suggest follows them
closely from day to day (correlation 0.81 to 0.99), but is lower than the monitor in all five. So the
method is good at spotting change, not at giving exact levels.

**11. Is anyone accused of anything?**
No. Sensors fail for ordinary reasons. The site says a station needs checking, never why someone would
want it to read that way.

**12. What would make it better?**
Repair and calibration records from the station operators. They would show which alerts were right and
give the true rate of false alarms.
