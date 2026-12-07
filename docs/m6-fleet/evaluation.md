# M6 fleet: evaluation

M6 has two AI parts: a travel-time model that gives arrival estimates (FR46.14) and a route planner (FR46.16). Each is compared with the rule a dispatcher would use by hand. Both evaluations use simulated data, because no catering company's trip history was available during Increment 3. The numbers below come from one run of:

```bash
cd backend
python -m app.modules.fleet.ai.evaluate 100
```

The script is deterministic (fixed random seeds), so running it again gives the same numbers.

## 1. Travel-time (ETA) model

Data: 20,000 simulated trips for training and 4,000 for testing, drawn from a separate random stream. Trips run from 0.3 to 60 km in a straight line, at every hour of the day and every day of the week. The simulator is described in [design.md](design.md#6-the-ai-parts).

Baseline: road distance is 1.3 times the straight line, driven at 30 km/h.

| Measure (4,000 held-out trips) | Model | Baseline |
|---|---|---|
| Mean absolute error | 2.48 min | 12.78 min |
| Mean absolute percentage error | 12.8% | 56.4% |
| Estimates within 15% (or 3 min) of the actual time | 85.0% | 18.0% |

The model's average error is about a fifth of the baseline's. The baseline is wrong in a predictable way: it is too slow for long highway trips and too fast in the evening rush, and a single average speed cannot be right for both. Training takes under a second, so the API trains the model on first use when no saved copy exists.

The test `test_eta_model_beats_fixed_speed` retrains on a smaller set and checks that the model's error stays below half the baseline's.

## 2. Route planner

Data: 100 simulated days. Each has a depot in Islamabad (F-8), 2 to 4 vehicles with capacities of 800, 1,200 or 1,500 kg, and 8 to 18 stops spread from Rawalpindi to Bani Gala. Each stop has an arrival window of 45 to 120 minutes opening between 30 minutes and 6 hours after the vehicles leave, 15 to 45 minutes on site and a load of 50 to 400 kg. The vehicles leave at 1 pm on a Saturday in wedding season. Both methods use the same driving times from the ETA model.

Baseline: first come, first served. Stops are taken in order of their window, and each goes to whichever vehicle can reach it soonest.

| Measure (mean of 100 days) | OR-Tools planner | First-come baseline |
|---|---|---|
| Driving time per day | 323 min | 404 min |
| Stops reached inside their window | 93.0% | 85.4% |
| Stops late, per day | 0 | 0.91 |
| Stops that could not be fitted, per day | 1.10 | 0 |
| Time to plan | 1.00 s (1 s limit) | under 0.01 s |

The planner needed 20.2% less driving and reached more stops on time. The two methods fail in different ways, and the table should be read with that in mind. The baseline never refuses a stop; it sends a vehicle late. The planner never sends a vehicle late; when no vehicle can make a window, it lists the stop as "could not be fitted" so the manager can add a vehicle, widen the window or leave earlier. Part of the driving saving comes from those unfitted stops, about 1 in 13. Counting an unfitted stop as a failure, the planner still reaches 93.0% of stops on time against 85.4%.

In the app the solver gets 3 seconds, not 1, so its routes are at least as good as these.

The test `test_route_planner_beats_baseline` checks on five simulated days that every planned stop is inside its window, no vehicle is over capacity, every stop is either planned or listed, and the total driving is below the baseline's.

## 3. Behaviour tests

`backend/tests/test_fleet.py` has 20 tests that cover FR46.1 to FR46.17, including the two above. They run against the real database, like the rest of the suite. Among other things they check:

- the arrival geofence (a fix about 90 m from a stop marks it arrived);
- refusal of impossible, future-dated and inaccurate positions;
- both WebSockets, including refusal of a driver's token on the live map;
- the tracker endpoint with GET and POST, a wrong key and a replaced key;
- late-arrival, lost-signal and late-departure alerts;
- that a proposed plan saves nothing until approved;
- that one company cannot see or use another company's vehicles, places or trips.

All 107 backend tests passed on the branch (87 from earlier modules and 20 for M6).

## 4. Limits and next steps

- Both evaluations use simulated data. Once a company has run trips through PULSE, the recorded start and arrival times can be used to retrain the ETA model and to measure its real error. That would be the honest number for the final report.
- The ETA model uses straight-line distance, so a river or a ring road that forces a long detour will be underestimated until real trips teach it. A routing engine such as OSRM, self-hosted, would fix this without a paid API.
- Driving times in the planner are taken at the departure hour for the whole day. Time-dependent travel times (slower at 6 pm than at 2 pm) are a known extension of the OR-Tools model.
- The live hub runs inside one API process. More than one worker needs a message broker.
