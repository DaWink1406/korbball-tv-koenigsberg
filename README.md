# Korbball TV Königsberg

Spielpläne & Tabellen der Saison 2026/2027 für alle sieben Mannschaften
(Damen, Jugend 19, Jugend 15 I/II, Jugend 12 I/II, Jugend 9 I) als
HTML-App (`index.html`). Die Daten kommen von
[korbball-bayern.de](https://www.korbball-bayern.de) und werden
automatisch aktualisiert.

## Einrichtung (einmalig)

1. **GitHub:** Neues Repository anlegen (z. B. `korbball-tv-koenigsberg`)
   und alle Dateien aus diesem Paket hochladen – inklusive der Ordner
   `scripts/` und `.github/workflows/`. Wichtig: Die Ordnerstruktur
   muss erhalten bleiben. Am einfachsten geht das mit Git:
   ```bash
   git init
   git add .
   git commit -m "Korbball-App"
   git branch -M main
   git remote add origin https://github.com/DEIN-NAME/korbball-tv-koenigsberg.git
   git push -u origin main
   ```
   Alternativ auf github.com über „uploading an existing file“ hochladen
   (dabei die Ordner mit hineinziehen).
2. **Netlify:** „Add new site → Import an existing project → GitHub“
   und das Repository auswählen. Build command leer lassen,
   Publish directory `.` (steht schon in `netlify.toml`).
   Jeder Push auf den `main`-Branch geht automatisch online.
3. **GitHub Actions erlauben:** Im Repository unter
   „Settings → Actions → General → Workflow permissions“
   „Read and write permissions“ auswählen, damit die Automatik
   Änderungen committen darf.

## So funktioniert die Automatik

- Der Workflow `.github/workflows/update.yml` läuft **täglich um
  06:00 UTC** (07:00 bzw. 08:00 Uhr deutscher Zeit) und kann jederzeit
  manuell gestartet werden (siehe unten).
- Er führt `scripts/update_data.py` aus (nur Python-Standardbibliothek).
  Das Skript ruft die sechs Quellseiten bei korbball-bayern.de ab
  (Damen, Jugend 19, Jugend 15 I, Jugend 15 II, Jugend 12, Jugend 9),
  parst Spielpläne, Ergebnisse und Tabellen und vergleicht sie per
  Hash mit dem bisherigen Stand in `data.json`.
- **Nur bei echter Änderung** werden `data.json` und die dynamischen
  Bereiche der `index.html` (zwischen `<!--AUTO:…-->`-Markern:
  Karten, nächste Spiele, Kennzahlen, Tabellen, Spielpläne,
  Datenstand) neu geschrieben, committet und gepusht.
  Netlify deployt daraufhin automatisch die neue Version.
  Ohne Änderung passiert nichts – kein Commit, kein Deploy.
- Die App selbst bleibt eine einzige HTML-Datei mit fest eingebauten
  Daten und funktioniert auch offline bzw. lokal geöffnet.
  `data.json` enthält zusätzlich alle geparsten Rohdaten.

## Manuell auslösen

Auf GitHub im Repository den Reiter **„Actions“** öffnen,
links **„Korbball-Daten aktualisieren“** wählen und rechts auf
**„Run workflow“** klicken. Nach ein bis zwei Minuten ist die
Änderung – falls es eine gab – auf Netlify online.

Lokal geht es auch:

```bash
python3 scripts/update_data.py
```

## Wenn etwas schiefgeht

- Ist eine Quelle nicht erreichbar oder nicht parsebar, bricht das
  Skript mit einer klaren Fehlermeldung ab (Exit-Code 1) und schreibt
  **nichts**. Die bisherigen Daten bleiben online, es geht nichts kaputt.
  Der fehlgeschlagene Lauf ist im Actions-Reiter rot markiert; am
  nächsten Tag versucht es die Automatik erneut.
- Trainerinnen, Trainingszeiten und Texte stehen fest in der
  `index.html` außerhalb der AUTO-Marker und werden von der Automatik
  nicht angefasst. Änderungen daran einfach in der Datei vornehmen
  und pushen – Netlify deployt automatisch.
- Neue Saison: In `scripts/update_data.py` die Quell-IDs in `TEAMS`
  und die Saison-Angabe anpassen.
