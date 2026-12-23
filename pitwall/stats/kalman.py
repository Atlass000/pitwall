"""Kalman filter and Rauch-Tung-Striebel smoother: position, speed and acceleration from GPS and the speed channel.

State per car: [x, vx, ax, y, vy, ay, b] in metres and seconds. White jerk drives the motion. b is the error of the GPS
time stamp, a first-order autoregressive process: a stamp that is late by b puts the car v b further along its path.
GPS measures x + vx b + ax b^2/2 (same for y) and the speed channel measures |v|. Both are linearised at the prediction (extended filter).
"""
import numpy as np
from scipy.integrate import cumulative_trapezoid
from scipy.optimize import minimize
from scipy.signal import savgol_filter
from scipy.stats import chi2

from ..etl import load

SESSION = 9693  # the only race with telemetry in the store: five minutes of the 2025 Australian Grand Prix, on wet-weather tyres
G = 9.81
NAMES = ("jerk_density", "gps_sd_m", "gps_clock_sd_s", "speed_sd_ms", "gps_clock_memory_s", "speed_scale", "speed_delay_s")
START = np.array([np.log(400.), np.log(.3), np.log(.05), np.log(.5), np.log(.2), 1., 0.])
LOGS = 5  # the first five are fitted on a log scale
GATE = {1: chi2.ppf(.999, 1), 2: chi2.ppf(.999, 2)}


def linear_filter(y, F, Q, H, R, m, P):
    """Textbook Kalman filter for a constant linear model. Returns filtered means and covariances and the log likelihood."""
    ms, Ps, ll = [], [], 0.
    for k, z in enumerate(np.atleast_2d(y)):
        if k:
            m, P = F @ m, F @ P @ F.T + Q
        e, S = z - H @ m, H @ P @ H.T + R
        K = np.linalg.solve(S, H @ P).T
        ll -= .5 * (e @ np.linalg.solve(S, e) + np.log(np.linalg.det(2 * np.pi * S)))
        m, P = m + K @ e, P - K @ S @ K.T
        ms.append(m)
        Ps.append(P)
    return np.array(ms), np.array(Ps), float(ll)


def rts(ms, Ps, Fs, Qs):
    """Backward pass. Fs[k], Qs[k] carry step k to k + 1."""
    m, P = ms.copy(), Ps.copy()
    for k in range(len(ms) - 2, -1, -1):
        ahead = Fs[k] @ Ps[k] @ Fs[k].T + Qs[k]
        J = np.linalg.solve(ahead, Fs[k] @ Ps[k]).T
        m[k] = ms[k] + J @ (m[k + 1] - Fs[k] @ ms[k])
        P[k] = Ps[k] + J @ (P[k + 1] - ahead) @ J.T
    return m, P


def transition(dt, q, clock_sd=0., memory=1.):
    """Constant acceleration with white jerk of spectral density q on both axes, and the time-stamp error."""
    f = np.array([[1, dt, dt * dt / 2], [0, 1, dt], [0, 0, 1]])
    w = q * np.array([[dt ** 5 / 20, dt ** 4 / 8, dt ** 3 / 6], [dt ** 4 / 8, dt ** 3 / 3, dt * dt / 2], [dt ** 3 / 6, dt * dt / 2, dt]])
    F, Q = np.zeros((7, 7)), np.zeros((7, 7))
    F[:3, :3] = F[3:6, 3:6] = f
    Q[:3, :3] = Q[3:6, 3:6] = w
    F[6, 6] = np.exp(-dt / memory)
    Q[6, 6] = clock_sd ** 2 * (1 - F[6, 6] ** 2) + 1e-14
    return F, Q


def reported(m):
    """Where the receiver says the car is: the true path evaluated b seconds away from the stamp."""
    m = np.asarray(m).T
    return np.array([m[k] + m[k + 1] * m[6] + m[k + 2] * m[6] ** 2 / 2 for k in (0, 3)]).T


