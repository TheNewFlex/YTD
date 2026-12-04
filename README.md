YouTube Downloader (portable)

PySide6 + yt-dlp + FFmpeg (imageio-ffmpeg) + Deno (yt-dlp JS runtime). Mindent tartalmaz a build, nincs telepítés.

## Használat (felhasználóknak)

| Rendszer              | Fájl                          | Indítás                                                                                                                                 |
| --------------------- | ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Windows 10/11         | `YouTubeDownloader.exe`      | Dupla kattintás (SmartScreen: „További információ → Futtatás mindenképp”)                                                        |
| macOS (Apple Silicon) | `YouTubeDownloader.dmg`      | Nyisd meg, húzd ki a `.app`-ot bárhová, első indításkor jobb klikk → Megnyitás. Ha blokkol: `xattr -cr YouTubeDownloader.app` |
| Linux x86_64          | `YouTubeDownloader.AppImage` | `chmod +x YouTubeDownloader.AppImage && ./YouTubeDownloader.AppImage`                                                                   |

1. Illeszd be a linket (automatikusan ellenőrzi), 2. válassz formátumot/minőséget/mappát, 3. pipáld be a jogosultsági megerősítést, 4. Letöltés.

Beállítások és előzmények: a program mellett, a `YouTubeDownloader_data` mappában (ha ott nem írható, akkor `~/.youtube-downloader`).

## Build (fejlesztőknek)

1. Töltsd fel GitHubra.
2. **Actions → Build portable apps → Run workflow** (vagy `git tag v1.0.0 && git push --tags` → Release).
3. A kész fájlok az Artifacts / Releases alatt lesznek. Hetente automatikusan újraépül (a yt-dlp frissen tartásához).

Helyi futtatás: `pip install -r requirements.txt && python tools/make_icon.py && python tools/fetch_deno.py <deno-target> && python app/main.py`

## Jogi megjegyzés

Csak saját, szabad licencű vagy engedéllyel rendelkező tartalmat tölts le. A YouTube szolgáltatási feltételei és a szerzői jog betartása a felhasználó felelőssége. Az FFmpeg GPL/LGPL, a yt-dlp Unlicense, a PySide6 LGPL licenc alatt áll.
