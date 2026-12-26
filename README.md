# AVRADIO151S – Internetradio am Harman Kardon AVR 151S über Linux wieder nutzbar machen

**Praxisbericht und Nachbauanleitung von Andreas · 26. Dezember 2026**

## Ausgangslage

Mein Harman Kardon AVR 151S konnte Musik aus dem Heimnetz abspielen. Beim Internetradio über vTuner erschien dagegen zeitweise „Empty“ oder „Please wait“. Ich wollte den vorhandenen Receiver weiterverwenden, ohne ein neues Gerät zu kaufen.

Die Lösung war, einen bereits vorhandenen Linux-NAS als lokalen Radioserver zu verwenden. Der AVR bekommt die Sender über seine DLNA-/UPnP-Netzwerkfunktion angeboten. Ein kleines Python-Programm vermittelt zwischen einer freigegebenen MP3-Quelle und dem AVR.

Das ist **keine Wiederherstellung des vTuner-Dienstes**, keine neue Firmware und kein Ersatz für die vTuner-Funktion im Menü. Es ist ein unabhängiger Zugriff über „Home Network“/„Network“.

## 1. Aufbau

```text
             Freigegebene Audioquelle
                    HTTP(S)
                       |
                       v
                 Linux-NAS
        +----------------------------+
        | Python HTTP-Relay :52003   |
        | Gerbera UPnP      :52002   |
        | M3U-Listen / SQLite        |
        +----------------------------+
                  | LAN / DLNA
                  v
            Harman Kardon AVR 151S
```

Gerbera übernimmt die Bereitstellung der Liste, der Relay-Dienst die Weiterleitung der MP3-Daten. Beide laufen getrennt. Es wird keine zusätzliche Kopie der Streams dauerhaft gespeichert; das Programm wandelt auch keine Audioformate um.

### Erprobte Umgebung

| Komponente | Praxistest |
|---|---|
| Receiver | Harman Kardon AVR 151S |
| Server | Vorhandener NAS, AMD A6 PRO-7400B, 8 GB RAM |
| Linux | Debian 13 / OpenMediaVault |
| Gerbera | 2.4.0 laut Programm |
| Python | 3.13.5 |
| Geräteverbindung | Heimnetz |
| Relay | HTTP/1.0, MP3, maximal vier gleichzeitige Verbindungen |

Ein vorhandener MiniDLNA-Musikdienst konnte weiterlaufen. Weitere Serverdienste, Jellyfin, Router und DNS wurden für diese Lösung nicht umgebaut.

## 2. Was den Unterschied gemacht hat

Beim ersten Versuch wurden mehrere Radiosender in einer gemeinsamen M3U-Liste angeboten. Der AVR zeigte dabei teilweise nur den ersten Sender an oder blieb beim Laden hängen. Mit **einer einzelnen, nummerierten Playlist pro Radiosender** gelang der Wechsel zwischen den Sendern.

Weitere Beobachtungen:

- Eine HTTP-Weiterleitung über das LAN funktionierte mit dem AVR, nachdem die direkte Einbindung externer Streamadressen nicht zuverlässig war.
- Ein einfacher Python-HTTPServer blockierte während einer laufenden Wiedergabe weitere Anfragen. Der Wechsel auf einen ThreadingHTTPServer mit vier begrenzten Verbindungen beseitigte diese Blockade im Test.
- Der Methodenname `headers()` kollidierte mit dem gleichnamigen Attribut des HTTP-Handlers. Der Name `send_stream_headers()` behob den Fehler.
- Gerbera benötigt auch lokal Zugriff auf seinen eigenen Port. Die Firewall muss Loopback-Verbindungen zulassen.
- Nach einem Neustart des AVR war die Netzwerkfunktion teilweise erst mit Wartezeit wieder erreichbar. Eine vollständige Ursachenanalyse dieser Aussetzer erfolgte nicht.
- Ein einmaliger Playlist-Import und die anschließende Nutzung der gespeicherten SQLite-Datenbank vermeiden unnötige erneute Importe beim Dienststart.

