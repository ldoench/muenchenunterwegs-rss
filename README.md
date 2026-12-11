# München unterwegs – News als RSS (inoffiziell)

Baut alle 30 Minuten aus <https://muenchenunterwegs.de/news/> einen RSS-Feed und
veröffentlicht ihn über GitHub Pages. Nicht von der Landeshauptstadt München betrieben.

## Einrichtung (ca. 5 Minuten)

1. Neues **öffentliches** GitHub-Repo anlegen, z. B. `muenchenunterwegs-rss`, und alle Dateien hochladen
   (`build_feed.py`, `requirements.txt`, `.github/workflows/update-feed.yml`).
2. Repo → **Settings → Actions → General → Workflow permissions**: „Read and write permissions“ aktivieren.
3. Repo → **Actions** → „Update RSS feed“ → **Run workflow**. Danach liegt ein Ordner `docs/` im Repo.
4. Repo → **Settings → Pages**: Source „Deploy from a branch“, Branch `main`, Ordner `/docs`.
5. Fertig. Feed-URL: `https://<DEIN-NAME>.github.io/<REPO-NAME>/feed.xml`
   (Startseite mit Feed-Autodiscovery: `https://<DEIN-NAME>.github.io/<REPO-NAME>/`).

## Hinweise

- GitHubs Zeitplan ist „best effort“: Läufe kommen oft einige Minuten später.
- In öffentlichen Repos deaktiviert GitHub Zeitpläne nach 60 Tagen ohne Repo-Aktivität.
  Du bekommst vorher eine Mail; einfach unter Actions wieder aktivieren.
- Schlägt das Parsen fehl (Seite umgebaut), bleibt der alte Feed unverändert und der Lauf wird rot.
- Lokal testen: `pip install -r requirements.txt && python build_feed.py`
- Für einen eigenen Namen/Domain: `FEED_TITLE` in `build_feed.py` ändern bzw. Custom Domain in den Pages-Einstellungen.
