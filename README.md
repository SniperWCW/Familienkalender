# Familienplaner für Home Assistant

Familienkalender als **Tages- und Wochenplan pro Person** – als Home-Assistant-Integration mit mitgelieferter Lovelace-Karte.

Ausgangspunkt sind beliebige Kalender (z. B. ein gemeinsamer Google Kalender). Die Termine werden anhand von **Regeln** (Betreff, Ort, Beschreibung, Kalender) einer oder mehreren **Personen** zugeordnet. Personen und Kalender definierst du selbst.

## Funktionen

- Tagesplan: eine Spalte pro Person mit Zeitraster, Jetzt-Linie, ganztägigen Terminen und überlappenden Terminen nebeneinander
- Wochenplan: eine Zeile pro Person, Mo–So als Spalten
- Seitenleiste: „Heute noch“, **Nicht zugeordnet** mit Schnellzuordnung (legt automatisch eine Regel an) und Vorschau auf den Folgetag
- Beliebig viele Personen (Name + Farbe) und Kalender
- Regeln: *Feld* (Betreff, Ort, Beschreibung, Kalender) × *Bedingung* (enthält, ist gleich, beginnt mit, Regex) → eine oder mehrere Personen
- Fallback, wenn keine Regel passt: „Nicht zugeordnet“ oder eine feste Person (z. B. „Familie“)
- Sensoren je Person für Automationen: *Termine heute*, *Nächster Termin* (Zeitstempel) sowie *Nicht zugeordnete Termine*
- Folgt dem Home-Assistant-Theme (hell/dunkel), Deutsch und Englisch

## Installation

### Über HACS (empfohlen)

1. HACS → ⋮ → **Benutzerdefinierte Repositories** → URL dieses Repos, Kategorie **Integration**
2. „Familienplaner“ installieren und Home Assistant neu starten

### Manuell

Ordner `custom_components/familienplaner` in dein `config/custom_components/` kopieren und neu starten.

## Einrichtung

1. **Einstellungen → Geräte & Dienste → Integration hinzufügen → Familienplaner** und die Kalender wählen
2. Beim Eintrag auf **Konfigurieren** klicken:
   - **Personen**: hinzufügen, bearbeiten, löschen (Name + Farbe)
   - **Kalender**: Quellen jederzeit ändern
   - **Zuordnungs-Regeln**: hinzufügen, löschen, nach oben schieben
   - **Verhalten**: Fallback und „Mehrere Personen pro Termin“
3. Karte zum Dashboard hinzufügen (die Karte registriert sich automatisch, kein Ressourcen-Eintrag nötig):

```yaml
type: custom:familienplaner-card
view: day            # day | week
start_hour: 7
end_hour: 21
```

### Kartenoptionen

| Option | Standard | Beschreibung |
| --- | --- | --- |
| `view` | `day` | Startansicht: `day` oder `week` |
| `start_hour` / `end_hour` | `7` / `21` | Sichtbarer Zeitraum der Tagesansicht |
| `hour_height` | `48` | Höhe einer Stunde in Pixel |
| `persons` | alle | Liste von Personen-IDs (Reihenfolge = Spaltenreihenfolge), z. B. `[papa, mama]` |
| `show_sidebar` | `true` | Seitenleiste in der Tagesansicht |
| `week_max_items` | `4` | Max. Einträge pro Zelle in der Wochenansicht |
| `weather_entity` | – | Optional, z. B. `weather.home`, zeigt Wetter neben der Uhr |

Tipp: In einer Dashboard-Ansicht vom Typ **Panel (1 Karte)** wirkt der Planer am besten, z. B. auf einem Wandtablet.

## Regeln im Detail

Regeln werden von oben nach unten geprüft. Beispiele:

| Feld | Bedingung | Muster | Person |
| --- | --- | --- | --- |
| Betreff | enthält | `Kita` | Kind |
| Ort | enthält | `Turnhalle` | Kind |
| Betreff | beginnt mit | `Celonis` | Papa |
| Beschreibung | enthält | `#familie` | Familie |
| Kalender | ist gleich | `calendar.kita` | Kind |

- **Mehrere Personen pro Termin** (Standard an): Alle passenden Regeln zählen, der Termin erscheint in allen betroffenen Spalten. Aus: Die erste passende Regel gewinnt.
- Groß-/Kleinschreibung wird standardmäßig ignoriert.
- Beim Feld *Kalender* gibst du die Entity-ID an.
- Die Schnellzuordnung in der Karte (nur Admins) legt eine Regel „Betreff ist gleich …“ an erster Stelle an.

## Sensoren

| Sensor | Zustand |
| --- | --- |
| `sensor.familienplaner_<person>_termine_heute` | Anzahl Termine heute, Attribut `events` |
| `sensor.familienplaner_<person>_nachster_termin` | Zeitstempel des nächsten Termins, Attribute `summary`, `location`, `end` |
| `sensor.familienplaner_nicht_zugeordnete_termine` | Anzahl kommender Termine ohne Person |

Aktualisierung alle 5 Minuten und nach Konfigurationsänderungen. Die genauen Entity-IDs hängen von Sprache und Personennamen ab.

## Entwicklung

```bash
pip install pytest
pytest -q tests
```

Die Regel-Engine (`matching.py`) ist frei von Home-Assistant-Abhängigkeiten und separat getestet. Die Karte liegt unter `custom_components/familienplaner/frontend/familienplaner-card.js` und wird von der Integration ausgeliefert.

## Lizenz

MIT

## Release

Wird die `version` in `custom_components/familienplaner/manifest.json` angehoben (und gleichzeitig `VERSION` in `const.py` sowie `FP_CARD_VERSION` in der Karte), erstellt der Workflow `Release` nach dem Push auf `main` automatisch das Tag `v<version>` mit GitHub-Release und generierten Release-Notes. Stimmen die drei Versionen nicht überein, bricht er ab.
