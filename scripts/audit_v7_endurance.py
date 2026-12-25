"""Audit: half an hour of mixed traffic against a running server, with replays that are cut off midway.

    python scripts/audit_v7_endurance.py <base address> <process id> [minutes]
"""
import asyncio
import json
import random
import sys
import time
from collections import Counter, defaultdict

import httpx
import numpy as np
import websockets


def process(pid):
    status = dict(x.split(":", 1) for x in open(f"/proc/{pid}/status").read().splitlines() if ":" in x)
    import os
    return dict(rss=int(status["VmRSS"].split()[0]) / 1024, threads=int(status["Threads"]), handles=len(os.listdir(f"/proc/{pid}/fd")))


async def main(base, pid, minutes=33.):
    end, took, codes, faults, samples = time.time() + 60 * minutes, defaultdict(list), Counter(), [], []
    replays = Counter()
    limits = httpx.Limits(max_connections=8)
    async with httpx.AsyncClient(base_url=base, timeout=120, trust_env=False, limits=limits) as c:
        races = (await c.get("/api/v1/races")).json()
        late = [r for r in races if r["season"] >= 2025]

        async def reader(seed):
            rng = random.Random(seed)
            while time.time() < end:
                r = rng.choice(late if rng.random() < .8 else races)
                s, n = r["season"], r["round"]
                body = (await c.get(f"/api/v1/races/{s}/{n}")).json()
                lap = rng.randint(1, len(body["cuts"]))
                on = [q for q, a in zip(body["codes"], body["alive"][lap - 1]) if a]
                code = rng.choice(on)
                asks = [("race", f"/races/{s}/{n}", {}), ("replay", f"/replay/{s}/{n}", {}), ("explain", f"/races/{s}/{n}/explain", dict(lap=lap, code=code)), ("plan", f"/plan/{s}/{n}", dict(lap=lap, code=code)),
                        ("strategy", "/strategy", dict(season=s, rd=n, lap=lap, code=code)), ("simulator", f"/simulator/{s}/{n}", dict(lap=lap, code=code)), ("result", f"/races/{s}/{n}/result", {}), ("circuit", f"/circuit/cars/{s}/{n}", {}),
                        ("title", f"/history/title/{s}/{max(n - 1, 1)}", {}), ("history", f"/history/races/{rng.randint(1950, 2026)}/{rng.randint(1, 12)}", {}), ("fingerprint", f"/fingerprint/{s}", {}), ("laps", f"/races/{s}/{n}/laps", dict(codes=code)),
                        ("engineering", "/engineering/race", dict(circuit="monaco", era=str(rng.choice((2025, 2026))), laps=rng.randint(20, 78))), ("nonsense", f"/races/{s}/{n}/explain", dict(lap=lap * 1000, code="ZZZ"))]
                for kind, path, q in rng.choices(asks, weights=[4, 4, 5, 3, 3, 2, 3, 3, 1, 3, 1, 4, .3, 2], k=8):
                    t = time.perf_counter()
                    try:
                        a = await c.get("/api/v1" + path, params=q)
                    except httpx.HTTPError as e:
                        faults.append(f"{kind}: {e!r}")
                        continue
                    took[kind].append(time.perf_counter() - t)
                    codes[a.status_code] += 1
                    if a.status_code >= 500 and a.status_code != 503:
                        faults.append(f"{path} {q}: {a.status_code}")
                    await asyncio.sleep(rng.random() * .3)

        async def replayer(seed):
            rng = random.Random(seed)
            while time.time() < end:
                year = rng.choice((2023, 2024, 2025, 2026))
                url = f"{base.replace('http', 'ws')}/api/v1/live/{year}/{ {2023: 6, 2024: 8, 2025: 8, 2026: 6}[year]}?speed={rng.choice((600, 3000))}"
                stop, got = (rng.randint(2, 70) if rng.random() < .5 else None), []
                try:
                    async with websockets.connect(url, max_size=None) as ws:
                        async for m in ws:
                            got.append(json.loads(m)["seq"])
                            if stop and len(got) > stop:
                                ws.transport.abort() if rng.random() < .5 else await ws.close()
                                break
                    if stop:
                        async with websockets.connect(f"{url.split('?')[0]}?speed=10000&after={got[-1]}", max_size=None) as ws:
                            async for m in ws:
                                got.append(json.loads(m)["seq"])
                        replays["cut and resumed"] += 1
                    else:
                        replays["whole"] += 1
                    if got != list(range(79)):
                        faults.append(f"replay {url}: messages {got[:3]}..{got[-3:]} ({len(got)})")
                except Exception as e:  # noqa: BLE001 - every way of failing is a finding here
                    faults.append(f"replay {url}: {e!r}")

        async def watch():
            begin = time.time()
            while time.time() < end:
                samples.append(dict(minute=round((time.time() - begin) / 60, 1), load=float(open("/proc/loadavg").read().split()[0]), **process(pid)))
                await asyncio.sleep(30)
        first = process(pid)
        await asyncio.gather(*(reader(i) for i in range(4)), *(replayer(100 + i) for i in range(4)), watch())
    await asyncio.sleep(10)
    n = len(samples)
    third = [round(float(np.mean([x["rss"] for x in samples[a:b]])), 1) for a, b in ((0, n // 3), (n // 3, 2 * n // 3), (2 * n // 3, n))]
    print(json.dumps(dict(minutes=minutes, requests=sum(codes.values()), codes=dict(codes), replays=dict(replays), first=first, last=process(pid), peak=max(x["rss"] for x in samples), rss_by_third=third,
                          half_hour=[samples[i] for i in range(0, n, max(n // 10, 1))], load=round(float(np.mean([x["load"] for x in samples])), 2),
                          seconds={k: dict(n=len(v), p50=round(float(np.median(v)), 3), p95=round(float(np.quantile(v, .95)), 3)) for k, v in sorted(took.items())}, faults=faults[:20], fault_count=len(faults)), indent=1))


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], int(sys.argv[2]), *map(float, sys.argv[3:])))