def track(gps_t, xy, speed_t, speed, theta, smooth=True, query=None, passes=4):
    """Filter once, then smooth `passes` times, each time linearising both sensors about the last smoothed path.

    A single pass linearises about predictions that are a little ahead of or behind the truth, which biases the position
    along the track (docs/MATHEMATICS.md shows the size on synthetic data). Innovations and likelihood come from pass one.
    """
    out = sweep(gps_t, xy, speed_t, speed, theta, query=query)
    if smooth:
        out["m"], out["P"] = rts(out["m"], out["P"], out["F"], out["Q"])
        for _ in range(passes - 1):
            again = sweep(gps_t, xy, speed_t, speed, theta, query=query, around=out["m"])
            out["m"], out["P"] = rts(again["m"], again["P"], again["F"], again["Q"])
    return out


def sweep(gps_t, xy, speed_t, speed, theta, query=None, around=None):
    """Fuse both streams. `query` adds times without a measurement. Returns times, states, covariances, innovations, log likelihood."""
    q, sp, sc, sv, memory = np.exp(theta[:LOGS])
    scale, delay = theta[LOGS:]
    speed_t = np.asarray(speed_t, float) - delay
    query = np.zeros(0) if query is None else np.asarray(query, float)
    times = np.concatenate([gps_t, speed_t, query])
    kind = np.r_[np.zeros(len(gps_t), int), np.ones(len(speed_t), int), np.full(len(query), 2)]
    index = np.r_[np.arange(len(gps_t)), np.arange(len(speed_t)), np.arange(len(query))]
    order = np.argsort(times, kind="stable")
    v0 = (xy[4] - xy[0]) / (gps_t[4] - gps_t[0])
    m, P = np.array([xy[0, 0], v0[0], 0, xy[0, 1], v0[1], 0, 0]), np.diag([400., 400, 400, 400, 400, 400, sc * sc])
    ms, Ps, Fs, Qs, innovation, ll, gated = [], [], [], [], [[], []], 0., 0
    run = 0
    now = times[order[0]]
    for n, i in enumerate(order):
        F, Q = transition(times[i] - now, q, sc, memory)
        now = times[i]
        if n:
            Fs.append(F)
            Qs.append(Q)
        m, P = F @ m, F @ P @ F.T + Q
        c = m if around is None else around[n]
        if kind[i] == 0:
            v = c[[1, 4]]
            h = np.zeros((2, 7))
            h[0, 0] = h[1, 3] = 1
            h[0, 1] = h[1, 4] = c[6]
            h[0, 2] = h[1, 5] = c[6] ** 2 / 2
            h[:, 6] = v + c[[2, 5]] * c[6]
            S, e = h @ P @ h.T + sp * sp * np.eye(2), xy[index[i]] - reported(c) - h @ (m - c)
        elif kind[i] == 1:
            size = max(np.hypot(c[1], c[4]), 1.)
            h = np.zeros((1, 7))
            h[0, 1], h[0, 4] = scale * c[1] / size, scale * c[4] / size
            S, e = h @ P @ h.T + sv * sv, speed[index[i]] - scale * size - h @ (m - c)
        if kind[i] < 2:
            inverse = np.linalg.inv(S)
            K = P @ h.T @ inverse
            distance = float(e @ inverse @ e)
            ll -= .5 * (distance + np.log(np.linalg.det(S)) + len(e) * np.log(2 * np.pi))
            wide = max(1., distance / GATE[len(e)])  # an outlier widens its own error, so one bad sample cannot throw the filter off
            gated += wide > 1
            if kind[i] == 0:
                run = run + 1 if wide > 1 else 0
                if run > 3:  # four in a row means the filter is lost, not the receiver
                    wide, run = 1., 0
            K = K / wide
            m, P = m + K @ e, P - wide * K @ S @ K.T
            P = (P + P.T) / 2
            if kind[i] == 0:  # innovation along and across the direction of travel, each in its own standard deviations
                u = v / max(np.hypot(*v), 1.)
                for axis in (u, np.array([-u[1], u[0]])):
                    innovation[0].append(axis @ e / np.sqrt(axis @ S @ axis))
            else:
                innovation[1].append(float(e[0] / np.sqrt(S[0, 0])))
        ms.append(m)
        Ps.append(P)
    back = np.empty(len(order), int)
    back[order] = np.arange(len(order))
    first = len(gps_t) + len(speed_t)
    return dict(t=times[order], m=np.array(ms), P=np.array(Ps), F=Fs, Q=Qs, ll=ll, gps=np.array(innovation[0]).reshape(-1, 2), speed=np.array(innovation[1]), gated=gated / (len(gps_t) + len(speed_t)), at_query=back[first:])


