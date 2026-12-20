#!/usr/bin/env python3
"""Aktualisiert die Korbball-App aus den Quellen von korbball-bayern.de.

Nur Python-Standardbibliothek. Ablauf:
1. Die 6 Quellseiten abrufen und parsen (Spielplan, Ergebnisse, Tabellen).
2. Alles validieren. Bei einem Fehler wird nichts geschrieben (Exit-Code 1),
   die bisherigen Daten bleiben online.
3. Nur bei echter Änderung data.json und die dynamischen Bereiche der
   index.html (zwischen AUTO-Markern) neu schreiben und den Datenstand setzen.
   Ohne Änderung: Meldung "keine Änderung", Exit-Code 0, kein Diff.
"""
import hashlib
import html as html_mod
import json
import re
import sys
import time
import urllib.request
from datetime import date, datetime
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
DATA_JSON = ROOT / "data.json"

# Mannschaften: (id, Anzeigename, Liga-Anzeige, Quell-ID, Vereinsname in der Quelle)
TEAMS = [
    ("damen", "Damen", "Bezirksklasse A2 · Frauen", "2026060005", "TV Königsberg I"),
    ("j19", "Jugend 19", "Bezirksklasse A2 · Jugend 19", "2026060024", "TV Königsberg I"),
    ("j15-1", "Jugend 15 I", "Bezirksklasse A1 · Jugend 15", "2026050033", "TV Königsberg I"),
    ("j15-2", "Jugend 15 II", "Bezirksklasse B2 · Jugend 15", "2026050036", "TV Königsberg II"),
    ("j12-1", "Jugend 12 I", "Bezirksklasse 12/6 · Jugend 12", "2026050046", "TV Königsberg I"),
    ("j12-2", "Jugend 12 II", "Bezirksklasse 12/6 · Jugend 12", "2026050046", "TV Königsberg II"),
    ("j9", "Jugend 9 I", "Bezirksklasse 9/5 · Jugend 9", "2026050065", "TV Königsberg I"),
]
SOURCE_URL = "https://www.korbball-bayern.de/programm/tabellen/{id}"
MONTHS = {m: i + 1 for i, m in enumerate(
    ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
     "August", "September", "Oktober", "November", "Dezember"])}
WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]


class SourceError(Exception):
    pass


# ------------------------------------------------------------------ Abruf
def fetch(url):
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Korbball-TV-Koenigsberg-Update/1.0"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "windows-1252"
            return raw.decode(charset, errors="replace")
        except Exception as exc:  # Netzfehler: erneut versuchen
            last = exc
            time.sleep(2 * (attempt + 1))
    raise SourceError(f"Quelle nicht erreichbar: {url} ({last})")


