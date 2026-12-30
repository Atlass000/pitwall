"""What one race does to the title chances. The race comes from full.py, the rest of the season from season.simulate. Simulated."""
import numpy as np

from .. import season as championship
from ..etl import load

DRAWS = 4000


def consequences(year, rd, race, codes, top=5, seed=3):
    """Title chances before the race, and after it for each kind of result of the leading drivers.

    `race` is a finished full.Race of round `rd`, `codes` its cars. Only results before that round are read."""
    calendar = load("races")
    left = int(((calendar.season == year) & (calendar["round"] > rd)).sum())
    points, place = race.points(), race.places()
    rng = np.random.default_rng(seed)

    def chance(rows):
        pick = rng.choice(np.flatnonzero(rows), DRAWS)
        r = championship.simulate(year, rd - 1, draws=DRAWS, seed=seed, remaining=left, gains={c: points[pick, i] for i, c in enumerate(codes)})
        return {d["code"]: d["title"] for d in r["drivers"]}
    everything = chance(np.ones(race.n, bool))
    known = [c for c in codes if c in everything]
    leaders = sorted((c for c in known if everything[c] > 0), key=lambda c: -everything[c])[:top]
    out = []
    for c in leaders:
        i = codes.index(c)
        cases = {"wins": (place[:, i] == 1) & (points[:, i] > 0), "second or third": (place[:, i] > 1) & (place[:, i] <= 3) & (points[:, i] > 0), "fourth to tenth": (place[:, i] > 3) & (points[:, i] > 0), "no points": points[:, i] == 0}
        out.append(dict(code=c, title=everything[c], cases=[dict(result=k, chance=float(v.mean()), title=chance(v)[c] if v.sum() >= 20 else None) for k, v in cases.items()]))
    return dict(kind="simulated", season=year, round=rd, races_left_after=left, drivers=out, note="A result seen in fewer than 20 simulated races has no title chance. Grand Prix points only, without sprints.")
