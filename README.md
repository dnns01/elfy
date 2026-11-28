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
   dem Vorjahr) werden angezeigt und können per **„beibehalten“** übernommen werden.
4. Nach der Anmeldung gibt es ein Menü: *Angaben anzeigen*, *Angaben ändern* (einzelne Angabe oder alles),
   *abmelden*, *Wichtelorga rufen*.
5. Die Wichtelorga beendet die Anmeldung mit `/orga anmeldung-beenden`, lost mit `/orga auslosen` aus und
   verteilt mit `/orga steckbriefe-verteilen` die Steckbriefe.
6. Danach können Wichtel anonym über den Bot mit ihrem Wichtelpaten bzw. Wichtelkind schreiben.

## Befehle

Auf dem Server (Slash-Commands):

| Befehl | Wer | Beschreibung |
|---|---|---|
| `/wichteln` | alle | Anmeldung starten (Antwort nur für den Nutzer sichtbar) |
| `/orga event-anlegen` | Orga | Öffnet ein Formular für ein neues Event (Name, Anmeldestart, Anmeldeschluss, Ende). Nur möglich, wenn das bisherige Event vorbei ist oder noch niemand teilnimmt |
| `/orga event-bearbeiten` | Orga | Dasselbe Formular, vorausgefüllt mit dem aktuellen Event, z. B. um Zeiten zu verschieben |
| `/orga status` | Orga | Status des Wichtelns (Phase, Teilnehmer, Bewichtelungsarten) |
| `/orga anmeldung-beenden` | Orga | Schließt die Anmeldung; alle vollständig Registrierten kommen in die Auslosung. Die Nutzerausschlüsse werden aus den Angaben übernommen; nicht auflösbare Namen werden gemeldet. Kann erneut ausgeführt werden. |
| `/orga auslosen` | Orga | Führt die Auslosung durch (einmalig pro Event) |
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

Für den Dauerbetrieb gibt es ein `Dockerfile` und eine `compose.yaml`. Im Projektordner:

```bash
cp .env.example .env                               # DISCORD_TOKEN eintragen
cp config/config.json.default config/config.json   # anpassen, siehe unten
docker compose up -d --build                       # bauen und starten
docker compose logs -f                             # Log ansehen
```

- `config/` (mit `config.json` und `texts.json`) wird schreibgeschützt eingebunden. Nach Änderungen an Config
  oder Texten genügt `docker compose restart`.
- Die Datenbank liegt in `data/` auf dem Host. Für ein Backup diesen Ordner sichern (am besten bei gestopptem
  Container, z. B. `docker compose stop`).
- Der Container läuft als Nutzer mit der UID 1000, `data/` muss für diesen beschreibbar sein
  (`sudo chown 1000:1000 data` falls nötig).
- `restart: unless-stopped` startet den Bot nach Abstürzen und Neustarts des Servers wieder. Bei einem Fehler in
  der Config startet er so lange neu, bis sie korrigiert ist – die Ursache steht im Log.
- Update: `git pull` und erneut `docker compose up -d --build`. Migrationen laufen beim Start automatisch.

### Konfiguration (`config/config.json`)

| Schlüssel | Bedeutung |
|---|---|
| `textsFile` | Optional: Pfad zur Textdatei (Standard `config/texts.json`) |
| `timezone` | Zeitzone für Datumsangaben in Texten und im Event-Formular (Standard `Europe/Berlin`) |
| `maxMessageLength` | Maximale Länge einer Antwort (kurze Antworten wie die Adresse: die Hälfte) |
| `maxUserExclusions` | Wie viele Nutzerausschlüsse pro Teilnehmer berücksichtigt werden (Standard 3) |
| `moderationChannelId` / `moderationRoleId` | IDs von Moderationskanal und -rolle (Entwicklermodus → Rechtsklick → ID kopieren) |
| `allowedCountries` | Auswählbare Länder (max. 25, in der Schreibweise, wie sie angezeigt werden sollen) |

Events stehen nicht in der Config, sondern werden per `/orga event-anlegen` angelegt (siehe unten).

Umgebungsvariablen (auch per `.env`): `DISCORD_TOKEN` (Pflicht), `ELFY_CONFIG` (Pfad zur Config),
`ELFY_DATABASE_URL` (SQLAlchemy-URL, Standard `sqlite+aiosqlite:///data/elfy.sqlite`).

Alle Texte und Beschriftungen stehen in `config/texts.json` und sollten an das eigene Event angepasst
werden; ein Neustart übernimmt die Änderungen. Platzhalter haben die Form `{contact.nickname}`,
`{var.currentEventName}` usw. Ein Test (`pytest`) prüft, dass keine Texte fehlen oder überflüssig sind. Welche Stellen
noch auf die ursprüngliche Community zugeschnitten sind, steht in [TODO.md](TODO.md).

## Ein Event durchführen

### Neues Event anlegen (auch im Folgejahr)

Im Moderationskanal **`/orga event-anlegen`** ausführen. Es öffnet sich ein Formular:

| Feld | Bedeutung |
|---|---|
| Name | z. B. „Weihnachten 2027“, erscheint in den Texten. Muss eindeutig sein. |
| Anmeldestart | Ab dann ist `/wichteln` möglich |
| Anmeldeschluss | Ab dann sind keine neuen Anmeldungen mehr möglich (siehe Phasen) |
| Ende | Ende des Events (nach dem Auspacken) |

