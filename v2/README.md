# PrintVault 2

Weboberfläche für eine geordnete 3D-Druck-Sammlung, für Browser und Handy. Läuft als ein einzelner Container, ohne KI-Server. Ins Netz geht es nur für Telegram und das Benennen, beides ist freiwillig.

- Ein Set ist eine Kachel. Einzelne Teile lassen sich mit Bild auswählen und zusammen laden.
- Vorschaubilder entstehen selbst: mitgeliefertes Foto, Bild aus der 3MF, zusammengebautes Modell oder die vier größten Teile. STL, OBJ, 3MF, STEP sowie die Bilder in CTB und GOO.
- Teile werden aus den Dateinamen nach Körperteil, Figur und Nummer sortiert. Mit und ohne Stützen gilt als ein Teil.
- Modelle nach Name oder Importdatum sortieren. Bestand aus der Zeit davor bekommt einmalig das Datum, an dem seine Dateien auf der Platte angelegt wurden.
- Eingang (optional): Archive (ZIP, RAR, 7z, mehrteilig) werden entpackt, neue Modelle anhand der vorhandenen Ordnung einsortiert oder vorgeschlagen, Dateien lassen sich im Browser hinzufügen.
- Doppeltes aus dem Eingang wird am Inhalt erkannt, auch wenn Dateien umbenannt wurden (Prüfsumme, über 8 MB mit Stichproben). Es wird nur gemeldet und auf Wunsch nach `_Duplikate` gelegt, nie gelöscht.
- Doppeltes im Bestand steht unter „Einstellungen“: ganze Modelle, die in einem anderen stecken, und Kopien im selben Modell. Teile, die sich mehrere Bausätze teilen, und Fassungen mit und ohne Stützen zählen nicht als doppelt. Große Dateien mit gleicher Stichprobe werden dafür einmal ganz gelesen. Es wird nur angezeigt, „Soll so bleiben“ blendet einen Fund aus.
- Telegram (optional): Beiträge, die man an den eigenen privaten Kanal „PrintVault“ weiterleitet, lädt der Server direkt in den Eingang, mit Bild und Namen. Abgebrochenes geht dort weiter, wo es aufgehört hat, der Stand erscheint als Antwort im Kanal.
- Namen und Stichwörter (optional): Claude schaut Vorschaubilder und Dateinamen an und benennt Modelle, siehe unten. Der Originalname bleibt sichtbar und durchsuchbar.
- Der Dateiordner wird **nur gelesen**, geschrieben wird allein in `00_Eingang`, wenn er unter `/eingang` eingebunden ist. Einordnung, Namen, Merkliste und eigene Fotos stehen in `/data`.

## Start

```
docker run -d --name printvault2 --restart unless-stopped -p 8766:8000 \
  -v /pfad/zur/sammlung:/files:ro -v /pfad/fuer/daten:/data ghcr.io/searcher78/printvault:v2
```

Für den Eingang zusätzlich `-v /pfad/zur/sammlung/00_Eingang:/eingang`. Ein Archiv wird nach dem Entpacken gelöscht, aber erst, wenn 7-Zip fehlerfrei fertig ist und Anzahl und Größe der Dateien stimmen.

Danach `http://<server>:8766` öffnen. Es gibt keine Anmeldung, also nur im eigenen Netz betreiben.

| Variable | Standard | Bedeutung |
|---|---|---|
| `VORSCHAU_KERNE` | 2 | Bilder gleichzeitig zeichnen (bis etwa 1,5 GB RAM je Bild bei sehr großen Dateien) |
| `VORSCHAU_ALLE` | 1 | auch jedes Einzelteil vorab zeichnen, sonst erst beim Ansehen |
| `EINLESEN_STUNDEN` | 24 | Abstand zwischen dem automatischen Einlesen |

## Telegram

Braucht den verbundenen Eingang. Verbunden wird im Browser unter „Einstellungen“, „Telegram“ mit eigener `api_id` und `api_hash` von my.telegram.org, Telefonnummer und Code. Den Kanal legt PrintVault an und liest nur diesen.

Die Sitzung in `/data/telegram` ist ein **voller Zugang zum Telegram-Konto**: nicht weitergeben und nicht mitsichern. „Trennen“ meldet sie ab und löscht sie, das geht auch in Telegram unter Einstellungen, Geräte.

## Namen und Stichwörter

Eingerichtet wird im Browser unter „Einstellungen“, „Namen und Stichwörter“ mit einem eigenen Schlüssel von platform.claude.com (Guthaben wird dort aufgeladen). Danach erst zehn Modelle ausprobieren oder gleich alle benennen, Neues auf Wunsch von selbst.

- Verschickt werden je Modell bis zu vier kleine Vorschaubilder und bis zu 60 Dateinamen, nie 3D-Dateien oder eigene Fotos. Ordner, die mit „Eigene Figuren“ beginnen, werden ausgelassen.
- Ordner und Dateien werden nicht umbenannt. Von Hand eingetragene Namen und Stichwörter gehen vor, außer man lässt ein einzelnes Modell ausdrücklich neu benennen.
- Der Schlüssel liegt in `/data/ki` (nicht mitsichern) und wird nie wieder angezeigt.

## Ordner

`Bereich/Art/Modell/…` oder `Bereich/Modell/…`. Was in `00_Eingang` oder `_Prüfen` liegt, erscheint unter „Zu klären“. Klingt ein Ordner im Eingang nach einem Monatspaket („October 2026“, „Release“, „Bundle“), wird jeder Unterordner ein eigenes Modell, sonst bleibt alles zusammen. `_Duplikate` wird übersprungen. Neues aus dem Eingang wird nur in der Datenbank einsortiert, die Dateien bleiben liegen.

## Entwickeln

```
pip install -r requirements.txt pytest httpx2
python -m pytest
cd app && FILES_DIR=… DATA_DIR=… uvicorn main:app --reload
```