def along(m):
    """Longitudinal and lateral acceleration in the car's direction of travel."""
    v = np.maximum(np.hypot(m[:, 1], m[:, 4]), 1.)
    return (m[:, 1] * m[:, 2] + m[:, 4] * m[:, 5]) / v, (m[:, 1] * m[:, 5] - m[:, 4] * m[:, 2]) / v


def fit(gps_t, xy, speed_t, speed, start=START, fixed=None, maxiter=250):
    """Maximum likelihood by prediction-error decomposition. `fixed` maps an index to a held value."""
    fixed = fixed or {}
    free = [i for i in range(len(START)) if i not in fixed]

    def full(p):
        out = np.array(start, float)
        out[free] = p
        for i, v in fixed.items():
            out[i] = v
        return out

    def loss(p):
        with np.errstate(all="ignore"):
            value = -track(gps_t, xy, speed_t, speed, full(p), smooth=False)["ll"]
        return value if np.isfinite(value) else 1e12
    simplex = np.vstack([np.asarray(start)[free]] + [np.asarray(start)[free] + np.eye(len(free))[j] * (.05 if i >= LOGS else .7) for j, i in enumerate(free)])
    out = minimize(loss, np.asarray(start)[free], method="Nelder-Mead", options=dict(maxiter=maxiter, initial_simplex=simplex, xatol=1e-3, fatol=.05))
    return full(out.x), -float(out.fun)


def ljung_box(e, lags=10):
    """Q statistic and p-value for no autocorrelation in the first `lags` lags."""
    e = np.asarray(e, float) - np.mean(e)
    n = len(e)
    rho = np.array([e[k:] @ e[:n - k] for k in range(1, lags + 1)]) / (e @ e)
    value = n * (n + 2) * np.sum(rho ** 2 / (n - np.arange(1, lags + 1)))
    return float(value), float(chi2.sf(value, lags)), rho


def savgol(t, values, at, window=1.8, order=3, derivative=0, step=.1):
    """Savitzky-Golay needs even spacing, so the stream is interpolated to 10 Hz first."""
    grid = np.arange(t[0], t[-1], step)
    n = int(round(window / step)) // 2 * 2 + 1
    return np.interp(at, grid, savgol_filter(np.interp(grid, t, values), n, order, deriv=derivative, delta=step))


def streams(driver, session=SESSION):
    c, g = load("car_data"), load("location")
    c = c[(c.session_key == session) & (c.driver_number == driver)].sort_values("date").drop_duplicates("date")
    g = g[(g.session_key == session) & (g.driver_number == driver)].sort_values("date").drop_duplicates("date")
    zero = min(c.date.iloc[0], g.date.iloc[0])
    sec = lambda s: (s - zero).dt.total_seconds().to_numpy()
    return sec(g.date), g[["x", "y"]].to_numpy() / 10., sec(c.date), c.speed.to_numpy() / 3.6


