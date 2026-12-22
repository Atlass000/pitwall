"""Independent, chronologically held-out FastF1 tests of the two newest seasons."""
import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
import unicodedata
import webbrowser
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from backtest_v4 import backtest
from real_weekends import ROOT, anchors, build, fetch, plan
from season_results import YEARS
from validation import render

BASE = Path(__file__).resolve().parent


def key(name):
    return unicodedata.normalize('NFKD', str(name)).encode('ascii', 'ignore').decode().lower().strip()


def calendar(year, records, today):
    with (BASE/'data/season_distances.csv').open(encoding='utf8') as f:
        distances = {key(r['location']): int(r[str(year)]) for r in csv.DictReader(f) if r[str(year)]}
    seen = set()
    for r in records:
        rd = int(r['RoundNumber'])
        if rd <= 0:
            continue
        if rd in seen or rd > 40:
            raise ValueError('Unexpected or repeated round number')
        seen.add(rd)
        date = str(r['EventDate'])[:10]
        reason = ''
        try:
            day = datetime.fromisoformat(date).date()
            if day.year != year or day >= today:
                reason = 'Outside season or race date has not passed in UTC'
        except ValueError:
            reason = 'Missing date'
        location = str(r['Location'])
        yield dict(year=year, round=rd, event=str(r['EventName']), location=location, date=date,
                   nominal=distances.get(key(location)), status='skipped' if reason else 'pending',
                   reason=reason, laps='', coverage='', winner='', drivers='')


def prepare(event, row):
    y, rd = row['year'], row['round']
    if (event.get('origin'), event['year'], event['round'], key(event['title'])) != (
            'FastF1', y, rd, key(row['event'])):
        raise ValueError('Session identity mismatch. Review calendar and refresh the cache.')
    nominal = row['nominal']
    if not nominal:
        raise ValueError('Verify pre-race distance and enter it in data/season_distances.csv')
    last = max(r['lap'] for r in event['laps'] if r['code'] == event['winner'])
    classified = event.get('classified_laps')
    if last < 5 or last > nominal or (classified is not None and last != classified):
        raise ValueError('Winner distance inconsistent or insufficient')
    if last < nominal and classified is None:
        raise ValueError('Short race requires a classified winner distance')
    # Only the stopping point uses the observed distance. The input uses planned laps.
    event = dict(event, scheduled=last, nominal_laps=nominal)
    d = build(event)
    coverage = float(1 - d['x'][..., 18].mean())
    row.update(laps=last, coverage=round(coverage, 5), winner=event['winner'], drivers=len(d['codes']))
    if coverage < .5:
        raise ValueError('Under 50% usable telemetry')
    return event


def save(path, data):
    raw = json.dumps(data, allow_nan=False).encode()
    temp = path.with_suffix('.tmp')
    temp.write_bytes(raw)
    temp.replace(path)


def collect_event(row, folder, refresh=False):
    year, rd = row['year'], row['round']
    path = folder/f'{year}_{rd:02}.json'
    raw_path = folder/'season_raw'/path.name
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    if refresh or not raw_path.exists():
        event = fetch(year, rd, row['nominal'])
        save(raw_path, event)
    else:
        event = json.loads(raw_path.read_text(encoding='utf8'))
    event = prepare(event, row)
    frames = anchors(event)
    save(path, event)
    versions = folder/'versions'
    versions.mkdir(exist_ok=True)
    raw = path.read_bytes()
    (versions/hashlib.sha256(raw).hexdigest()).write_bytes(raw)
    save(path.with_suffix('.anchors.json'), frames)
    row['status'] = 'eligible'


def write_plan(path, year, rows):
    baseline = [r for r in plan(BASE/'examples/chronological.csv') if r[3] < 2]
    if any(y >= min(YEARS) for y, *_ in baseline):
        raise ValueError('Test season entered model fitting')
    selected = sorted((r['round'],r['laps']) for r in rows
                      if r['year'] == year and r['status'] == 'eligible')
    with path.open('w', newline='', encoding='utf8') as f:
        w = csv.writer(f)
        w.writerow(['year','round','laps','split'])
        for y, rd, n, split in baseline:
            w.writerow([y,rd,n,['train','validation'][split]])
        for rd, laps in selected:
            w.writerow([year,rd,laps,'test'])
    plan(path)
    return len(selected)


