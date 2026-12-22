# Race strategy, telemetry and season forecasting

## Ten questions a race engineer would ask

### 1. Who has sustainable pace?

First separate qualifying, clean race laps, traffic, pit-in, pit-out, safety car, virtual safety car, formation, restart, deleted, damage and mixed-weather laps. Estimate lap time as

```text
time = circuit reference + team-season effect + driver effect
     + fuel term + compound effect + tyre degradation(age)
     + track evolution + traffic penalty + management + error
```

Compare laps within the same session and weather band. Fuel mass is rarely observed. A declining fuel load makes older tyres look faster. Start with lap number and stint-relative trends as proxies. A robust alternative is median field-relative pace with matched compound, nearby laps and comparable traffic. Estimate long-run slope only when enough clean laps exist. Show raw and adjusted pace side by side. An apparent advantage of 0.2 seconds from three laps with unequal fuel plans deserves an uncertainty label.

### 2. Whose pit crew is fastest?

Measure four quantities separately.

| Measure | Calculation | Suitable comparison |
|---|---|---|
| Stationary service | Documented stop clock between stationary and release | Team crew efficiency |
| Lane transit | Pit exit time − pit entry time | Circuit and operational performance |
| Effective race loss | In-lap + out-lap − estimated clean pair under same conditions | Strategy cost |
| Queue or delay | Residual beyond expected service after controlling for context | Double stacking, traffic and repairs |

Example. If two clean laps would take 92.1 and 91.9 seconds, a pit pair of 98.6 and 107.2 costs 21.8 seconds. A 2.4-second service is just one component. Under neutralization, rivals may travel more slowly, shrinking relative loss even when stationary service is unchanged. Never subtract service from an already net loss twice. Group by circuit, year, green/SC/VSC and stop category. Mark drive-throughs, penalties, front-wing changes and delayed releases separately. Report median, p90, fastest valid service, count and race-block uncertainty. Shrink low-sample crew estimates. `open_analysis.py` ranks each available duration field independently and preserves its provider name. Validate semantics before naming a champion.

### 3. When will each driver pit?

Build an at-risk row for every eligible car at every cut. h(k) is the conditional probability of a stop on the kth forthcoming lap given survival to that lap. Then

```text
S(0) = 1
S(k) = product over j=1..k of (1 − h(j))
P(next stop exactly k) = S(k−1) h(k)
P(stop within K) = 1 − S(K)
```

With hazards .10, .20 and .40, the three-lap chance is 1−.90×.80×.60 = 56.8%. The individual first-stop probabilities are 10%, 18% and 28.8%. The rest is survival. Do not sum raw hazards. Forecast future covariates by scenario or train a direct horizon-specific model. Repeating today's hazard ignores tyre age and strategy changes. The prototype predicts only one step.

For retirement, red-flag tyre changes and pit entry, use competing hazards h_stop, h_retire and h_change with a joint softmax including “continue”. Multiply survival by 1−Σh_event. A race finishing without a stop is an administrative horizon. Missing observation can be censoring. Keep the no-more-stops probability visible. Features include age, compound, gap to rejoin, new-set inventory if known, teammate conflict, recent pace residuals, flag status and remaining laps. Never use final stint length. Confirm entry time before deciding whether the label belongs to the current or upcoming lap.

### 4. How long will the tyre last and what comes next?

Distinguish observed stint length, remaining competitive life, predicted strategic stop and safe physical life. Public timing supports estimates of the first three. It cannot certify safe tyre life. Define competitive life operationally, e.g. first sustained adjusted pace loss above 0.8 s/lap for three green laps under a specified reference. Validate threshold sensitivity.

Use a simple piecewise fit g(a)=α+βa+γ·max(0,a−κ)² plus warm-up term δ·exp(−a/τ). Estimate by tyre family, circuit, driver and session with partial pooling. Compare to a monotone spline after warm-up. Model a latent wear state with process noise, updated from noisy pace residuals by a state-space filter. A driver stops precisely when the tyre gets bad, so observed long stints are a selected sample. Model stop selection jointly or test inverse probability weighting. Show median and 10–90% competitive-life band. Clip forecasts to the race horizon without claiming the physical tyre expires there.

Fit a conditional classifier P(compound c | stop at k, H, scenario). Map weekend labels S/M/H to actual nominated specifications only when published. Consider intermediate and wet, reused sets, obligations satisfied, availability and red-flag changes. If inventory is unknown, show possible scenarios, never hard-mask assumed missing sets. For the marginal next compound sum S(k−1)h(k)·P(c | k) over laps and retain no-stop mass. The demo uses fixed illustrative nominal ages and a transparent rule for its next tyre.

### 5. Pit now, undercut or extend?

Let A trail B by 1.4 s. A pits now, B a lap later. A's net out-lap advantage is 1.9 s after warm-up. A loses 0.3 s more in the lane and another 0.6 s in traffic. The net gain is 1.0 s, leaving A 0.4 s behind. Under a clean rejoin the gain becomes 1.6 s, which could put A 0.2 s ahead. Account for the distance at which they actually meet and overtaking difficulty. An overcut benefits from clear air, rapid track improvement, cold new tyres or a rival's traffic.

Compute rejoin rank by advancing all cars through the stop using track position and lap debt. A 21 s gap to a car already a lap down is not ordinary spacing. Model teammate box occupancy as a shared server with release time; a queued arrival incurs max(0, release−arrival). Include traffic, blue flags, pit exit closure and unsafe-release scenarios.

For what-if paths use the same random weather, caution and reliability shocks for both actions. Sample pace residuals in blocks, shared track evolution, service-time tails, opponent response and pass probability. Return median time difference, P(ahead after cycle), expected championship points, probability of a podium and downside tail. Compute Monte Carlo standard error on the **paired differences**. Data from an observed race cannot prove the alternative outcome. The demo's slider holds conditions fixed, compares at most one stop and omits interactions. It illustrates the arithmetic.