def synthetic(gps_t, speed_t, theta, seed=0):
    """SYNTHETIC test track with known truth, sampled at the real time stamps with the fitted noise levels."""
    rng = np.random.default_rng(seed)
    fine = np.arange(-1, max(gps_t[-1], speed_t[-1]) + 2, .005)
    phase = 2 * np.pi * fine / 23
    v = 55 + 21 * np.sin(phase) + 7 * np.sin(2.3 * phase + 1) + 3 * np.sin(5.1 * phase)
    lateral = 14 * np.sin(.83 * phase + .4) + 6 * np.sin(2.9 * phase)
    heading = cumulative_trapezoid(lateral / v, fine, initial=0)
    x, y = cumulative_trapezoid(v * np.cos(heading), fine, initial=0), cumulative_trapezoid(v * np.sin(heading), fine, initial=0)
    a = np.gradient(v, fine)
    look = lambda s, at: np.interp(at, fine, s)
    _, sp, sc, sv, memory = np.exp(theta[:LOGS])
    clock = np.empty(len(gps_t))
    clock[0] = rng.normal(0, sc)
    for k, keep in enumerate(np.exp(-np.diff(gps_t) / memory)):
        clock[k + 1] = keep * clock[k] + sc * np.sqrt(1 - keep ** 2) * rng.normal()
    stamp = gps_t + clock
    xy = np.round(np.column_stack([look(x, stamp), look(y, stamp)]) + rng.normal(0, sp, (len(gps_t), 2)), 1)
    speed = np.round((theta[5] * look(v, speed_t - theta[6]) + rng.normal(0, sv, len(speed_t))) * 3.6) / 3.6
    return xy, speed, lambda at: np.column_stack([look(x, at), look(y, at), look(v, at), look(a, at), look(lateral, at)])


def compare(gps_t, xy, speed_t, speed, theta, gps_only, truth, at):
    """RMSE of each method against a known truth at the times `at`."""
    want = truth(at)
    rows = {}
    for name, th, s_t, s in (("Fused smoother", theta, speed_t, speed), ("GPS-only smoother", gps_only, np.zeros(0), np.zeros(0))):
        r = track(gps_t, xy, s_t, s, th, query=at)
        m, P = r["m"][r["at_query"]], r["P"][r["at_query"]]
        rows[name] = (m[:, [0, 3]], np.hypot(m[:, 1], m[:, 4]), along(m)[0])
        if name == "Fused smoother":
            inside = np.mean(np.abs(m[:, [0, 3]] - want[:, :2]) < 1.96 * np.sqrt(P[:, [0, 3], [0, 3]]))
    shifted = speed_t - theta[6]
    rows["Savitzky-Golay"] = (np.column_stack([savgol(gps_t, xy[:, i], at) for i in (0, 1)]), savgol(shifted, speed / theta[5], at), savgol(shifted, speed / theta[5], at, derivative=1))
    rows["Raw, interpolated"] = (np.column_stack([np.interp(at, gps_t, xy[:, i]) for i in (0, 1)]), np.interp(at, shifted, speed / theta[5]), np.interp(at, shifted, np.gradient(speed / theta[5], shifted)))
    rmse = lambda e: float(np.sqrt(np.mean(np.square(e))))
    return [dict(method=k, position_m=float(np.sqrt(np.mean(np.sum((p - want[:, :2]) ** 2, axis=1)))), speed_ms=rmse(s - want[:, 2]), acceleration_ms2=rmse(a - want[:, 3])) for k, (p, s, a) in rows.items()], float(inside)


def holdout(gps_t, xy, speed_t, speed, theta, gps_only, every=5):
    """Hide every fifth GPS point and predict it. Real data, so this is an error against a noisy measurement, not against the truth."""
    hide = np.arange(len(gps_t)) % every == 2
    a, b = gps_t[~hide], xy[~hide]
    out = {}
    for name, th, s_t, s in (("fused", theta, speed_t, speed), ("gps_only", gps_only, np.zeros(0), np.zeros(0))):
        r = track(a, b, s_t, s, th, query=gps_t[hide])
        out[name] = reported(r["m"][r["at_query"]])
    out["savgol"] = np.column_stack([savgol(a, b[:, i], gps_t[hide]) for i in (0, 1)])
    out["linear"] = np.column_stack([np.interp(gps_t[hide], a, b[:, i]) for i in (0, 1)])
    direction = np.gradient(xy, gps_t, axis=0)[hide]
    direction /= np.linalg.norm(direction, axis=1, keepdims=True)
    row = {}
    for k, v in out.items():
        e = (v - xy[hide])[5:-5]
        u = direction[5:-5]
        row[k] = (float(np.median(np.linalg.norm(e, axis=1))), float(np.median(np.abs(e[:, 0] * u[:, 1] - e[:, 1] * u[:, 0]))))
    return row