def coverage_page(folder, rows, reports, problems):
    parts = ['<!doctype html><meta charset="utf-8"><title>Pitwall | 2025 and 2026</title>',
             '<style>body{font:16px system-ui;background:#101a28;color:#e6efff;max-width:1150px;margin:3% auto;padding:20px}h1,h2,a{color:#bbf584}table{width:100%;border-collapse:collapse}th,td{padding:9px;border-bottom:1px solid #354663;text-align:left}th{color:#89ccff}section{overflow:auto}p{line-height:1.6}</style>',
             '<h1>Pitwall / 2025 and 2026</h1><p>FastF1 historical replay. Updated ',
             datetime.now(timezone.utc).isoformat(timespec='seconds'),
             '. The same 2022 training and 2023 calibration races are used for both seasons. ',
             'Counts cover only events returned by the provider. Inspect omissions before interpreting scores.</p>']
    parts.extend('<p>'+escape(msg)+'</p>' for msg in problems)
    for y in YEARS:
        subset = [r for r in rows if r['year'] == y]
        scored = sum(r['status']=='scored' for r in subset)
        parts.append(f'<h2>{y} / {scored} of {len(subset)} scored</h2>')
        if y in reports:
            report = reports[y]
            m = report['metrics']
            parts.append(f'<a href="../reports/{report["run"]}/RESULTS.html">Open {y} results</a>')
            parts.append(f'<p>Mean log loss for GRU {m["GRU"]["nll"]:.3f} and RankGridGap {m["RankGridGap"]["nll"]:.3f}. Lower is better.</p>')
        if not subset:
            continue
        headings = ['round','event','date','nominal','laps','winner','drivers','coverage','status','reason']
        parts.append('<section><table><tr>'+''.join('<th>'+h.title()+'</th>' for h in headings)+'</tr>')
        for r in subset:
            parts.append('<tr>'+''.join('<td>'+escape(str(r[h] if r[h] is not None else ''))+'</td>' for h in headings)+'</tr>')
        parts.append('</table></section>')
    target = folder/'SEASONS.html'
    target.write_text(''.join(parts), encoding='utf8')
    with (folder/'coverage.csv').open('w', newline='', encoding='utf8') as f:
        if rows:
            writer = csv.DictWriter(f, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    return target


def main(refresh=False):
    import fastf1
    folder = ROOT/'seasons'
    folder.mkdir(parents=True, exist_ok=True)
    cache = ROOT/'fastf1_cache'
    cache.mkdir(exist_ok=True)
    fastf1.Cache.enable_cache(str(cache))
    rows, reports, problems = [], {}, []
    today = datetime.now(timezone.utc).date()
    for year in YEARS:
        try:
            schedule = fastf1.get_event_schedule(year, include_testing=False)
            events = list(calendar(year, schedule.to_dict('records'), today))
            if not events:
                raise ValueError('No calendar returned')
        except Exception as e:
            problems.append(f'{year} calendar unavailable. {e}')
            print(problems[-1])
            continue
        rows.extend(events)
        for row in events:
            if row['status'] != 'pending':
                continue
            print(year, row['round'], row['event'], flush=True)
            try:
                collect_event(row, ROOT, refresh)
            except Exception as e:
                row.update(status='excluded', reason=str(e))
                print('Excluded', e)
            coverage_page(folder, rows, reports, problems)
    study = {}
    for year in YEARS:
        path = folder/f'{year}.csv'
        if write_plan(path, year, rows):
            study[year] = path
        else:
            problems.append(f'{year} has no eligible races.')
    if study:
        baseline = folder/'baseline.csv'
        write_plan(baseline, YEARS[0], [])
        try:
            subprocess.run([sys.executable, '-u', 'real_weekends.py', str(baseline)], check=True)
        except subprocess.CalledProcessError as e:
            problems.append(f'Training or calibration data unavailable. {e}')
            study.clear()
    for year, path in study.items():
        try:
            report = backtest(path, 12)
            out = ROOT/'reports'/report['run']
            render(report, out)
            (out/'packages.json').write_bytes(subprocess.check_output([sys.executable,'-m','pip','list','--format=json']))
            reports[year] = report
            for row in rows:
                if row['year'] == year and row['status'] == 'eligible':
                    row['status'] = 'scored'
        except Exception as e:
            problems.append(f'{year} scoring failed. {e}')
    target = coverage_page(folder, rows, reports, problems)
    print(target.resolve(), flush=True)
    if os.name == 'nt':
        webbrowser.open(target.resolve().as_uri())
    if problems:
        raise SystemExit('\n'.join(problems))
    if any(row['status'] != 'scored' for row in rows):
        print('Partial coverage. Review skipped or excluded rounds in SEASONS.html.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--refresh', action='store_true', help='Re-extract both target seasons from FastF1')
    main(parser.parse_args().refresh)
