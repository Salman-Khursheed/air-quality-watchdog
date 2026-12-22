# What the data looks like

Made by `python -m aqwatch explore`. The numbers are in `data_overview.json`.

## Three findings

1. **Gaps are common and uneven.** So far in 2026, Jodhpur is missing 2.6% of its
   PM2.5 hours and Bengaluru is missing 31.8%.
2. **Sensors do freeze.** Since June 2022, 156 stations have repeated one PM2.5
   value for 6 hours or longer, 1,437 times in all. The longest run lasted
   453 hours at Karve Road, Pune.
3. **Stations in a city move together.** On Diwali night 2026 Delhi's median rose from
   106 to 582 µg/m³, and 95% of its stations rose by more than half
   in the eight hours before the peak. Comparing a station with its neighbours cancels out events like this.

## Stations per city

226 stations in 22 cities reported PM2.5 in the last 30 days. Delhi alone has 59.

![Stations per city](images/stations_per_city.png)

## Missing hours

Counted from each station's first reading.

![Missing hours by city and year](images/missing_hours.png)

## Longest stuck runs

![Longest stuck runs](images/longest_stuck.png)

## A city-wide event

![Delhi on Diwali night](images/city_wide_event.png)