def study():
    drivers = sorted(int(v) for v in load("location").query("session_key == @SESSION").driver_number.unique())
    tune = 4
    gt, xy, st, sp = streams(tune)
    theta, ll = fit(gt, xy, st, sp)
    round_noise, ll_round = fit(gt, xy, st, sp, fixed={2: np.log(1e-5), 4: 0.})
    gps_only, _ = fit(gt, xy, np.zeros(0), np.zeros(0), fixed={3: theta[3], 5: 1., 6: 0.}, maxiter=150)
    # Known truth, clearly synthetic.
    sxy, sv, truth = synthetic(gt, st, theta)
    at = np.arange(5, gt[-1] - 5, .25)
    sim, inside = compare(gt, sxy, st, sv, theta, gps_only, truth, at)
    r = track(gt, sxy, st, sv, theta, smooth=False)
    sim_white = dict(along=ljung_box(r["gps"][20:, 0])[1], across=ljung_box(r["gps"][20:, 1])[1], speed=ljung_box(r["speed"][20:])[1])
    cars, held, series = [], [], None
    for d in drivers:
        gt, xy, st, sp = streams(d)
        r = track(gt, xy, st, sp, theta)
        gps, spd = r["gps"][20:], r["speed"][20:]
        lon, lat = along(r["m"])
        boxes = [ljung_box(e) for e in (gps[:, 0], gps[:, 1], spd)]
        cars.append(dict(driver=d, used_for_tuning=d == tune, outlier_share=float(r["gated"]), sd_along=float(gps[:, 0].std()), sd_across=float(gps[:, 1].std()), sd_speed=float(spd.std()), white_p=[b[1] for b in boxes], lag1=[float(b[2][0]) for b in boxes],
                         braking_g=float(-np.percentile(lon, .5) / G), traction_g=float(np.percentile(lon, 99.5) / G), lateral_g=float(np.percentile(np.abs(lat), 99.5) / G)))
        held.append(holdout(gt, xy, st, sp, theta, gps_only))
        if d == tune:
            grid = np.arange(30, 125, .5)
            q = track(gt, xy, st, sp, theta, query=grid)
            m, P = q["m"][q["at_query"]], q["P"][q["at_query"]]
            sg = savgol(st - theta[6], sp / theta[5], grid, derivative=1)
            series = dict(driver=d, seconds=grid, x=m[:, 0], y=m[:, 3], speed_kmh=3.6 * np.hypot(m[:, 1], m[:, 4]), accel_g=along(m)[0] / G, accel_sd_g=np.sqrt((P[:, 2, 2] + P[:, 5, 5]) / 2) / G, savgol_accel_g=sg / G, lateral_g=along(m)[1] / G)
            gap = float(np.sqrt(np.mean((along(m)[0] - sg) ** 2)))
    white = np.array([c["white_p"] for c in cars])
    names = ("fused", "gps_only", "savgol", "linear")
    held_table = {k: dict(median_error_m=float(np.median([h[k][0] for h in held])), median_across_track_m=float(np.median([h[k][1] for h in held]))) for k in names}
    diff = np.array([h["fused"][0] - h["gps_only"][0] for h in held])
    boot = diff[np.random.default_rng(0).integers(0, len(diff), (4000, len(diff)))].mean(1)
    value = [float(v) for v in np.exp(theta[:LOGS])] + [float(v) for v in theta[LOGS:]]
    return dict(parameters=dict(zip(NAMES, value)), log_likelihood_gain_of_clock_error=ll - ll_round, round_gps_sd_m=float(np.exp(round_noise[1])),
                synthetic=dict(label="SYNTHETIC track, known truth, real time stamps", errors=sim, position_95_coverage=inside, whiteness_p=sim_white),
                cars=cars, white_share_at_5pct=dict(zip(("gps_along", "gps_across", "speed"), (white > .05).mean(0))), hidden_gps=held_table,
                hidden_fused_minus_gps_only=dict(value=float(diff.mean()), low=float(np.percentile(boot, 2.5)), high=float(np.percentile(boot, 97.5)), unit="m, median per car"),
                savgol_against_smoother_ms2=gap, series=series)