## 3. Nachbauen

Diese Anleitung richtet sich an Linux-Anwender mit Grundkenntnissen in systemd, IP-Netzen und Dateirechten. Die Beispiele verwenden bewusst **fiktive Netzwerkdaten**, eigene Dienstnamen und eigene Verzeichnisse. Auf bestehenden Servern nicht ungeprüft ausführen. Die beigefügten Dateien sind eine aufbereitete Referenz des Praxistests, keine universell getestete Installationsroutine.

### 3.1 Voraussetzungen und Beispielwerte

| Einstellung | Beispiel |
|---|---|
| Feste IPv4-Adresse des NAS | 192.168.1.10 |
| Feste IPv4-Adresse des AVR | 192.168.1.20 |
| LAN-Schnittstelle des NAS | enp3s0 |
| Gerbera TCP-Port | 52002 |
| Relay TCP-Port | 52003 |

Die beiden IP-Adressen und die Schnittstelle in den mitgelieferten Dateien an das eigene Heimnetz anpassen. DHCP-Reservierungen verhindern, dass sich diese Adressen unbemerkt ändern.

Vorab prüfen:

```sh
ip -4 -br addr
ip route
ss -lntp
systemctl status gerbera.service --no-pager
```

Die Ports 52002 und 52003 müssen für diese Instanz frei sein. Verwende keine der unten aufgeführten Dateien, falls gleichnamige Dienste, Tabellen oder Verzeichnisse bereits eingerichtet sind. Vorhandene Installationen nicht überschreiben.

### 3.2 Software bereitstellen

Auf Debian werden Gerbera, Python 3, nftables und curl benötigt; ffprobe aus dem Paket ffmpeg ist optional für technische Audiotests.

```sh
sudo apt-get -s install --no-install-recommends gerbera python3 nftables curl
```

Erst nach Prüfung der Paketänderungen installieren:

```sh
sudo apt-get install --no-install-recommends gerbera python3 nftables curl
gerbera --version
gerbera --help
id gerbera
```

Auf einem frischen System soll die Standard-Gerbera-Instanz nicht zusätzlich veröffentlicht werden. Wenn sie noch nicht genutzt wird, kann sie **vor der Paketinstallation** mit `sudo systemctl mask gerbera.service` am automatischen Start gehindert werden. Eine bereits produktive Gerbera-Instanz nicht maskieren oder stoppen: Die Beispielinstanz verwendet eigene Pfade und Ports. Auf anderen Distributionen können Paket-, Benutzer- und Programmnamen abweichen.

### 3.3 Konfiguration vorbereiten

Im entpackten Projektverzeichnis:

1. `radio.example.json` nach `radio.json` kopieren. Die Platzhalteradressen durch eigene, ausdrücklich zur Wiedergabe zugängliche MP3-Quellen ersetzen. Reihenfolge der JSON-Einträge = Nummerierung der Radiosender.
2. In `firewall.nft` beide IP-Adressen sowie die Schnittstelle ändern.
3. In `avradio151s-example-relay.service` die Werte von `--bind` und `--allow` anpassen.
4. In `avradio151s-example-dlna.service` beide Angaben hinter `-e` anpassen.
5. Die Beispielpfade beibehalten, sofern sie frei sind. Bestehende Dienste und Daten niemals ersetzen.

Nur offizielle beziehungsweise berechtigt nutzbare Quellen eintragen. Das Projekt enthält keine Audiodateien, Zugangsdaten oder Umgehung von Bezahlschranken. Eine Quelle muss tatsächlich MP3 liefern: Eine HTML-Seite, AAC- oder HLS-Quelle wird durch die Endung „.mp3“ nicht in MP3 umgewandelt.

