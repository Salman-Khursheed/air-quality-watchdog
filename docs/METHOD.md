# Method

How the detector decides, step by step, with one real case worked through. Settings are in
`config/settings.toml`. How well it works is in [the evaluation](../reports/evaluation.md).

## The idea

One reading alone says little: 200 µg/m³ is normal in Delhi in November and alarming in Bengaluru in
July. The other stations in the same city answer most of the question. But stations also differ for
good reasons. A roadside station always reads higher than one in a park.

So the detector does not ask "is this station different from its neighbours?" It asks **"has the
difference changed?"**

## 1. Clean the readings

- The source labels Indian time as UTC. The label is replaced, and the clock times are kept.
- Readings of 0 or below, and of 985 or above, are not measurements. They are removed and remembered.
- 15-minute readings are averaged by hour.

## 2. Measure the gap

For station *s* and hour *t*, all on the scale log(1 + reading):

> gap(s, t) = own reading − median of the other stations in the city

The log scale turns "half as much" into the same step at 20 and at 200. The median ignores one or two
broken neighbours. With fewer than 3 neighbours reporting, there is no gap and no judgement.

Every other station in the city counts equally. Giving nearer stations more weight was tested and did
not help.

## 3. Learn what is normal

| Name | Meaning | How it is worked out |
|---|---|---|
| H | the gap now | median gap of the last 72 hours |
| B | the normal gap | median gap of the 30 days before those 72 hours |
| D | the change | H − B |
| S | how much this station's gap usually changes | 1.4826 × median size of D over the 120 days before, at least 0.05 |
| **z** | how unusual the change is | **D ÷ S** |

Dividing by S matters. A steady station that shifts a little is more suspicious than a jumpy one that
shifts the same amount.

## 4. Compare with the limits

| PM2.5 score | Status |
|---|---|
| below −2.11 | needs checking |
| below −3.81 | probably faulty |
| above 1.85 | needs checking |

The limits were not chosen by hand. They are the scores that 5% and 1% of untouched readings passed in
the second half of 2025. PM10 has its own.

**A high reading is never called more than "needs checking".** Burning waste or building work beside
one station can raise it alone. Hardly anything real makes one station read far below the whole city.

## 5. Worked example: Jadavpur, Kolkata, 20 June 2026

![Readings and expected readings](../reports/images/worked_example.png)

At 07:00 the station read **3.3 µg/m³**. Its neighbours read:

| Neighbour | PM2.5, µg/m³ |
|---|---|
| Rabindra Bharati University | 18.6 |
| Bidhannagar | 18.9 |
| Rabindra Sarobar | 20.1 |
| Ballygunge | 20.4 |
| Victoria | 26 |

| Step | Sum | Result |
|---|---|---|
| Median of the neighbours | middle of 5 values | 20.1 |
| Gap this hour | log(1 + 3.3) − log(1 + 20.1) | -1.602 |
| H, median gap of 72 hours | | -0.147 |
| B, normal gap | | -0.015 |
| D, the change | -0.147 − (-0.015) | -0.133 |
| S, its usual change | | 0.063 |
| **z** | -0.133 ÷ 0.063 | **-2.12** |

The last row is worked out before rounding. The score has just passed the limit of
-2.11, so an alert opens. The gap of 72 hours is still small, because most of
those hours were normal. As the fault went on, the score reached 27.79 on the low side and the status
became "probably faulty". Over the alert's worst three days the station read about 3.4 while its
neighbours suggested about 23.2.

These figures come from `python -m aqwatch example`.

## 6. Follow an alert

- **Start.** Looking back from the hour the alert opened, the start is where the change began to add up
  (the CUSUM method). In the example that is the evening of 19 June.
- **Freeze.** Once the score passes the 1% limit, the normal gap is frozen. Otherwise a fault lasting a
  month would slowly become "normal".
- **End.** An alert closes after 24 hours back within the limit. The faulty hours are then left out of
  what the station learns from.
- **Slow changes.** A second comparison sets the last 30 days against the 180 days before them, to find
  drift that three days cannot show.
- **Permanent changes.** When a change is known to be real, such as a moved inlet, it can be accepted in
  the settings and the station starts again from that date.

## 7. Simple rules

These need no learning and run from a station's first day.

| Problem | Rule |
|---|---|
| Offline | no valid reading for 12 hours |
| Stuck | exactly the same reading for 6 hours |
| Impossible | out of range for 3 hours, or PM2.5 more than 10% above PM10 for 3 hours |
| Spike | one or two hours at least 3 times, and 50 µg/m³, away from both the expected level and the station's own last day |

Out-of-range readings are not flagged when the neighbours are also very high, as on Diwali night.

## 8. When it stays silent

- Fewer than 3 neighbours, or less than 30 days of history: "not enough data".
- More than half of a city's stations offline, or disagreeing with each other: a warning for the city
  and no judgement on single stations. There is nothing left to compare with.
- A station that moves more than 1 km starts again as new.

## 9. How it was chosen

Six methods were compared on data from the second half of 2025, by adding faults to real readings. The
[evaluation](../reports/evaluation.md) has the numbers, and the reasons are in section 8 of
[context.md](../context.md). In short, the adaptive gap beat fixed ones clearly, and a learned
classifier did not beat it overall.
