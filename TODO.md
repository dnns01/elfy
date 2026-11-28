# ToDo

## Texte an die eigene Community anpassen

Die Texte in `config/texts.json` stammen größtenteils aus dem ursprünglichen Wichtelbot und sind auf dessen
Community zugeschnitten. Vor dem ersten Event durchgehen, insbesondere:

- `registration`: „Auf dem Achterdiscord wird es drei verschiedene Kanäle für das Wichteln geben …“
  (Kanäle und Servername), außerdem „… kannst du die Antworten als Ganzes nochmals überarbeiten“ – inzwischen
  lassen sich auch einzelne Angaben ändern.
- `contactingRegistration`: „Achterwichteln“.
- `informationInternationalAllowed`: „Achten“ sowie die Versandkosten (Stand der Preise prüfen).
- `informationGiftTypeAsTaker`: Hinweis zu analogem Bewichteln in anderen EU-Ländern.
- `writeOwnGiftTaker`, `steamFriendshipCodeDistribution`: „Wichtelstream“.
- `becameMember`: „Frohes Hibbeln“, „Registrierungsschluss“ (sonst heißt es überall „Anmeldeschluss“).
- `informationUserExclusion`: „bis zu drei Personen“ ist fest im Text, die Anzahl kommt aber aus
  `maxUserExclusions` in der Config.
- Allgemein: Ton und Anrede, Hinweise auf „das Orgateam“.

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