# ------------------------------------------------------------------ Parser
class RowParser(HTMLParser):
    """Sammelt alle Tabellenzeilen als Liste von Zelltexten."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.rows, self._row, self._cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None:
            self._row.append(re.sub(r"\s+", " ", "".join(self._cell)).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if any(self._row):
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


DAY_RE = re.compile(
    r"^(\d+)\.\s*Spieltag,\s*\w+,\s*(\d{1,2})\.\s*(\w+)\s+(\d{4}),\s*(.+)$")
TABLE_RE = re.compile(r"^Tabelle\s*-\s*(\d+)\.\s*Spieltag$")
RESULT_RE = re.compile(r"^(\d+)\s*:\s*(\d+)$")


def parse_league(source_id, page):
    title_m = re.search(r"<TITLE>(.*?)</TITLE>", page, re.S | re.I)
    title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else ""
    title = title.replace("Ergebnisse / Tabellen:", "").strip()

    parser = RowParser()
    parser.feed(page)

    days, tables, current_day, current_table = {}, {}, None, None
    for cells in parser.rows:
        first = cells[0] if cells else ""
        day_m = DAY_RE.match(first)
        if day_m:
            nr, d, mon, y, venue = day_m.groups()
            if mon not in MONTHS:
                raise SourceError(f"{source_id}: Monat nicht erkannt: {mon}")
            current_day = int(nr)
            current_table = None
            days[current_day] = {
                "spieltag": current_day,
                "datum": f"{int(y):04d}-{MONTHS[mon]:02d}-{int(d):02d}",
                "halle": venue.strip(),
                "spiele": [],
            }
            continue
        tab_m = TABLE_RE.match(first)
        if tab_m:
            current_table = int(tab_m.group(1))
            current_day = None
            tables[current_table] = []
            continue
        if first in ("Kenn.", "Platz", ""):
            continue
        if current_day is not None and len(cells) >= 6 and cells[0] == source_id:
            result = None
            res_m = RESULT_RE.match(cells[5])
            if res_m:
                result = [int(res_m.group(1)), int(res_m.group(2))]
            days[current_day]["spiele"].append({
                "nr": int(cells[1]) if cells[1].isdigit() else cells[1],
                "zeit": cells[2],
                "heim": cells[3],
                "gast": cells[4],
                "ergebnis": result,
            })
        elif current_table is not None and len(cells) >= 12 and re.match(r"^\d+\.$", first):
            try:
                tables[current_table].append({
                    "platz": int(first.rstrip(".")),
                    "verein": cells[2],
                    "spiele": int(cells[3]), "siege": int(cells[4]),
                    "unentschieden": int(cells[5]), "niederlagen": int(cells[6]),
                    "koerbe_plus": int(cells[7]), "koerbe_minus": int(cells[9]),
                    "differenz": int(cells[10]), "punkte": int(cells[11]),
                })
            except ValueError:
                raise SourceError(f"{source_id}: Tabellenzeile nicht parsebar: {cells}")

    if not days or not tables:
        raise SourceError(f"{source_id}: Keine Spieltage/Tabellen gefunden")
    if any(not d["spiele"] for d in days.values()):
        raise SourceError(f"{source_id}: Spieltag ohne Spiele gefunden")
    latest = max(tables)
    if len(tables[latest]) < 2:
        raise SourceError(f"{source_id}: Aktuelle Tabelle zu klein")
    return {
        "id": source_id, "titel": title, "quelle": SOURCE_URL.format(id=source_id),
        "spieltage": [days[k] for k in sorted(days)],
        "tabellen": {str(k): tables[k] for k in sorted(tables)},
        "tabellen_spieltag": latest,
    }


def collect():
    leagues = {}
    for _, _, _, source_id, _ in TEAMS:
        if source_id not in leagues:
            leagues[source_id] = parse_league(source_id, fetch(SOURCE_URL.format(id=source_id)))
    for team_id, name, _, source_id, verein in TEAMS:
        table = leagues[source_id]["tabellen"][str(leagues[source_id]["tabellen_spieltag"])]
        if verein not in [r["verein"] for r in table]:
            raise SourceError(f"{name}: {verein} nicht in der Tabelle von {source_id}")
    return {"saison": "2026/2027", "ligen": leagues}


# ------------------------------------------------------------------ Helfer
def esc(text):
    return html_mod.escape(str(text), quote=True)


def fmt_date(iso):
    d = date.fromisoformat(iso)
    return f"{WEEKDAYS[d.weekday()]} {d.day:02d}.{d.month:02d}.{d.year}"


def team_row(league, verein):
    table = league["tabellen"][str(league["tabellen_spieltag"])]
    return next(r for r in table if r["verein"] == verein)


def team_matches(league, verein):
    out = []
    for day in league["spieltage"]:
        for m in day["spiele"]:
            if verein in (m["heim"], m["gast"]):
                out.append((day, m))
    return out


def form(league, verein, count=5):
    res = []
    for _, m in team_matches(league, verein):
        if not m["ergebnis"]:
            continue
        own, opp = (m["ergebnis"] if m["heim"] == verein
                    else m["ergebnis"][::-1])
        res.append("S" if own > opp else "U" if own == opp else "N")
    return res[-count:]


def next_day(league, verein, today):
    """Erster Spieltag ab heute, an dem das Team noch offene Spiele hat."""
    for day in sorted(league["spieltage"], key=lambda d: (d["datum"], d["spieltag"])):
        if day["datum"] < today.isoformat():
            continue
        open_games = [m for m in day["spiele"]
                      if verein in (m["heim"], m["gast"]) and not m["ergebnis"]]
        if open_games:
            return day, open_games
    return None, []


def opponent(m, verein):
    return m["gast"] if m["heim"] == verein else m["heim"]


# ------------------------------------------------------------------ Rendering
def render_cards(data, today):
    cards = []
    for team_id, name, liga, source_id, verein in TEAMS:
        league = data["ligen"][source_id]
        row = team_row(league, verein)
        day, games = next_day(league, verein, today)
        if games:
            nxt = (f"{fmt_date(day['datum'])}, {games[0]['zeit']} Uhr gegen "
                   f"{esc(opponent(games[0], verein))} ({esc(day['halle'])})")
        else:
            nxt = "Kein weiteres Spiel geplant"
        cards.append(f"""<a class="card" href="#{team_id}">
      <span class="cardhead"><span class="cardname">{esc(name)}</span><span class="cardplatz">{row['platz']}. Platz</span></span>
      <span class="cardliga">{esc(liga)}</span>
      <span class="cardstats"><span><b>{row['punkte']}</b><small>Punkte</small></span><span><b>{row['spiele']}</b><small>Spiele</small></span><span><b>{row['koerbe_plus']}:{row['koerbe_minus']}</b><small>Körbe</small></span></span>
      <span class="cardnext"><small>Nächstes Spiel</small>{nxt}</span>
      <span class="cardcta">Team-Seite öffnen <span aria-hidden="true">→</span></span>
    </a>""")
    return "\n".join(cards)


def render_nextall(data, today):
    items = []
    for team_id, name, _, source_id, verein in TEAMS:
        league = data["ligen"][source_id]
        day, games = next_day(league, verein, today)
        for m in games:
            items.append((day["datum"], m["zeit"], team_id, name, day, m))
    items.sort(key=lambda x: (x[0], x[1]))
    return "".join(
        f'<li><a href="#{tid}"><span class="nadate">{fmt_date(day["datum"])} · {m["zeit"]}</span>'
        f'<span class="nateam">{esc(name)}</span>'
        f'<span class="namatch">{esc(m["heim"])} – {esc(m["gast"])}</span>'
        f'<span class="navenue">{esc(day["halle"])}</span></a></li>'
        for _, _, tid, name, day, m in items)


def render_form(league, verein):
    return "".join(f'<span class="res r{r}">{r}</span>' for r in form(league, verein))


def render_match(m, day, verein, other_koenigsberg):
    teams = {m["heim"], m["gast"]}
    cls = "match kb" if verein in teams else (
        "match kb-other" if teams & other_koenigsberg else "match")
    search = esc(f"{m['heim']} {m['gast']} {day['halle']}".lower())
    if m["ergebnis"]:
        score = f'<span class="score">{m["ergebnis"][0]}:{m["ergebnis"][1]}</span>'
    else:
        score = '<span class="score open">–:–</span>'
    return (f'<li class="{cls}" data-search="{search}"><span class="mtime">{m["zeit"]}</span>'
            f'<span class="mteams"><b>{esc(m["heim"])}</b><i>–</i><b>{esc(m["gast"])}</b></span>'
            f'<span class="mright">{score}</span></li>')


def render_day(day, verein, other_koenigsberg, open_attr=False):
    kb_games = [m for m in day["spiele"] if verein in (m["heim"], m["gast"])]
    if kb_games:
        tag = f'<span class="daytag">{len(kb_games)}× Königsberg</span>'
    else:
        tag = '<span class="daytag dim">ohne Königsberg</span>'
    matches = "".join(render_match(m, day, verein, other_koenigsberg)
                      for m in day["spiele"])
    return (f'<details class="day"{" open" if open_attr else ""}><summary>'
            f'<span class="daynr">{day["spieltag"]}. Spieltag</span>'
            f'<span class="daydate">{fmt_date(day["datum"])}</span>'
            f'<span class="dayvenue">{esc(day["halle"])}</span>{tag}</summary>'
            f'<ul class="matches">{matches}</ul></details>')


def render_team(data, team, today):
    team_id, name, liga, source_id, verein = team
    league = data["ligen"][source_id]
    row = team_row(league, verein)
    others = {v for _, _, _, sid, v in TEAMS if sid == source_id and v != verein}
    day, games = next_day(league, verein, today)

    badge = (f'<span class="platznum">{row["platz"]}.</span>'
             f'<span>Platz · {row["punkte"]} Pkt · {row["spiele"]} Spiele</span>')
    diff = f'+{row["differenz"]}' if row["differenz"] > 0 else str(row["differenz"])
    stats = f"""<div class="stat stat-main"><b>{row['platz']}.</b><small>Platz</small></div>
      <div class="stat"><b>{row['punkte']}</b><small>Punkte</small></div>
      <div class="stat"><b>{row['spiele']}</b><small>Spiele</small></div>
      <div class="stat"><b>{row['koerbe_plus']}:{row['koerbe_minus']}</b><small>Körbe</small></div>
      <div class="stat"><b>{diff}</b><small>Differenz</small></div>
      <div class="stat stat-form"><span class="formres">{render_form(league, verein)}</span><small>Form · letzte Spiele</small></div>"""

    if games:
        lis = "".join(
            f'<li><span class="mtime">{m["zeit"]}</span><span class="mteams">'
            f'<b>{esc(m["heim"])}</b><i>–</i><b>{esc(m["gast"])}</b></span></li>'
            for m in games)
        nextbox = (f'<h4>Nächste Spiele ({esc(name)}): {fmt_date(day["datum"])} · '
                   f'{esc(day["halle"])}</h4><ul class="matches plain">{lis}</ul>')
    else:
        nextbox = f'<h4>Nächste Spiele ({esc(name)})</h4><p>Kein weiteres Spiel geplant.</p>'

    table_rows = []
    for r in league["tabellen"][str(league["tabellen_spieltag"])]:
        cls = ' class="kbrow"' if r["verein"] == verein else (
            ' class="kbother"' if r["verein"] in others else "")
        d = f'+{r["differenz"]}' if r["differenz"] > 0 else str(r["differenz"])
        if r["differenz"] == 0:
            d = "+0"
        table_rows.append(
            f'<tr{cls} data-search="{esc(r["verein"].lower())}">'
            f'<td class="platz">{r["platz"]}.</td><td class="verein">{esc(r["verein"])}</td>'
            f'<td>{r["spiele"]}</td><td class="hide-s">{r["siege"]}</td>'
            f'<td class="hide-s">{r["unentschieden"]}</td>'
            f'<td class="hide-s">{r["niederlagen"]}</td>'
            f'<td>{r["koerbe_plus"]}:{r["koerbe_minus"]}</td><td>{d}</td>'
            f'<td class="pkt">{r["punkte"]}</td></tr>')
    table = (f'<div class="tablewrap"><table>'
             f'<caption>Tabelle nach dem {league["tabellen_spieltag"]}. Spieltag</caption>'
             f'<thead><tr><th>#</th><th class="l">Verein</th><th>Sp</th>'
             f'<th class="hide-s">S</th><th class="hide-s">U</th><th class="hide-s">N</th>'
             f'<th>Körbe</th><th>Diff</th><th>Pkt</th></tr></thead>'
             f'<tbody>{"".join(table_rows)}</tbody></table></div>')

    upcoming, past = [], []
    for d in league["spieltage"]:
        all_done = all(m["ergebnis"] for m in d["spiele"])
        (past if all_done and d["datum"] < today.isoformat() else upcoming).append(d)
    upcoming.sort(key=lambda d: (d["datum"], d["spieltag"]))
    past.sort(key=lambda d: (d["datum"], d["spieltag"]), reverse=True)
    plan = ['<div class="plan"><h3>Spielplan</h3>',
            '<p class="plannote">Kommende Spieltage zuerst, Königsberg-Spiele hervorgehoben.</p>']
    for d in upcoming:
        plan.append(render_day(d, verein, others,
                               open_attr=bool(day) and d["spieltag"] == day["spieltag"]))
    plan.append('<h3 class="pasthead">Vergangene Spieltage</h3>')
    for d in past:
        plan.append(render_day(d, verein, others))
    plan.append("</div>")

    return {
        f"badge-{team_id}": badge,
        f"form-{team_id}": render_form(league, verein),
        f"stats-{team_id}": stats,
        f"next-{team_id}": nextbox,
        f"cols-{team_id}": f"<div>{table}</div>\n  " + "\n    ".join(plan) + "\n  </div>",
    }


def render_all(data, today, datenstand):
    blocks = {
        "datenstand": datenstand,
        "cards": render_cards(data, today),
        "nextall": render_nextall(data, today),
    }
    for team in TEAMS:
        blocks.update(render_team(data, team, today))
    return blocks


def apply_blocks(page, blocks):
    for key, content in blocks.items():
        pattern = re.compile(
            r"(<!--AUTO:" + re.escape(key) + r"-->).*?(<!--/AUTO:" + re.escape(key) + r"-->)",
            re.S)
        if not pattern.search(page):
            raise SourceError(f"Marker AUTO:{key} fehlt in index.html")
        page = pattern.sub(lambda m: m.group(1) + content + m.group(2), page, count=1)
    return page


# ------------------------------------------------------------------ Hauptlauf
def content_hash(data):
    canonical = json.dumps(data, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def main():
    today = date.today()
    try:
        data = collect()
        page = INDEX.read_text(encoding="utf-8")
        old_hash = None
        if DATA_JSON.exists():
            old = json.loads(DATA_JSON.read_text(encoding="utf-8"))
            old_hash = old.get("hash")
        new_hash = content_hash(data)
        if old_hash == new_hash:
            # Sicherstellen, dass die Seite zum Datenstand passt (z. B. nach
            # manuellem Eingriff), ohne bei Gleichstand etwas zu ändern.
            datenstand = old.get("datenstand", today.strftime("%d.%m.%Y"))
            rendered = apply_blocks(page, render_all(data, today, datenstand))
            if rendered == page:
                print("keine Änderung")
                return 0
            INDEX.write_text(rendered, encoding="utf-8")
            print("index.html an vorhandenen Datenstand angeglichen")
            return 0

        datenstand = today.strftime("%d.%m.%Y")
        rendered = apply_blocks(page, render_all(data, today, datenstand))
        out = dict(data, datenstand=datenstand, hash=new_hash,
                   aktualisiert=datetime.now().isoformat(timespec="seconds"))
        DATA_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n",
                             encoding="utf-8")
        INDEX.write_text(rendered, encoding="utf-8")
        print(f"Daten aktualisiert (Datenstand {datenstand})")
        return 0
    except SourceError as exc:
        print(f"FEHLER: {exc}", file=sys.stderr)
        print("Alte Daten bleiben unverändert online.", file=sys.stderr)
        return 1
    except Exception as exc:  # unerwartet: ebenfalls nichts Kaputtes schreiben
        print(f"FEHLER: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("Alte Daten bleiben unverändert online.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
