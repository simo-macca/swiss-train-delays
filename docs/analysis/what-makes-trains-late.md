# What makes Zurich S-Bahn trains late?

What the data says before any model is built: when trains are late, where delays start, how long they last, and how well simple rules predict them. The code behind every number and chart is in the notebook [`delays_explained.ipynb`](../../notebooks/delays_explained.ipynb).

## At a glance

| Question | Answer |
| --- | --- |
| How often is a train late (3 minutes or more)? | 4.6% of arrivals |
| When? | in the rush hours, and about twice as often in rain |
| Where do delays start? | 10% of the line sections, with 23% of the trains, start half of them |
| How long do they last? | a third of the late trains are late again half an hour later |
| How well can simple rules predict them? | poorly days ahead, well a few minutes ahead |

Data: 10.5 million arrivals on 512 days, from 13.07.2025 to 21.12.2026 (run of 22.12.2026). Days with a reduced timetable and extra trains are left out, except in the prediction test.

## When: in the rush hours, and more often in rain

![Line chart: late arrivals by hour of the day, in rain and in dry hours](figures/late_by_hour_and_rain.png)

The chart shows Monday to Friday. Trains are late most often around 8:00 and from 17:00 to 19:00, and the late share is higher in rain at every hour from 5:00 to 23:00. Rain could simply fall more often in busy hours or in autumn, so rainy hours were compared with dry ones of the same hour, kind of day and month: 9.2% late with rain, 4.3% without, 2.2 times as often.

## Where: a few sections start most delays

![Bar chart: the 12 sections where most delays start](figures/where_delays_start.png)

About 72% of the late arrivals were already late at the stop before (or left their first stop late), so counting late trains per station mostly shows where delays pass through. Counted where they start, half of the new delays come from 47 of 472 sections (two stops in a row, in one direction), which carry 23% of the trains.

- Around Zürich HB the risk per train is low, but so many trains pass that the delays add up.
- On sections such as Thalwil → Zürich Enge or Dielsdorf → Niederhasli, more than 10% of the trains that were on time become late, mostly by losing 2 minutes or more at once.
- On Rüschlikon → Kilchberg ZH almost no train loses 2 minutes; they typically lose about half a minute, and some slip past the 3-minute line.

## How long: a delay fades slowly

![Line chart: share of trains late at a later stop, by their state now](figures/how_long_delays_last.png)

A train that is late now is late again 5 stops later (about 19 minutes) in 46% of cases, against 3% for a train on time now. After 15 stops (about an hour) it is 15% against 5%. Only journeys long enough count, so long lines weigh more at the larger distances.

## How well can simple rules predict it?

![Bar chart: PR-AUC of five simple rules](figures/simple_rules.png)

Each rule looks up how often similar arrivals were late in the past. The rules learned from the days up to 31.08.2026 and were tested on the 112 days after, when 5.5% of arrivals were late. Where a train's earlier delay isn't known (for example at its first stops), the last two rules use the line and hour instead.

| Rule | PR-AUC | Really late among the 5% with the highest risk |
| --- | --- | --- |
| Overall share (guessing) | 0.055 | 5.5% |
| Line and hour | 0.117 | 16.7% |
| Line, hour and day type | 0.137 | 19.2% |
| The train's delay 5 stops before | 0.335 | 39.6% |
| The train's delay 1 stop before | 0.699 | 75.0% |

PR-AUC measures how well late arrivals are ranked above the others: 1 is perfect, guessing gives the share of late trains. These are the scores a model has to beat, and they show that the main choice is when the prediction is made: days ahead only the timetable is known, minutes ahead the train's own delay.

## Limits

- These are links, not proven causes. Rain may partly stand for days with bad weather in general.
- Only S-Bahn trains that call at a station in the city of Zürich or at the airport are in the data. Delays caused by long-distance or freight trains can't be traced.
- The data doesn't say why a train lost time.
- The 3-minute line matters: on some sections many delays are trains that were already 1 to 3 minutes late.

## Sources

Train times: opentransportdata.swiss. Weather: MeteoSwiss. Details and licences: [IstDaten](../reference/data/istdaten.md), [MeteoSwiss weather](../reference/data/meteoswiss-weather.md).