Playlists zunächst in einem **neuen**, noch nicht vorhandenen Ordner erzeugen:

```sh
python3 make-playlists.py --config radio.json \
  --nas 192.168.1.10 --output playlists-neu
```

Beispiel für die entstehende Liste (01-Beispiel Eins.m3u):

```m3u
#EXTM3U
#EXTINF:-1,Beispiel Eins
http://192.168.1.10:52003/beispiel-eins.mp3
```

Für Radio: eine M3U pro Sender. Keine zusätzliche All-in-one-Favoritenliste. Die Nummerierung reicht in diesem Generator von 01 bis 99.

### 3.4 Dateien installieren

Die folgenden Befehle setzen voraus, dass die oben vorbereiteten Dateien vorliegen und die Zielpfade noch nicht existieren. In einer Root-Shell (`sudo -i`) in das zuvor entpackte Projektverzeichnis wechseln. Bei einem Fehler anhalten, statt die folgenden Schritte blind auszuführen.

```sh
install -d -o root -g gerbera -m 0750 /etc/avradio151s-example
install -d -o root -g gerbera -m 0750 /opt/avradio151s-example
install -d -o gerbera -g gerbera -m 0750 /var/lib/avradio151s-example
install -d -o root -g gerbera -m 0750 /var/lib/avradio151s-example/playlists

install -o root -g gerbera -m 0640 radio.json /etc/avradio151s-example/
install -o root -g gerbera -m 0640 radio-relay.py /opt/avradio151s-example/
install -o root -g root -m 0640 firewall.nft /etc/avradio151s-example/
install -o root -g root -m 0644 avradio151s-example-*.service /etc/systemd/system/
for f in playlists-neu/*.m3u; do
    install -o root -g gerbera -m 0640 "$f" /var/lib/avradio151s-example/playlists/
done
```

Gerbera-Konfiguration auf Basis der **installierten Version** erstellen:

```sh
gerbera --create-config > /etc/avradio151s-example/config.xml
chown root:gerbera /etc/avradio151s-example/config.xml
chmod 0640 /etc/avradio151s-example/config.xml
cat /proc/sys/kernel/random/uuid
```

Die XML-Datei mit einem Editor anpassen. In der vorhandenen XML-Struktur (keine doppelten Elemente erzeugen):

- Servername: `AVRADIO151S`
- UDN: `uuid:` gefolgt von einer neu erzeugten UUID
- Home-Verzeichnis: `/var/lib/avradio151s-example`
- Weboberfläche deaktivieren (bei Gerbera 2.4: `<ui enabled="no">`)
- SQLite aktivieren und Datenbankdatei `gerbera.db` im eigenen Home-Verzeichnis verwenden.
- Keine automatische Überwachung des gesamten NAS-Dateisystems; keine vorhandenen Medienbibliotheken einbinden.

Beispiel für einzelne XML-Werte, **nicht** für eine vollständige XML-Datei:

```xml
<name>AVRADIO151S</name>
<home>/var/lib/avradio151s-example</home>
<udn>uuid:NEU-ERZEUGTE-UUID</udn>
```

Die Struktur des installierten Gerbera-Programms ist maßgeblich. Anschließend validieren (Schnittstelle ersetzen):

```sh
runuser -u gerbera -- gerbera \
  -c /etc/avradio151s-example/config.xml \
  -e enp3s0 -p 52002 --check-config
nft -c -f /etc/avradio151s-example/firewall.nft
systemctl daemon-reload
systemd-analyze verify avradio151s-example-{firewall,relay,dlna}.service
```

### 3.5 Firewall und Relay starten

```sh
systemctl start avradio151s-example-firewall.service
systemctl start avradio151s-example-relay.service
nft list table inet avradio151s_example
ss -lntp | grep ':52003'
```

