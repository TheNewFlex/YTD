"""Downloads the Deno JS runtime (needed by yt-dlp for YouTube) into ./bin so it gets bundled."""
import io, sys, urllib.request, zipfile
from pathlib import Path
target = sys.argv[1]
url = f"https://github.com/denoland/deno/releases/latest/download/deno-{target}.zip"
data = urllib.request.urlopen(url, timeout=120).read()
Path("bin").mkdir(exist_ok=True)
zipfile.ZipFile(io.BytesIO(data)).extractall("bin")
print("deno ready:", list(Path("bin").iterdir()))
