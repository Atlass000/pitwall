"""Refresh Jolpica results and both championship tables without ML dependencies."""
import csv
import json
import os
import webbrowser
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from collect import jol, snapshot

YEARS = (2025, 2026)


def unpack(year, endpoint, pages):
    rows = {}
    for page in pages:
        if endpoint == 'results':
            for race in page['RaceTable']['Races']:
                if int(race['season']) != year:
                    raise ValueError('Wrong season')
                for item in race['Results']:
                    if str(item['position']) != '1':
                        continue
                    driver = item['Driver']
                    rd = int(race['round'])
                    row = (rd, race['raceName'], driver.get('code') or driver['driverId'],
                           item['Constructor']['name'], item['laps'])
                    if rows.setdefault(rd, row) != row:
                        raise ValueError('Conflicting winners')
        else:
            drivers = endpoint == 'driverstandings'
            for table in page['StandingsTable']['StandingsLists']:
                if int(table['season']) != year:
                    raise ValueError('Wrong season')
                for item in table['DriverStandings' if drivers else 'ConstructorStandings']:
                    pos = int(item['position'])
                    name = (item['Driver']['givenName'] + ' ' + item['Driver']['familyName']
                            if drivers else item['Constructor']['name'])
                    rows[pos] = (pos, name, item['points'], item['wins'], table['round'])
    if not rows:
        raise ValueError('No published results returned')
    return [rows[key] for key in sorted(rows)]


def main():
    root = Path('local/seasons')
    root.mkdir(parents=True, exist_ok=True)
    parts = ['<!doctype html><meta charset="utf-8"><title>Pitwall | Season results</title>',
             '<style>body{background:#101926;color:#e8f1ff;font:16px system-ui;max-width:1000px;margin:4% auto;padding:1em}h1,h2{color:#bcf982}table{border-collapse:collapse;width:100%}th,td{text-align:left;border-bottom:1px solid #32475d;padding:.55em}th{color:#93cdfc}</style>',
             '<h1>Pitwall / Season results</h1><p>Jolpica archive retrieved ',
             datetime.now(timezone.utc).isoformat(timespec='seconds'),
             '. Only returned classifications are listed. Check the last round for each championship.</p>']
    errors = []
    with open('data/grand_prix_winners.csv', encoding='utf8') as f:
        reference = {int(r['round']): r['winner_code'] for r in csv.DictReader(f) if r['year']=='2025'}
    for year in YEARS:
        parts.append(f'<h2>{year}</h2>')
        for endpoint, label in [('results','Grand Prix winners'),('driverstandings','Drivers'),
                                ('constructorstandings','Constructors')]:
            print(year, label, flush=True)
            parts.append(f'<h3>{label}</h3>')
            try:
                pages = list(jol(f'{year}/{endpoint}/', refresh=True))
                rows = unpack(year, endpoint, pages)
                snapshot(f'jol/{year}/{endpoint}.json', pages)
                columns = (['Round','Grand Prix','Winner','Team','Laps'] if endpoint == 'results'
                           else ['Position','Name','Points','Wins','Through round'])
                if year == 2025 and endpoint == 'results':
                    columns.append('Starter table')
                    rows = [(*r, 'Matched' if reference.get(r[0]) == r[2] else 'Review') for r in rows]
                    missing = sorted(set(reference) - {r[0] for r in rows})
                    if missing:
                        parts.append(f'<p>Missing reference rounds {missing}</p>')
                with (root/f'{year}_{endpoint}.csv').open('w', newline='', encoding='utf-8-sig') as f:
                    csv.writer(f).writerows([columns, *rows])
                parts.append('<table>')
                for i, row in enumerate([columns, *rows]):
                    tag = 'th' if i == 0 else 'td'
                    parts.append('<tr>'+''.join(f'<{tag}>{escape(str(v))}</{tag}>' for v in row)+'</tr>')
                parts.append('</table>')
            except Exception as exc:
                errors.append(f'{year} {label} unavailable. {exc}')
                parts.append('<p>'+escape(errors[-1])+'</p>')
                print(errors[-1])
    target = root/'STANDINGS.html'
    target.write_text(''.join(parts), encoding='utf8')
    print(target.resolve())
    if os.name == 'nt':
        webbrowser.open(target.resolve().as_uri())
    if errors:
        raise SystemExit('Some tables are unavailable. Older cached CSV files may remain.')


if __name__ == '__main__':
    main()
