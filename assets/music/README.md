# Music

Only tracks with a licence record in `manifest.json` are used (Phase 12.6): CC0 or public domain, the page that says so,
the SHA-256 of the file, and `approved: true` once you have listened to it. A file without that record is shown in
the Video section as "not usable", with the reason, and is never rendered.

Add tracks like this:

1. Put the track in `assets/sources.json` under `"music"`: file name, download address, title, author, mood, licence,
   the licence page and the day you read it. Check the licence page yourself: a site can say CC0 for one track and
   something else for the next.
2. Run `python scripts/fetch_assets.py`. It downloads the file, writes its SHA-256 to `manifest.json`, leaves it unapproved.
3. Listen to it, then `python scripts/fetch_assets.py --approve <file>`.
4. `python scripts/fetch_assets.py --list` shows every file and why a blocked one is blocked.

Audio files are not committed (see `.gitignore`); `sources.json` and `manifest.json` are, so another machine can fetch and
check the same files. Your own recordings cannot be added here at the moment: the record accepts CC0 and public domain only.

With no file chosen, a quiet pad is made for each scene's mood. That needs nothing from here.
