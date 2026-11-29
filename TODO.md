# ToDo

## Erstes Release

- Version in `pyproject.toml` von `1.0.0.dev0` auf `1.0.0` setzen und auf GitHub das Release `v1.0.0` anlegen.
- Danach in `compose.yaml` das Image von `ghcr.io/dnns01/elfy:main` auf `ghcr.io/dnns01/elfy:latest`
  umstellen und den Docker-Abschnitt im README anpassen.

## Ankündigung des Events

Unter der Bestätigung von `/orga event-anlegen` (und `/orga event-bearbeiten`) einen Button „Ankündigung
posten“ anbieten. Ein Klick postet in einen konfigurierbaren Kanal (z. B. `announcementChannelId` in der
Config) eine Ankündigung:

- Name des Events, Anmeldestart, Anmeldeschluss und Ende als Discord-Zeitstempel (jeder sieht sie in seiner
  Zeitzone).
- Erklärung, wie man teilnimmt (`/wichteln`, Direktnachrichten von Servermitgliedern erlauben).
- Optional ein Button „Mitmachen“ direkt unter der Ankündigung, der dasselbe tut wie `/wichteln`.
- Text der Ankündigung in `config/texts.json`, vor dem Posten eine Vorschau für die Orga.
- Benötigt im Ankündigungskanal *View Channel*, *Send Messages* und ggf. *Embed Links*.
- Erinnerung vor dem Anmeldeschluss zusätzlich im Ankündigungskanal posten (die Erinnerung an die Orga und
  an unfertige Anmeldungen gibt es bereits, siehe `core/deadline.py`).

## Termin zum gemeinsamen Auspacken

Das Event hat kein festes Ende mehr, die Orga schließt es mit `/orga event-abschliessen` ab. Der Termin zum
gemeinsamen Auspacken wird erst später festgelegt. Idee:

- Den Termin nachträglich eintragen können (z. B. als optionales Feld in `/orga event-bearbeiten` oder eigener
  Befehl), auch nach dem Ende der Anmeldung änderbar.
- Ankündigung des Termins: an alle Wichtel per Direktnachricht und/oder im Ankündigungskanal, mit
  Discord-Zeitstempel.
- Erinnerung vor dem Termin (z. B. einen Tag vorher, analog zu `registrationReminderHours`), bei einer
  Verschiebung neu (wie beim Anmeldeschluss).
- Ggf. danach eine Nachricht „Das Wichteln ist vorbei, danke fürs Mitmachen“ bzw. eine Erinnerung an die Orga,
  das Event abzuschließen.