Das Firewall-Beispiel beschränkt nur die zwei neuen TCP-Ports. Es lässt lokale Loopback-Verbindungen und Verbindungen des konfigurierten AVR im LAN zu. Es löscht bei erneutem Laden nur seine **eigene** Tabelle, nicht die gesamte Firewall. Ein anderer vorhandener Filter kann den Zugriff weiterhin verhindern.

**Sicherheit:** Kein Portforwarding im Router, kein offener Internetzugriff, kein allgemeiner Proxy. SSDP/UPnP im lokalen Netz muss für die Geräteerkennung funktionieren. Die IP-Freigabe ersetzt keine Benutzerauthentifizierung; die Lösung ist für ein vertrauenswürdiges Heimnetz vorgesehen. Die JSON-Datei muss ausschließlich durch berechtigte Administratoren veränderbar sein. Das Relay bindet sich an eine bestimmte IPv4-Adresse und akzeptiert keine beliebigen URLs aus Client-Anfragen. Upstream-HTTP-Weiterleitungen werden von Python verfolgt. Die Beispiel-Firewall ist nicht als alleiniger Schutz eines öffentlich erreichbaren Servers gedacht. Nach Änderungen des übergeordneten Firewallsystems die Regeln erneut kontrollieren.

Auf erfolgreiche Listener-Bereitschaft warten, dann prüfen (eigene Werte einsetzen):

```sh
curl -I --max-time 5 http://192.168.1.10:52003/beispiel-eins.mp3
```

HTTP 200 bedeutet bei HEAD nur, dass der Eintrag existiert. Für berechtigt abspielbare Quellen kann ein kurzer GET-/Audiotest mit einem lokalen Player bestätigen, dass tatsächlich MP3 ankommt. An dieser Stelle am besten zunächst einen einzigen Sender testen.

### 3.6 Einmalig Playlists importieren

Die Beispiel-DLNA-Unit startet Gerbera absichtlich ohne automatischen Reimport. Für den ersten Start einen temporären Override erstellen. Die dort angegebene Schnittstelle wie zuvor ändern.

```sh
install -d -m 0755 /etc/systemd/system/avradio151s-example-dlna.service.d
cat > /etc/systemd/system/avradio151s-example-dlna.service.d/first-import.conf <<'UNIT'
[Service]
ExecStart=
ExecStart=/usr/bin/gerbera -c /etc/avradio151s-example/config.xml -e enp3s0 -p 52002 --add-file /var/lib/avradio151s-example/playlists
UNIT
systemctl daemon-reload
systemctl start avradio151s-example-dlna.service
journalctl -u avradio151s-example-dlna.service -n 40 --no-pager
```

Prüfen, dass jede Playlist verarbeitet wurde und dass der Dienst aktiv ist. Nach erfolgreichem vollständigem Import:

```sh
mv /etc/systemd/system/avradio151s-example-dlna.service.d/first-import.conf \
   /etc/avradio151s-example/first-import.conf.saved
systemctl daemon-reload
```

Damit wird bei einem späteren Neustart die bestehende Datenbank verwendet. Die Datei ist gesichert, nicht gelöscht. Beim Ändern der Senderlisten müssen auch die importierten Gerbera-Daten angepasst werden; allein das Kopieren einer neuen Playlist reicht bei abgeschaltetem Autoimport nicht. Für einen Neuimport zuerst den Dienst stoppen, die eigene SQLite-Datenbank einschließlich etwaiger WAL/SHM-Dateien und seine Playlists vollständig sichern. Eine neue Datenbank nur für diese separate Radioinstanz erzeugen und nach obigem Verfahren importieren. Keine bestehende Musikdatenbank zurücksetzen.

## 4. Test am AVR

1. Am AVR die Netzwerkquelle beziehungsweise Home Network wählen.
2. Den Server **AVRADIO151S** öffnen.
3. Zum Playlist-Bereich navigieren (Bezeichnung je nach Firmware).
4. Eine nummerierte Senderliste öffnen und den zugehörigen Sender starten.
5. Den Wechsel zu einem zweiten Sender testen.

