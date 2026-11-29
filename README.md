# Elfy

Ein Discord-Bot für die Organisation des Wichtelns an Weihnachten – eine Python-Implementierung
(discord.py) des [Wichtelbots von Benedikt Magnus](https://github.com/BenediktMagnus/Wichtelbot)
auf Basis des `master`-Branches (Stand 29.09.2026, Commit `10ea86f`).

**Der Bot benötigt keine Privileged Intents** (weder Message Content noch Server Members noch Presence).

## Ablauf

1. Die Wichtelorga legt das Event mit **`/orga event-anlegen`** an (Formular mit Name und Zeiten).
2. Teilnehmer melden sich auf dem Server mit **`/wichteln`** an. Der Bot schreibt ihnen eine Direktnachricht.
3. Per Direktnachricht führt der Bot dialogartig durch die Anmeldung. Auswahlfragen (Ja/Nein, analog/digital,
   Land) werden per Button bzw. Auswahlmenü beantwortet, alles andere per Freitext. Bekannte Antworten (z. B. aus
   dem Vorjahr) werden angezeigt und können per **„Beibehalten“** übernommen werden.
4. Nach der Anmeldung gibt es ein Menü: *Angaben anzeigen*, *Angaben ändern* (einzelne Angabe oder alles),
   *Abmelden*, *Wichtelorga rufen*.
5. Vor dem Anmeldeschluss erinnert der Bot die Orga und alle, die ihre Anmeldung noch nicht abgeschlossen haben.
   Zum Anmeldeschluss beendet er die Anmeldung automatisch.
6. Die Wichtelorga lost mit `/orga auslosen` aus und verteilt mit `/orga steckbriefe-verteilen` die Steckbriefe.
7. Danach können Wichtel anonym über den Bot mit ihrem Wichtelpaten bzw. Wichtelkind schreiben.
8. Nach dem gemeinsamen Auspacken schließt die Orga das Event mit `/orga event-abschliessen` ab.

## Befehle

Auf dem Server (Slash-Commands):

| Befehl | Wer | Beschreibung |
|---|---|---|
| `/wichteln` | alle | Anmeldung starten (Antwort nur für den Nutzer sichtbar) |
| `/orga event-anlegen` | Orga | Öffnet ein Formular für ein neues Event (Name, Anmeldestart, Anmeldeschluss). Nur möglich, wenn das bisherige Event abgeschlossen ist oder noch niemand teilnimmt |
| `/orga event-bearbeiten` | Orga | Dasselbe Formular, vorausgefüllt mit dem aktuellen Event, z. B. um den Anmeldeschluss zu verschieben (nur vor dem Ende der Anmeldung) |
| `/orga event-abschliessen` | Orga | Schließt das Event nach einer Rückfrage ab (z. B. nach dem gemeinsamen Auspacken); danach kann ein neues angelegt werden |
| `/orga status` | Orga | Status des Wichtelns (Phase, Teilnehmer, Bewichtelungsarten) |
| `/orga anmeldung-beenden` | Orga | Schließt die Anmeldung sofort (sonst geschieht das automatisch zum Anmeldeschluss); alle vollständig Registrierten kommen in die Auslosung. Die Nutzerausschlüsse werden aus den Angaben übernommen; nicht auflösbare Namen werden gemeldet. Kann erneut ausgeführt werden, z. B. nach korrigierten Ausschlüssen. |
| `/orga auslosung-testen` | Orga | Probelauf mit den aktuellen Anmeldungen, auch schon während der Anmeldung: zeigt, ob eine Auslosung möglich ist, und die Prüfung der Regeln. Speichert nichts und zeigt keine Paare (nur für den Aufrufer sichtbar) |
| `/orga auslosen` | Orga | Führt die Auslosung durch (einmalig pro Event); das Ergebnis wird vor dem Speichern unabhängig geprüft |
| `/orga zuordnungen` | Orga | Zeigt die ausgelosten Paare (nur für den Aufrufer sichtbar) |
| `/orga steckbriefe-verteilen` | Orga | Verteilt die Steckbriefe; nicht erreichbare Wichtel werden gemeldet, erneutes Ausführen schickt nur an diese |
| `/orga steamcodes-verteilen` | Orga | Schickt allen Wichteln die Liste aller Steamfreundschaftscodes |

`/orga …` funktioniert nur für Mitglieder mit der Moderationsrolle **und** nur im Moderationskanal. Wer die
Befehle gar nicht erst sehen soll, kann das zusätzlich unter *Servereinstellungen → Integrationen* einschränken.

In Direktnachrichten gibt es **keine getippten Befehle**: Alles läuft über Buttons, Text ist immer eine Antwort
(auf eine Freitext-Frage oder als stille Post). Schreibt man dem Bot, ohne dass eine Frage offen ist, schickt er
die passenden Buttons erneut. „Wichtelorga rufen“ gibt es bei jeder Frage des Fragebogens und in jedem Menü.
Die Beschriftungen stehen wie alle Texte in `config/texts.json`.

## Einrichtung

### Bot erstellen

1. Unter <https://discord.com/developers/applications> eine Anwendung erstellen, im Tab *Bot* den Token kopieren.
   **Keiner** der „Privileged Gateway Intents“ muss aktiviert werden.
2. Unter *OAuth2 → URL Generator* die Scopes `bot` und `applications.commands` wählen und als Berechtigungen
   *View Channels* und *Send Messages*. Mit der URL den Bot zum Server hinzufügen.
3. Rechte braucht der Bot nur im **Moderationskanal**: Dorthin schickt er von sich aus die Meldung, wenn jemand
   „Wichtelorga rufen“ klickt. Alles andere sind Antworten auf Slash-Commands (dafür braucht ein Bot keine
   Kanalrechte) oder Direktnachrichten. Für `/wichteln` braucht er also keine Rechte im Kanal – wer den Befehl
   nutzen darf, lässt sich über *Servereinstellungen → Integrationen* steuern.
   - Moderationskanal ist ein normaler Textkanal: *View Channel* und *Send Messages*.
   - Moderationskanal ist ein **Thread** (dann dessen ID als `moderationChannelId` eintragen): zusätzlich
     *Send Messages in Threads*; bei einem privaten Thread muss der Bot außerdem Mitglied des Threads sein.
   - Kann der Bot dort nicht schreiben, steht das im Log, und der Teilnehmer bekommt den Hinweis, sich direkt an
     die Orga zu wenden.
4. Damit die Meldung die Moderationsrolle anpingt, muss die Rolle *erwähnbar* sein (oder der Bot die
   Berechtigung *Mention @everyone, @here and All Roles* haben). Der Wichtel selbst wird nur als anklickbarer
   Name erwähnt, nicht angepingt.
5. Teilnehmer müssen Direktnachrichten von Servermitgliedern erlauben (sonst meldet `/wichteln` das).

### Installieren und starten

Benötigt Python ≥ 3.12.

```bash
python -m venv .venv
.venv/bin/pip install -e .          # oder: .venv/bin/pip install -e ".[dev]" für Tests
cp .env.example .env                # DISCORD_TOKEN eintragen
cp config/config.json.default config/config.json   # anpassen, siehe unten
.venv/bin/elfy                      # oder: .venv/bin/python -m elfy
```

Beim Start wird die Datenbank (Standard: `data/elfy.sqlite`) automatisch angelegt bzw. per Alembic auf
den neuesten Stand migriert. Die Slash-Commands werden beim Start für jeden Server registriert, auf dem der Bot
ist (Server-Commands statt globaler Commands, damit sie sofort verfügbar sind).

### Mit Docker

Für den Dauerbetrieb gibt es ein `Dockerfile` und eine `compose.yaml`. Die GitHub Action baut fertige Images
(siehe [CI](#ci)); die `compose.yaml` nutzt derzeit `ghcr.io/dnns01/elfy:main`, den neuesten Stand von `main`.
Sobald es Releases gibt, wird auf `latest` (das neueste Release) umgestellt. Auf dem Server reichen
`compose.yaml`, `.env`, `config/` und `data/`:

```bash
cp .env.example .env                               # DISCORD_TOKEN eintragen
cp config/config.json.default config/config.json   # anpassen, siehe unten
docker compose pull                                # fertiges Image holen
docker compose up -d                               # starten
docker compose logs -f                             # Log ansehen
```

**Update:** `docker compose pull && docker compose up -d`. Statt des fertigen Images kann man auch lokal aus
dem Projektordner bauen: `docker compose up -d --build`.

Ist das Repository bzw. das Paket auf GitHub privat, muss sich der Server einmalig anmelden:
`docker login ghcr.io -u <GitHub-Name>` mit einem Personal Access Token (Berechtigung `read:packages`) als
Passwort. Alternativ das Paket unter *GitHub → Packages → elfy → Package settings* öffentlich machen.

- `config/` (mit `config.json` und `texts.json`) wird schreibgeschützt eingebunden. Nach Änderungen an Config
  oder Texten genügt `docker compose restart`.
- Die Datenbank liegt in `data/` auf dem Host. Für ein Backup diesen Ordner sichern (am besten bei gestopptem
  Container, z. B. `docker compose stop`).
- Der Container läuft als Nutzer mit der UID 1000, `data/` muss für diesen beschreibbar sein
  (`sudo chown 1000:1000 data` falls nötig).
- `restart: unless-stopped` startet den Bot nach Abstürzen und Neustarts des Servers wieder. Bei einem Fehler in
  der Config startet er so lange neu, bis sie korrigiert ist – die Ursache steht im Log.
- Migrationen laufen nach einem Update beim Start automatisch.

### Konfiguration (`config/config.json`)

| Schlüssel | Bedeutung |
|---|---|
| `textsFile` | Optional: Pfad zur Textdatei (Standard `config/texts.json`) |
| `timezone` | Zeitzone für Datumsangaben in Texten und im Event-Formular (Standard `Europe/Berlin`) |
| `maxMessageLength` | Maximale Länge einer Antwort (kurze Antworten wie die Adresse: die Hälfte) |
| `maxUserExclusions` | Wie viele Nutzerausschlüsse pro Teilnehmer berücksichtigt werden (Standard 3) |
| `registrationReminderHours` | Wie viele Stunden vor dem Anmeldeschluss die Erinnerung verschickt wird (Standard 24, `0` schaltet sie ab) |
| `moderationChannelId` / `moderationRoleId` | IDs von Moderationskanal und -rolle (Entwicklermodus → Rechtsklick → ID kopieren) |
| `allowedCountries` | Auswählbare Länder (max. 25, in der Schreibweise, wie sie angezeigt werden sollen) |

Events stehen nicht in der Config, sondern werden per `/orga event-anlegen` angelegt (siehe unten).

Umgebungsvariablen (auch per `.env`): `DISCORD_TOKEN` (Pflicht), `ELFY_CONFIG` (Pfad zur Config),
`ELFY_DATABASE_URL` (SQLAlchemy-URL, Standard `sqlite+aiosqlite:///data/elfy.sqlite`).

Alle Texte und Beschriftungen stehen in `config/texts.json`. Sie sind allgemein gehalten, ohne Bezug auf einen
bestimmten Server, und können nach Belieben angepasst werden; ein Neustart übernimmt die Änderungen. Platzhalter
haben die Form `{contact.nickname}`, `{var.currentEventName}` usw. In den Texten an die Teilnehmer stehen außerdem
`{var.allowedCountries}`, `{var.maxUserExclusions}` und `{var.maxMessageLength}` aus der Config zur Verfügung,
damit Länder und Zahlen nicht fest im Text stehen. Ein Test (`pytest`) prüft, dass keine Texte fehlen oder
überflüssig sind.

## Ein Event durchführen

### Neues Event anlegen (auch im Folgejahr)

Im Moderationskanal **`/orga event-anlegen`** ausführen. Es öffnet sich ein Formular:

| Feld | Bedeutung |
|---|---|
| Name | z. B. „Weihnachten 2027“, erscheint in den Texten. Muss eindeutig sein. |
| Anmeldestart | Ab dann ist `/wichteln` möglich |
| Anmeldeschluss | Der Bot beendet die Anmeldung automatisch (siehe Phasen) |

Zeiten im Format `TT.MM.JJJJ HH:MM` (z. B. `01.12.2027 18:00`) in der Zeitzone aus `timezone`; ohne Uhrzeit
gilt 0:00 Uhr. Der Bot bestätigt im Kanal mit Discord-Zeitstempeln, die jeder in seiner eigenen Zeit sieht –
so fallen Tippfehler sofort auf. Bei ungültigen Eingaben gibt es eine Fehlermeldung mit einem Button, der das
Formular mit den bisherigen Eingaben wieder öffnet. Ein Neustart ist nicht nötig. Beim ersten Event ist der
Anmeldestart mit dem aktuellen Zeitpunkt vorbelegt.

Ein festes Ende gibt es nicht: Wann das Event vorbei ist (z. B. nach dem gemeinsamen Auspacken), entscheidet
die Orga und schließt es mit `/orga event-abschliessen` ab.

**Im Folgejahr** ist das Formular mit den Daten des letzten Events vorausgefüllt, ein Jahr später (aus
„Weihnachten 2026“ wird „Weihnachten 2027“) – meist reicht es, abzuschicken.

- Ein neues Event kann erst angelegt werden, wenn das aktuelle mit `/orga event-abschliessen` **abgeschlossen**
  ist oder noch niemand daran teilnimmt. Bis dahin können sich die Wichtel weiterhin anonym schreiben.
- Das jeweils zuletzt angelegte Event ist das aktuelle. Alte Events bleiben in der Datenbank; ihre Zuordnungen
  werden bei der nächsten Auslosung genutzt, damit sich Paare nicht wiederholen.
- Alle müssen sich neu anmelden (`/wichteln`). Die Antworten aus dem Vorjahr werden dabei angezeigt und können
  per „Beibehalten“ übernommen werden.
- Solange es kein Event gibt, antwortet der Bot auf `/wichteln` mit „Gerade ist kein Wichteln geplant“.

### Phasen

| Zeitraum | Was passiert |
|---|---|
| vor dem Anmeldestart | `/wichteln` antwortet „Die Anmeldephase beginnt erst am …“ (mit einem absichtlich zufälligen Datum – ein Easteregg aus dem Original) |
| ab dem Anmeldestart | Anmeldung per `/wichteln` möglich |
| `registrationReminderHours` vor dem Anmeldeschluss | Erinnerung: Die Orga bekommt im Moderationskanal die Zahl der fertigen und der unfertigen Anmeldungen. Wer angefangen, aber nicht abgeschlossen hat, bekommt eine Direktnachricht mit der aktuellen Frage zum Weitermachen |
| zum Anmeldeschluss | Der Bot beendet die Anmeldung automatisch (wie `/orga anmeldung-beenden`) und postet das Ergebnis in den Moderationskanal. Wer nicht fertig ist, ist nicht dabei und bekommt Bescheid. Niemand kann sich mehr registrieren oder Angaben ändern. Dann `/orga auslosen` → `/orga zuordnungen` prüfen → `/orga steckbriefe-verteilen` → optional `/orga steamcodes-verteilen` |
| nach `/orga event-abschliessen` | Phase „Postwichteln“; ab jetzt kann das nächste Event angelegt werden |

War der Bot zum Zeitpunkt der Erinnerung oder des Anmeldeschlusses offline, holt er das beim nächsten Start
nach (die Erinnerung nur, solange der Anmeldeschluss noch bevorsteht).

**Event bearbeiten:** Wird der Anmeldeschluss nach hinten verschoben, nachdem die Erinnerung schon verschickt
wurde, verschickt der Bot sie zum neuen Termin noch einmal. Ein Anmeldeschluss in der Vergangenheit wird
abgelehnt (zum sofortigen Beenden gibt es `/orga anmeldung-beenden`). Nach dem Ende der Anmeldung lassen sich
die Zeiten nicht mehr ändern, nur noch der Name; eine beendete Anmeldung bleibt beendet.

`/orga status` zeigt jederzeit die aktuelle Phase und wann die nächste beginnt.

### Ausschlüsse („Wen möchtest du nicht bewichteln?“)

1. In der Anmeldung fragt der Bot, wem man nichts schenken möchte. Dort trägt man den **Discord-Nutzernamen**
   (nicht den Anzeigenamen) von bis zu drei Personen ein, z. B. `max123` oder `@max123`; mehrere durch
   Zeilenumbruch, Leerzeichen oder Komma getrennt. `-` heißt: niemand.
2. Die Namen werden erst bei `/orga anmeldung-beenden` aufgelöst, weil die genannten Personen sich bis dahin
   selbst noch anmelden können. Gefunden werden alle, die irgendwann mit dem Bot interagiert haben.
   Groß-/Kleinschreibung und Satzzeichen am Ende („… und otto.“) spielen keine Rolle; Füllwörter wie „bitte
   nicht“ zählen nicht zu den drei Namen.
3. Namen, die nicht zugeordnet werden konnten, meldet der Bot der Orga. Wer sich vertippt hat, kann seine Angabe
   ändern; danach `/orga anmeldung-beenden` einfach erneut ausführen (die Ausschlüsse werden neu berechnet).
4. Bei der Auslosung ist ein Ausschluss eine harte Regel: Wer `max123` ausschließt, bekommt ihn garantiert
   nicht als Wichtelkind. Der Ausschluss gilt **nur in diese Richtung** – `max123` kann trotzdem Wichtelpate
   der ausschließenden Person werden.

Die Teilnehmer sehen ihre eingetragenen Ausschlüsse in „Angaben anzeigen“, nicht im Steckbrief für den
Wichtelpaten.

### Auslosung prüfen

Die Regeln der Auslosung (jeder schenkt und bekommt genau einmal, passende Bewichtelungsart, analog ins Ausland
nur mit Auslandsversand, Ausschlüsse, kein direkter Tausch) sind in `domain/verification.py` ein zweites Mal
unabhängig vom Auslosungsverfahren formuliert. Damit wird geprüft:

- **Bei jeder echten Auslosung:** Erst wenn die Prüfung bestanden ist, wird gespeichert. Die Bestätigung nennt
  außerdem, wie viele Paare die gleiche Bewichtelungsart haben, im selben Land wohnen, analog ins Ausland
  verschicken, nur digital bewichteln können oder schon in einem früheren Event ein Paar waren.
- **Im Probelauf** (`/orga auslosung-testen`): dieselbe Auswertung, ohne etwas zu speichern. Während der
  Anmeldung werden alle bisher vollständig Angemeldeten und die wie beim Anmeldeschluss aufgelösten
  Ausschlüsse verwendet. So sieht die Orga früh, ob Ausschlüsse oder Länder eine Auslosung unmöglich machen.
- **In den Tests** (`tests/test_verification.py`): Für 150 kleine Zufallsgruppen (3–7 Personen, mit
  Ausschlüssen, Vorjahrespaaren und verschiedenen Ländern) werden alle möglichen Zuordnungen durchprobiert.
  Die Auslosung muss genau dann eine finden, wenn es eine gibt, und zwar mit der bestmöglichen Punktzahl.
  Dazu kommen 80 größere Gruppen (15–60 Personen), deren Ergebnis die Prüfung bestehen muss.

## Unterschiede zum Original

**Durch den Verzicht auf Privileged Intents**

- Server-Befehle sind Slash-Commands: `!wichteln` → `/wichteln`, Moderationsbefehle → `/orga …`.
  Der Dialog in Direktnachrichten funktioniert unverändert (Inhalte von DMs bekommt der Bot auch ohne Intent).

**Verbesserungen**

- *Angaben ändern*: Auswahl, welche Angabe geändert werden soll (oder alles), plus „Beibehalten“-Button bei
  jeder Frage (beides stand in `docs/TODO.md`). Fragen, die durch eine Änderung neu nötig werden (z. B. Adresse
  nach Wechsel auf analog), werden automatisch gestellt.
- Menü-Buttons nach Anmeldung und Auslosung; „Abbrechen“ beim Ändern und beim Schreiben an Wichtelpate/-kind.
- Buttons bleiben nach einem Neustart des Bots funktionsfähig; veraltete Buttons werden abgewiesen, und
  Eingaben eines Nutzers werden nacheinander verarbeitet (behebt das FIXME „zwei Buttons gleichzeitig“).
- Das Land wird auch gefragt, wenn jemand nur analog *verschenken* möchte – vorher konnte die Auslosung den
  Ausschluss von internationalem Versand in diesem Fall nicht berücksichtigen (siehe „Algorithmus reparieren“
  im ursprünglichen TODO).
- Neue Auslosung: harte Regeln wie im Original, aber ein randomisiertes Backtracking mit lokaler Optimierung
  statt des deterministischen Greedy-Verfahrens (das zudem aufsteigend nach Score sortierte). Paare aus
  vergangenen Events werden automatisch vermieden, und bei Fehlschlag wird der Grund genannt.
- Events werden per `/orga event-anlegen` / `/orga event-bearbeiten` über ein Formular verwaltet statt über
  Unix-Zeitstempel in der Config; kein Neustart nötig, im Folgejahr mit Vorschlägen vorausgefüllt.
- Die Anmeldung endet automatisch zum Anmeldeschluss, vorher gibt es eine Erinnerung an Orga und
  unfertige Anmeldungen. Statt eines festen Endes schließt die Orga das Event selbst ab.
- Buttons statt Textbefehlen und Smalltalk („Hilfe“, „ändern“, „Danke“ → „Bitte!“ usw. entfallen). Die
  Textbefehle haben Freitext-Antworten und stille Post „verschluckt“, wenn diese zufällig genau so lauteten
  (z. B. ein „Hä?“ an den Wichtelpaten). Jetzt ist Text immer eine Antwort. Weitergeleitete Nachrichten
  enthalten das Menü, sodass man direkt antworten kann.
- Nach dem Ende der Anmeldung kann sich niemand mehr nachträglich fertig registrieren. Teilnehmer, die
  gerade ihre Angaben ändern, werden trotzdem berücksichtigt (im Original fielen sie aus der Auslosung).
- Nutzerausschlüsse erkennen Discord-Nutzernamen mit Punkt, ignorieren Füllwörter und Satzzeichen; nicht
  auflösbare Namen werden der Orga gemeldet.
- Verteilen von Steckbriefen bricht nicht mehr ab, wenn ein Wichtel keine DMs empfängt.

**Nicht übernommen**: die im Original nur angelegten Paket-Zustände (Sendungsnummer etc.) und der alte
JavaScript-Code in `Skripte/`. Die Paket-Statistik ist daher aus `/orga status` entfernt.

## Architektur

```
src/elfy/
├── __main__.py          Start: Config laden, Migrationen, Bot starten
├── config.py            config.json + Umgebungsvariablen
├── texts.py             Texte aus config/texts.json, Platzhalter-Ersetzung
├── domain/
│   ├── enums.py         GiftType, State, ExclusionReason
│   ├── event.py         Event-Zeiten, Phasen, Datumseingabe
│   ├── assignment.py    Auslosung (reine Funktion, ohne Datenbank/Discord)
│   └── verification.py  Unabhängige Prüfung einer Auslosung gegen die Regeln
├── core/                Plattformunabhängige Logik
│   ├── replies.py       Reply/Buttons/Select/Steckbrief-Felder, Custom-IDs
│   ├── questionnaire.py Der Fragebogen als Daten (Reihenfolge, Bedingungen, Validierung)
│   ├── profile.py       Steckbrief
│   ├── context.py       Gateway-Protokoll, Outbox, gemeinsamer Kontext
│   ├── dialog.py        Gesprächsführung in Direktnachrichten (Zustandsautomat)
│   ├── events.py        Events anlegen, bearbeiten und abschließen
│   ├── deadline.py      Erinnerung vor und automatisches Beenden zum Anmeldeschluss
│   └── moderation.py    Orga-Aktionen
├── db/
│   ├── models.py        SQLAlchemy-Modelle
│   ├── repository.py    Alle Abfragen
│   └── database.py      Engine, Transaktionen, Migrationen
├── migrations/          Alembic
└── bot/                 discord.py-Anbindung
    ├── client.py        Client, Events, Gateway-Implementierung
    ├── commands.py      Slash-Commands
    ├── event_form.py    Formular (Modal) für Events
    └── rendering.py     Reply → Nachrichten, Embeds, Komponenten
```

Der Kern erzeugt nur `Reply`-Objekte und spricht über ein `Gateway`-Protokoll mit der Plattform, so lässt er
sich ohne Discord testen. Nachrichten werden erst nach dem Commit der Transaktion verschickt.

**Datenbankschema**: `contact` (Discord-Nutzer), `information` (Fragebogen-Antworten, über Events hinweg;
`NULL` = noch nicht beantwortet), `event` (das zuletzt angelegte ist das aktuelle), `participation` (Teilnahme pro Event inkl. Gesprächszustand – ersetzt
die alte Kombination aus Kontakttyp und Zustand), `relationship` (Zuordnungen pro Event), `exclusion`
(Ausschlüsse pro Event oder dauerhaft; dauerhafte bzw. manuelle Ausschlüsse können direkt in der Datenbank
mit `reason = 'manual'` eingetragen werden) und `message_log`.

**Schemaänderungen** (Migrationen mit [Alembic](https://alembic.sqlalchemy.org/)): Modell in `db/models.py`
anpassen, dann `.venv/bin/alembic revision --autogenerate -m "Beschreibung"` im Projektordner ausführen und die
erzeugte Datei in `migrations/versions/` prüfen. Die Migration läuft beim nächsten Start des Bots automatisch.
Alembic ist in der `pyproject.toml` (`[tool.alembic]`) konfiguriert und nimmt dieselbe Datenbank wie der Bot
(`ELFY_DATABASE_URL` bzw. `data/elfy.sqlite`). `alembic check` zeigt, ob Modelle und Migrationen
zusammenpassen.

## Entwicklung

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest
.venv/bin/ruff check .
.venv/bin/ruff format .
```

Offene Ideen und Aufgaben stehen in [TODO.md](TODO.md).

### CI

`.github/workflows/ci.yml` läuft bei jedem Push und Pull Request:

- **Ruff**: Formatierung und Stilprüfung.
- **Tests** mit Python 3.12, 3.13 und 3.14.
- **Docker-Image**: Nur wenn Ruff und alle Tests grün sind und nicht für Pull Requests. Gebaut und in die
  GitHub Container Registry hochgeladen:
  - Push auf `main`: `main` und `sha-…` (neuester Entwicklungsstand).
  - Release bzw. Tag wie `v1.1.0`: `1.1.0`, `1.1` und `latest`. Vorabversionen wie `v1.1.0-rc1` bekommen kein
    `latest`.

## Lizenz

MIT, siehe [LICENSE](LICENSE). Basierend auf dem Wichtelbot von Benedikt Magnus.