Zeiten im Format `TT.MM.JJJJ HH:MM` (z. B. `01.12.2027 18:00`) in der Zeitzone aus `timezone`; ohne Uhrzeit
gilt 0:00 Uhr. Der Bot bestätigt im Kanal mit Discord-Zeitstempeln, die jeder in seiner eigenen Zeit sieht –
so fallen Tippfehler sofort auf. Bei ungültigen Eingaben gibt es eine Fehlermeldung mit einem Button, der das
Formular mit den bisherigen Eingaben wieder öffnet. Ein Neustart ist nicht nötig.

**Im Folgejahr** ist das Formular mit den Daten des letzten Events vorausgefüllt, ein Jahr später (aus
„Weihnachten 2026“ wird „Weihnachten 2027“) – meist reicht es, abzuschicken.

- Ein neues Event kann erst angelegt werden, wenn das aktuelle **vorbei** ist (sein Ende liegt in der
  Vergangenheit) oder noch niemand daran teilnimmt. Soll ein Event früher enden, das Ende per
  `/orga event-bearbeiten` vorverlegen.
- Das jeweils zuletzt angelegte Event ist das aktuelle. Alte Events bleiben in der Datenbank; ihre Zuordnungen
  werden bei der nächsten Auslosung genutzt, damit sich Paare nicht wiederholen.
- Alle müssen sich neu anmelden (`/wichteln`). Die Antworten aus dem Vorjahr werden dabei angezeigt und können
  per „beibehalten“ übernommen werden.
- Texte mit Jahresbezug (z. B. Versandkosten in `informationInternationalAllowed`) in
  `config/texts.json` prüfen.
- Solange es kein Event gibt, antwortet der Bot auf `/wichteln` mit „Derzeit ist kein Wichteln geplant“.

### Phasen

| Zeitraum | Was passiert |
|---|---|
| vor dem Anmeldestart | `/wichteln` antwortet „Die Anmeldephase beginnt erst am …“ (mit einem absichtlich zufälligen Datum – ein Easteregg aus dem Original) |
| ab dem Anmeldestart | Anmeldung per `/wichteln` möglich |
| ab dem Anmeldeschluss | Neue Anmeldungen über `/wichteln` sind nicht mehr möglich. Wer schon angefangen hat, kann aber noch abschließen, **bis die Orga `/orga anmeldung-beenden` ausführt**. Die Anmeldung endet also erst mit diesem Befehl, nicht automatisch. |
| nach `/orga anmeldung-beenden` | Niemand kann sich mehr registrieren oder Angaben ändern. Dann `/orga auslosen` → `/orga zuordnungen` prüfen → `/orga steckbriefe-verteilen` → optional `/orga steamcodes-verteilen` |
| ab dem Ende | Phase „Postwichteln“; ab jetzt kann das nächste Event angelegt werden |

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

## Unterschiede zum Original

**Durch den Verzicht auf Privileged Intents**

- Server-Befehle sind Slash-Commands: `!wichteln` → `/wichteln`, Moderationsbefehle → `/orga …`.
  Der Dialog in Direktnachrichten funktioniert unverändert (Inhalte von DMs bekommt der Bot auch ohne Intent).

**Verbesserungen**

- *Angaben ändern*: Auswahl, welche Angabe geändert werden soll (oder alles), plus „beibehalten“-Button bei
  jeder Frage (beides stand in `docs/TODO.md`). Fragen, die durch eine Änderung neu nötig werden (z. B. Adresse
  nach Wechsel auf analog), werden automatisch gestellt.
- Menü-Buttons nach Anmeldung und Auslosung; „abbrechen“ beim Ändern und beim Schreiben an Wichtelpate/-kind.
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
- Buttons statt Textbefehlen und Smalltalk („Hilfe“, „ändern“, „Danke“ → „Bitte!“ usw. entfallen). Die
  Textbefehle haben Freitext-Antworten und stille Post „verschluckt“, wenn diese zufällig genau so lauteten
  (z. B. ein „Hä?“ an den Wichtelpaten). Jetzt ist Text immer eine Antwort. Weitergeleitete Nachrichten
  enthalten das Menü, sodass man direkt antworten kann.
- Nach `/orga anmeldung-beenden` kann sich niemand mehr nachträglich fertig registrieren. Teilnehmer, die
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
│   └── assignment.py    Auslosung (reine Funktion, ohne Datenbank/Discord)
├── core/                Plattformunabhängige Logik
│   ├── replies.py       Reply/Buttons/Select/Steckbrief-Felder, Custom-IDs
│   ├── questionnaire.py Der Fragebogen als Daten (Reihenfolge, Bedingungen, Validierung)
│   ├── profile.py       Steckbrief
│   ├── context.py       Gateway-Protokoll, Outbox, gemeinsamer Kontext
│   ├── dialog.py        Gesprächsführung in Direktnachrichten (Zustandsautomat)
│   ├── events.py        Events anlegen und bearbeiten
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

## Lizenz

MIT, siehe [LICENSE](LICENSE). Basierend auf dem Wichtelbot von Benedikt Magnus.