Parallel auf dem NAS prüfen:

```sh
systemctl is-active avradio151s-example-firewall.service \
    avradio151s-example-relay.service avradio151s-example-dlna.service
ss -tnp | grep -E ':52002|:52003'
journalctl -u avradio151s-example-relay.service -n 20 --no-pager
```

Vom AVR sollten Anfragen (HEAD, GET) mit HTTP 200 auftauchen. Das allein ersetzt nicht den Hörtest. Falls der AVR in „Please wait“ hängen bleibt, Netzwerkverbindung und Erreichbarkeit prüfen, auf die Rückkehr der Netzwerkfunktion warten und gegebenenfalls den Receiver neu starten. Ein Werksreset ist nicht Teil dieser Anleitung.

Wenn alles funktioniert, Autostart aktivieren:

```sh
systemctl enable avradio151s-example-firewall.service \
    avradio151s-example-relay.service avradio151s-example-dlna.service
```

Die dauerhafte Funktion nach einem NAS-Neustart sollte der Nachbauer einmal selbst bestätigen.

## 5. Ergebnis aus dem Heimnetz

16 Radiosender wurden eingerichtet; die Quellen waren in den technischen MP3-Tests erreichbar. Die getrennten Playlists und der Senderwechsel funktionierten am AVR in den praktischen Tests.

| Nummern | Sender |
|---|---|
| 01–06 | Absolut Relax, Bella, Hot, Top, Germany, Oldie Classics |
| 07–08 | Radio Paloma Live, Partyschlager |
| 09–16 | sunshine live Live, Afro House, Classics, Festival, Hardcore, Hardtechno, House, Lounge |

Im weiteren Versuch wurden zusätzlich Hörbücher, Linux-Podcasts und Comedy aus frei zugänglichen Angeboten vorbereitet. Insgesamt umfasste der erweiterte Aufbau 28 Playlists mit 160 Audioeinträgen.

Bei Hörbüchern und Podcasts wurden mehrere Kapitel bzw. Episoden pro Liste angeboten. Das ist eine **experimentelle Erweiterung**: Nicht jede einzelne Episode wurde vollständig am AVR geprüft, ein Linux-Podcast zeigte zeitweise möglicherweise „Empty“. Die Listen waren statische Momentaufnahmen und wurden nicht automatisch aktualisiert. Funktionen wie Springen, Fortsetzen und HTTP-Range sind in diesem Relay nicht implementiert. Auch die Langzeitstabilität sowie ein kompletter NAS-Neustart wurden nicht abschließend verifiziert. Der Radiobetrieb ist der Schwerpunkt dieses Beitrags.

Der veröffentlichungsfertige Beispielcode nutzt konfigurierbare Beispielwerte und eine gemeinsame eigene nftables-Tabelle statt der zwei ursprünglich verwendeten Tabellen. Diese aufbereitete Variante wurde separat mit einem rein lokalen HTTP-Test geprüft, aber noch nicht auf einem zweiten AVR oder auf der echten NAS-Installation eingesetzt.

## 6. Fehlerhilfe

| Symptom | Erster sinnvoller Test |
|---|---|
| vTuner weiterhin „Empty“ | Über Home Network/AVRADIO151S statt vTuner öffnen. |
| Server erscheint nicht | LAN-Schnittstelle, Gerbera-Dienst, SSDP und Firewall prüfen. |
| Gerbera kann sich nicht registrieren | Loopback-Regel und Gerbera-Konfiguration prüfen. |
| HEAD 200, aber kein Ton | Quellformat, Quellzugang und tatsächlichen GET prüfen. |
| Nur der erste Sender erscheint | Eine nummerierte Datei pro Radiosender verwenden, Import kontrollieren. |
| Weitere Anfragen blockieren | Mehrthread-Relay verwenden, alte AVR-Verbindung prüfen. |
| Unmittelbar nach Start Verbindung abgelehnt | Auf den Listener warten; Dienstjournal prüfen. |
| Sender fehlt nach Listenkopie | Einmaligen Datenbankimport kontrollieren. |
| Radio bricht ab | AVR-Erreichbarkeit, Upstream und Relay-Journal prüfen. Kein pauschaler Router- oder Firmwarefehler ableitbar. |