### 6. How do I build a driver fingerprint?

1. Select the best eligible lap and several representative clean laps in FP1, FP2, FP3, sprint qualifying, qualifying and race separately. Exclude invalid, deleted, pit, major yellow or traffic laps. For a live screen respect when deletions became known. For long runs compare stints of similar age and ambient conditions.
2. Preserve raw time. Convert km/h to m/s and integrate ds≈½(v_i+v_previous)Δt. Check against known track length and reject discontinuities or missing segments. Align by lap start and stable landmarks. Normalized distance helps compare traces but can warp a different driving line. Do not interpolate across pit lane or spin discontinuities.
3. Interpolate continuous speed and throttle with caution. Use previous-value hold on gear, brake and discrete status. A fine plotting grid cannot recover detail lost at the source. FastF1 and OpenF1 may derive from the same upstream timing, so agreement is not independent validation.
4. For each corner define approach, minimum-speed zone and exit. Identify brake onset with persistence, exit throttle recovery above a threshold, apex speed, speed at fixed exit distance, distance off throttle with no brake, braking duration, shift RPM distribution and normalized speed loss. Use overlapping samples to estimate uncertainty in onset. A 0.25 s sample interval at 300 km/h means approximately 21 m between samples.
5. Compute Δt(s)=t_A(s)−t_B(s), anchored at lap start. Positive means A has used more time. Compare the endpoint with official lap delta to detect interpolation error. Raw longitudinal acceleration estimates are noisy. For analysis only use central differences on smoothed traces. For online forecasting use backward differences and causal filters.
6. Estimate fingerprints from repeated laps after subtracting team, track and tyre effects. Validate with held-out circuits and seasons. Split by entire driver-weekend. Test against driver IDs, team colors, circuit and car clues inadvertently entering features. Standardize within a matched context and present a reliability interval. Avoid claiming intrinsic driver ability from one qualifying lap.

The optional FastF1 script exports speed, throttle, binary brake, gear, distance and relative elapsed time, a comparison plot and simple fingerprints. Additional channels like hydraulic brake pressure, steering angle, tyre carcass temperature, exact ERS deployment and true wing state require trustworthy separate instrumentation. A simulator export from Telemetry Tool should land under a distinct namespace with units, sample rate, game version, car, assists and track layout. Never train the real-world predictor on simulator data without a domain-shift experiment.

### 7. Did an overtake really occur?

Observe order change A>B to B>A over consecutive cuts. Require stable confirmation over a small interval or a subsequent timing sector. Reject laps where either enters the pit lane, retires, loses a lap, receives a timing correction, switches under an instruction or starts from a restart-specific ordering. Cross-check a provider event when available. Keep status as order change, candidate, confirmed or withdrawn. Measure precision and recall on a manually reviewed sample. Compare both cars' probabilities immediately before and after the confirmed change with event timestamps. Attribute model movement only as an association.

### 8. What does practice tell us?

Sprint and conventional weekends have different schedules. Discover the actual session list. One shared best-lap inspector should accept session, driver, lap, comparison driver, validity and weather. Show sector deltas, lap distributions, ideal lap from best sectors with a clear “composite” tag, throttle/gear/brake and projected long-run pace. A composite may be unattainable because sectors were driven on different tyres. Separate low-fuel qualifying simulations from race simulations with uncertain fuel. Use pre-session priors, then update practice pace, qualifying residual, starting grid and known penalties at distinct cutoffs. Test whether FP pace adds value over previous form and grid alone. Retain missing-session indicators.

### 9. Who leads if the race ends now?

Persist a points ledger keyed by season, event, session, entrant, award type and revision. Track official through previous events, provisional if finished now and simulated final season separately. Constructors aggregate the eligible entries that represented that team at each event. Driver transfers follow the driver. Regenerate snapshots after classification revisions. Test short races, abandoned events, sprints, exclusions, replacements, countback by finishing places, appeals and points deductions. The 25–18–15–12–10–8–6–4–2–1 scale alone is insufficient across eras. The fastest-lap bonus used in 2019–2024 should not be carried blindly into later seasons. Verify the current rulebook and specific exceptions.

### 10. Who is likely to win the title?

Begin with the exact ledger and remaining calendar as known at the forecast time. Sample one finishing order for the current race, then race and sprint outcomes for every remaining event. Keep one shared team-strength draw per path, evolve upgrades and reliability over time, sample circuit-specific suitability, driver variation and weather jointly. Independent Bernoulli wins can award a race to two cars. Plackett–Luce samples the winner from weights and successively draws the remaining drivers without replacement. A Gumbel score perturbation followed by sorting is convenient. Model DNFs and eligibility separately.

For path m apply each event's rules and countback. Estimate title probability by fraction of paths won for each driver and each constructor. A worst-case probability near 50% with 1,500 independent paths has Monte Carlo SE ≈ 1.29 percentage points and a rough 95% half-width of 2.53 points. At 40,000 paths it is about 0.49 points half-width. This excludes model uncertainty. Use common random numbers between consecutive live updates to reduce flicker. Validate by replaying each past season at successive rounds. There are very few independent title outcomes. Report calibration limits.

`simulate.championship` is intentionally small. It invents 12 prior races, samples the current winner from the GRU, perturbs running order for other places and simulates four future GPs. It uses fixed future strengths unrelated to the race generator, full points, fixed pairs and random tie-breaking. Provisional table ties remain in roster order. This is a visualization exercise. A real title model must learn strengths on dated data and apply the verified scoring engine.