Ressourcenverbrauch im ursprünglichen Praxistest: ungefähr 10–12 MB RAM für den Relay-Dienst, abhängig von den Verbindungen. Keine allgemeine Verbrauchsgarantie.

## 7. Rückbau

Nur die separate Beispielinstanz deaktivieren; vorhandene DLNA-, Musik- und NAS-Dienste bleiben unberührt.

```sh
systemctl disable --now avradio151s-example-dlna.service
systemctl disable --now avradio151s-example-relay.service
systemctl disable --now avradio151s-example-firewall.service
nft delete table inet avradio151s_example
```

Konfiguration, Playlists und SQLite-Datenbank zunächst behalten. Bei einer manuellen Bereinigung nur die eigens dafür angelegten Example-Verzeichnisse und Units entfernen; danach `systemctl daemon-reload`. Falls die Standard-Gerbera-Instanz eigens für diesen Versuch maskiert wurde, ursprünglichen Zustand gezielt wiederherstellen. Keine anderen Serverdienste stoppen.

## 8. Dateien im Beispielprojekt

- `radio-relay.py` – Weiterleitung für fest konfigurierte Audioquellen.
- `radio.example.json` – Platzhalter für berechtigte Quellen.
- `make-playlists.py` – Nummerierte Einzel-Playlists.
- `firewall.nft` – Separate, wiederholt ladbare Firewall-Regeln.
- Drei `avradio151s-example-*.service`-Dateien – systemd-Start und Autostart.
- `test-relay.py` – Lokaler Funktionstest mit künstlichen Testbytes, ohne externen Stream.

Offline-Test des Beispielprogramms:

```sh
python3 test-relay.py
```

Der Test prüft HEAD/GET, unveränderte Datenweiterleitung, gleichzeitige Anfragen sowie Ablehnung einer unbekannten Quelle und eines nicht erlaubten Clients. Er prüft keine Codec-Decodierung, Gerbera-Installation oder physische AVR-Hardware.

## 9. Weiterführende Dokumentation

- Gerbera – [Konfiguration erzeugen und prüfen](https://docs.gerbera.io/en/stable/config-generate.html)
- Gerbera – [Startparameter und Dateiimport](https://docs.gerbera.io/en/latest/run.html)
- nftables – [Atomare Regelersetzung](https://wiki.nftables.org/wiki-nftables/index.php/Atomic_rule_replacement)

Die Links können neuere Softwareversionen beschreiben; maßgeblich sind die tatsächlich installierte Version, deren Hilfe und die lokale Konfigurationsprüfung.

## Fazit

Ältere, funktionierende Hi-Fi-Geräte müssen nicht zwangsläufig ersetzt werden, nur weil der bisherige Internetdienst Schwierigkeiten bereitet. Mit einem vorhandenen Linux-Server, Gerbera und einer kleinen HTTP-Weiterleitung ließ sich der AVR 151S praktisch weiter als Internetradio nutzen – ohne Änderung an der Receiver-Firmware und ohne Umbau der übrigen NAS-Dienste.

Wer die Anleitung mit einer anderen Firmware oder einem anderen AVR ausprobiert, kann gern seine Beobachtungen und Verbesserungen beitragen.

*Status: unabhängiger Praxisbericht, kein offizielles Harman-Kardon-, Gerbera- oder vTuner-Projekt. Die Lizenz für den eigenen Beispielcode ist noch nicht festgelegt. Die Rechte der jeweiligen Audioanbieter bleiben unberührt.*
