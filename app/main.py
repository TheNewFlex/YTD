"""YouTube Downloader – portable PySide6 + yt-dlp + FFmpeg desktop app."""
import json, os, re, sys, tempfile, urllib.request
from pathlib import Path

from PySide6.QtCore import (Qt, QThread, Signal, QTimer, QUrl, QPropertyAnimation,
                            QEasingCurve)
from PySide6.QtGui import QPixmap, QDesktopServices
from PySide6.QtWidgets import (QApplication, QWidget, QVBoxLayout, QHBoxLayout, QFrame,
                               QLabel, QLineEdit, QPushButton, QComboBox, QCheckBox,
                               QProgressBar, QFileDialog, QListWidget, QScrollArea,
                               QGraphicsOpacityEffect)
import yt_dlp

APP_NAME = "YouTube Downloader"
YT_RE = re.compile(r"^(https?://)?((www|m|music)\.)?(youtube\.com/(watch\?.*v=|shorts/|live/|embed/)|youtu\.be/)[\w-]{11}")
QUALITIES = [360, 480, 720, 1080, 1440, 2160]


# ---------- portable paths ----------
def app_dir() -> Path:
    if os.environ.get("APPIMAGE"):
        return Path(os.environ["APPIMAGE"]).resolve().parent
    if getattr(sys, "frozen", False):
        p = Path(sys.executable).resolve().parent
        return p.parents[2] if sys.platform == "darwin" else p   # folder containing the .app
    return Path(__file__).resolve().parent


def data_dir() -> Path:
    for base in (app_dir(), Path.home() / ".youtube-downloader"):
        d = base / "YouTubeDownloader_data"
        try:
            d.mkdir(parents=True, exist_ok=True)
            t = d / ".w"; t.write_text("x"); t.unlink()
            return d
        except OSError:
            continue
    return Path(tempfile.gettempdir())


def res(rel: str) -> Path:
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / rel


def ffmpeg_path() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def deno_path():
    p = res("bin/deno.exe" if sys.platform == "win32" else "bin/deno")
    if p.exists():
        try: os.chmod(p, 0o755)
        except OSError: pass
        return p
    return None


def load_json(p: Path, default):
    try: return json.loads(p.read_text("utf-8"))
    except Exception: return default


def save_json(p: Path, obj):
    try: p.write_text(json.dumps(obj, ensure_ascii=False, indent=1), "utf-8")
    except OSError: pass


# ---------- helpers ----------
def base_opts(cache: Path):
    o = {"quiet": True, "no_warnings": True, "noplaylist": True, "socket_timeout": 20,
         "ffmpeg_location": ffmpeg_path(), "cache_dir": str(cache / "cache")}
    d = deno_path()
    if d: o["js_runtimes"] = {"deno": {"path": str(d)}}
    return o


def clean_err(e) -> str:
    s = re.sub(r"\x1b\[[0-9;]*m", "", str(e)).strip().splitlines()
    return (s[-1] if s else "Ismeretlen hiba")[:300]


def fmt_dur(s):
    s = int(s or 0); h, r = divmod(s, 3600); m, sec = divmod(r, 60)
    return f"{h}:{m:02d}:{sec:02d}" if h else f"{m}:{sec:02d}"


def fmt_speed(b):
    if not b: return "–"
    for u in ("B", "KB", "MB", "GB"):
        if b < 1024: return f"{b:.1f} {u}/s"
        b /= 1024
    return f"{b:.1f} TB/s"


# ---------- workers ----------
class InfoWorker(QThread):
    ok = Signal(dict, bytes)
    fail = Signal(str)

    def __init__(self, url, cache):
        super().__init__(); self.url, self.cache = url, cache

    def run(self):
        try:
            with yt_dlp.YoutubeDL({**base_opts(self.cache), "skip_download": True}) as y:
                info = y.extract_info(self.url, download=False)
            if info.get("is_live"):
                raise ValueError("Élő közvetítés nem tölthető le.")
            thumb = b""
            try:
                req = urllib.request.Request(f"https://i.ytimg.com/vi/{info['id']}/hqdefault.jpg",
                                             headers={"User-Agent": "Mozilla/5.0"})
                thumb = urllib.request.urlopen(req, timeout=10).read()
            except Exception:
                pass
            slim = {k: info.get(k) for k in ("id", "title", "duration", "uploader")}
            slim["heights"] = sorted({f["height"] for f in info.get("formats", [])
                                      if f.get("height") and f.get("vcodec") not in (None, "none")})
            self.ok.emit(slim, thumb)
        except Exception as e:
            self.fail.emit(clean_err(e))


class Cancelled(Exception):
    pass


class DlWorker(QThread):
    prog = Signal(float, str, str, str)
    done = Signal(str)
    fail = Signal(str)
    stopped = Signal()

    def __init__(self, url, height, mp3, outdir, cache):
        super().__init__()
        self.url, self.height, self.mp3, self.outdir, self.cache = url, height, mp3, outdir, cache
        self._cancel, self.stage = False, 1

    def cancel(self): self._cancel = True

    def hook(self, d):
        if self._cancel: raise Cancelled()
        if d["status"] == "downloading":
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            pct = d.get("downloaded_bytes", 0) / tot * 100 if tot else 0
            eta = d.get("eta")
            eta_s = f"{int(eta)//60}:{int(eta)%60:02d}" if eta is not None else "–"
            self.prog.emit(pct, fmt_speed(d.get("speed")), eta_s, f"Letöltés ({self.stage}. rész)")
        elif d["status"] == "finished":
            self.stage += 1

    def pp_hook(self, d):
        if d["status"] == "started":
            self.prog.emit(100, "–", "–", "Feldolgozás (FFmpeg)…")

    def run(self):
        try:
            o = base_opts(self.cache)
            o.update(outtmpl=str(Path(self.outdir) / "%(title).150B [%(id)s].%(ext)s"),
                     progress_hooks=[self.hook], postprocessor_hooks=[self.pp_hook],
                     windowsfilenames=True, continuedl=True)
            if self.mp3:
                o.update(format="bestaudio/best", postprocessors=[
                    {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}])
            else:
                h = self.height
                if h:
                    f = (f"bv*[vcodec^=avc1][height<={h}]+ba[ext=m4a]/bv*[height<={h}]+ba/b[height<={h}]/b")
                else:
                    f = "bv*[vcodec^=avc1]+ba[ext=m4a]/bv*+ba/b"
                o.update(format=f, merge_output_format="mp4")
            with yt_dlp.YoutubeDL(o) as y:
                info = y.extract_info(self.url, download=True)
            fp = ((info.get("requested_downloads") or [{}])[0]).get("filepath") or ""
            self.done.emit(fp)
        except Cancelled:
            self.stopped.emit()
        except Exception as e:
            if self._cancel: self.stopped.emit()
            else: self.fail.emit(clean_err(e))


# ---------- UI ----------
STYLE = """
* { font-family: 'Segoe UI','SF Pro Text','Inter','Ubuntu',sans-serif; font-size: 14px; color:#eaeaea; }
QWidget#root, QScrollArea, QScrollArea > QWidget > QWidget { background:#0f0f12; }
QFrame#card { background:#1a1a20; border:1px solid #26262e; border-radius:16px; }
QLabel#h1 { font-size:26px; font-weight:700; }
QLabel#sub, QLabel#muted { color:#8d8d99; }
QLabel#title { font-size:17px; font-weight:600; }
QLabel#err { color:#ff6b6b; }
QLineEdit, QComboBox { background:#121217; border:1px solid #2c2c36; border-radius:10px; padding:9px 12px; }
QLineEdit:focus, QComboBox:focus { border:1px solid #ff0033; }
QComboBox QAbstractItemView { background:#1a1a20; selection-background-color:#ff0033; border:0; }
QPushButton { background:#26262e; border:0; border-radius:10px; padding:10px 18px; }
QPushButton:hover { background:#32323d; }
QPushButton:disabled { color:#5c5c66; background:#1d1d24; }
QPushButton#dl { background:#ff0033; color:white; font-weight:700; font-size:15px; padding:13px 26px; border-radius:12px; }
QPushButton#dl:hover { background:#ff2a55; }
QPushButton#dl:disabled { background:#4a1520; color:#8a6a72; }
QProgressBar { background:#121217; border:0; border-radius:7px; height:14px; text-align:center; color:transparent; }
QProgressBar::chunk { background:#ff0033; border-radius:7px; }
QCheckBox { color:#b5b5c0; spacing:8px; }
QListWidget { background:#121217; border:0; border-radius:10px; padding:4px; }
QListWidget::item { padding:6px; }
QListWidget::item:hover { background:#1f1f27; }
"""


def card():
    f = QFrame(); f.setObjectName("card")
    lay = QVBoxLayout(f); lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(12)
    return f, lay


def fade_in(w, ms=350):
    eff = QGraphicsOpacityEffect(w); w.setGraphicsEffect(eff)
    a = QPropertyAnimation(eff, b"opacity", w)
    a.setDuration(ms); a.setStartValue(0.0); a.setEndValue(1.0); a.setEasingCurve(QEasingCurve.OutCubic)
    a.finished.connect(lambda: w.setGraphicsEffect(None))
    w._anim = a; a.start()


class Win(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("root"); self.setWindowTitle(APP_NAME)
        self.resize(860, 780); self.setMinimumSize(560, 560)
        self.data = data_dir()
        self.cfg = load_json(self.data / "settings.json", {})
        self.history = load_json(self.data / "history.json", [])
        self.info = self.iw = self.dw = None
        self.url = ""
        self.mp3 = False

        outer = QVBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setFrameShape(QFrame.NoFrame)
        outer.addWidget(sc)
        body = QWidget(); sc.setWidget(body)
        v = QVBoxLayout(body); v.setContentsMargins(28, 24, 28, 24); v.setSpacing(16)

        h1 = QLabel("▶  YouTube Downloader"); h1.setObjectName("h1")
        sub = QLabel("Portable · telepítés nélkül · csak olyan tartalomhoz, amelynek letöltése engedélyezett")
        sub.setObjectName("sub"); sub.setWordWrap(True)
        v.addWidget(h1); v.addWidget(sub)

        # URL
        c, l = card(); row = QHBoxLayout()
        self.deb = QTimer(self); self.deb.setSingleShot(True); self.deb.timeout.connect(self.check)
        self.url_in = QLineEdit(); self.url_in.setPlaceholderText("Illeszd be a YouTube-linket…")
        self.url_in.textChanged.connect(lambda: self.deb.start(700))
        self.check_btn = QPushButton("Ellenőrzés"); self.check_btn.clicked.connect(self.check)
        row.addWidget(self.url_in, 1); row.addWidget(self.check_btn)
        self.status = QLabel(""); self.status.setObjectName("muted"); self.status.setWordWrap(True)
        l.addLayout(row); l.addWidget(self.status); v.addWidget(c)

        # video card
        self.vcard, l = card(); r = QHBoxLayout(); r.setSpacing(16)
        self.thumb = QLabel(); self.thumb.setFixedSize(256, 144)
        self.thumb.setStyleSheet("background:#121217;border-radius:12px;"); self.thumb.setAlignment(Qt.AlignCenter)
        t = QVBoxLayout()
        self.v_title = QLabel(); self.v_title.setObjectName("title"); self.v_title.setWordWrap(True)
        self.v_meta = QLabel(); self.v_meta.setObjectName("muted"); self.v_meta.setWordWrap(True)
        t.addWidget(self.v_title); t.addWidget(self.v_meta); t.addStretch()
        r.addWidget(self.thumb); r.addLayout(t, 1); l.addLayout(r)
        self.vcard.hide(); v.addWidget(self.vcard)

        # options
        self.ocard, l = card(); g = QHBoxLayout()
        self.fmt = QComboBox(); self.fmt.addItems(["MP4 (videó)", "MP3 (hang)"])
        self.fmt.setCurrentIndex(self.cfg.get("fmt", 0)); self.fmt.currentIndexChanged.connect(self.fmt_changed)
        self.qual = QComboBox()
        for lab, w in (("Formátum", self.fmt), ("Minőség", self.qual)):
            col = QVBoxLayout(); a = QLabel(lab); a.setObjectName("muted"); col.addWidget(a); col.addWidget(w); g.addLayout(col, 1)
        l.addLayout(g)
        fr = QHBoxLayout()
        self.folder = QLineEdit(self.cfg.get("folder", str(Path.home() / "Downloads"))); self.folder.setReadOnly(True)
        b = QPushButton("Mappa…"); b.clicked.connect(self.pick_folder)
        fr.addWidget(self.folder, 1); fr.addWidget(b); l.addLayout(fr)
        self.ok_chk = QCheckBox("Megerősítem, hogy jogom van letölteni ezt a tartalmat (saját, szabad licencű vagy engedéllyel rendelkező).")
        self.ok_chk.setChecked(self.cfg.get("ack", False)); self.ok_chk.stateChanged.connect(self.refresh_btns)
        l.addWidget(self.ok_chk)
        br = QHBoxLayout()
        self.dl_btn = QPushButton("⬇  Letöltés"); self.dl_btn.setObjectName("dl"); self.dl_btn.clicked.connect(self.start_dl)
        self.cancel_btn = QPushButton("✕  Megszakítás"); self.cancel_btn.clicked.connect(self.cancel_dl)
        br.addWidget(self.dl_btn, 1); br.addWidget(self.cancel_btn); l.addLayout(br)
        self.ocard.hide(); v.addWidget(self.ocard)

        # progress
        self.pcard, l = card()
        self.bar = QProgressBar(); self.bar.setRange(0, 1000); self.bar.setTextVisible(False)
        self.bar_anim = QPropertyAnimation(self.bar, b"value", self); self.bar_anim.setDuration(250)
        s = QHBoxLayout()
        self.p_pct, self.p_speed, self.p_eta = QLabel("0%"), QLabel("–"), QLabel("–")
        for w in (self.p_pct, self.p_speed, self.p_eta): w.setObjectName("title" if w is self.p_pct else "muted")
        s.addWidget(self.p_pct); s.addStretch(); s.addWidget(self.p_speed); s.addSpacing(16); s.addWidget(self.p_eta)
        self.p_state = QLabel(""); self.p_state.setObjectName("muted"); self.p_state.setWordWrap(True)
        l.addWidget(self.bar); l.addLayout(s); l.addWidget(self.p_state)
        self.pcard.hide(); v.addWidget(self.pcard)

        # history
        hl = QLabel("Előzmények (dupla kattintás: mappa megnyitása)"); hl.setObjectName("muted")
        self.hist = QListWidget(); self.hist.setMinimumHeight(120)
        self.hist.itemDoubleClicked.connect(self.open_item)
        v.addWidget(hl); v.addWidget(self.hist); v.addStretch()
        self.fill_hist(); self.fmt_changed(); self.refresh_btns()
        fade_in(self, 500)

    # --- state helpers
    def busy(self): return self.dw is not None and self.dw.isRunning()

    def refresh_btns(self):
        self.dl_btn.setEnabled(bool(self.info) and self.ok_chk.isChecked() and not self.busy())
        self.cancel_btn.setEnabled(self.busy())
        self.check_btn.setEnabled(not self.busy())

    def set_status(self, msg, err=False):
        self.status.setText(msg); self.status.setObjectName("err" if err else "muted")
        self.status.style().unpolish(self.status); self.status.style().polish(self.status)

    def fmt_changed(self):
        self.qual.setEnabled(self.fmt.currentIndex() == 0)

    def pick_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Mentési mappa", self.folder.text())
        if d: self.folder.setText(d)

    # --- info
    def check(self):
        url = self.url_in.text().strip()
        if not url: return self.set_status("")
        if not YT_RE.match(url): return self.set_status("Ez nem tűnik érvényes YouTube-videó linknek.", True)
        if self.busy() or (self.iw and self.iw.isRunning()): return
        self.url = url; self.set_status("Ellenőrzés…")
        self.iw = InfoWorker(url, self.data); self.iw.ok.connect(self.on_info); self.iw.fail.connect(self.on_info_fail)
        self.iw.start()

    def on_info_fail(self, m):
        self.info = None; self.vcard.hide(); self.ocard.hide(); self.set_status(m, True); self.refresh_btns()

    def on_info(self, info, thumb):
        self.info = info; self.set_status("✓ Videó megtalálva")
        pm = QPixmap()
        if thumb and pm.loadFromData(thumb):
            self.thumb.setPixmap(pm.scaled(256, 144, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
        else:
            self.thumb.setText("nincs előnézet")
        self.v_title.setText(info["title"] or "?")
        self.v_meta.setText(f"{info.get('uploader') or ''}\nHossz: {fmt_dur(info['duration'])}")
        mx = max(info["heights"], default=0)
        self.qual.clear()
        opts = [h for h in QUALITIES if h <= mx]
        if mx and not opts: opts = [mx]
        for h in opts: self.qual.addItem(f"{h}p", h)
        if not opts: self.qual.addItem("Legjobb elérhető", 0)
        i = self.qual.findData(1080)
        self.qual.setCurrentIndex(i if i >= 0 else self.qual.count() - 1)
        for w in (self.vcard, self.ocard):
            if w.isHidden(): w.show(); fade_in(w)
        self.refresh_btns()

    # --- download
    def start_dl(self):
        out = Path(self.folder.text())
        try:
            out.mkdir(parents=True, exist_ok=True); t = out / ".w"; t.write_text("x"); t.unlink()
        except OSError:
            return self.set_status("A mentési mappa nem írható.", True)
        self.cfg.update(folder=str(out), fmt=self.fmt.currentIndex(), ack=self.ok_chk.isChecked())
        save_json(self.data / "settings.json", self.cfg)
        self.mp3 = self.fmt.currentIndex() == 1
        self.dw = DlWorker(self.url, self.qual.currentData() or 0, self.mp3, str(out), self.data)
        self.dw.prog.connect(self.on_prog); self.dw.done.connect(self.on_done)
        self.dw.fail.connect(self.on_fail); self.dw.stopped.connect(self.on_stop)
        self.set_bar(0); self.p_pct.setText("0%"); self.p_speed.setText("–"); self.p_eta.setText("–")
        self.p_state.setText("Indítás…")
        if self.pcard.isHidden(): self.pcard.show(); fade_in(self.pcard)
        self.dw.start(); self.refresh_btns()

    def cancel_dl(self):
        if self.busy(): self.dw.cancel(); self.p_state.setText("Megszakítás…")

    def set_bar(self, pct):
        self.bar_anim.stop(); self.bar_anim.setEndValue(int(pct * 10)); self.bar_anim.start()

    def on_prog(self, pct, sp, eta, st):
        self.set_bar(pct); self.p_pct.setText(f"{pct:.0f}%"); self.p_speed.setText(sp)
        self.p_eta.setText(f"hátra: {eta}"); self.p_state.setText(st)

    def on_done(self, path):
        self.set_bar(100); self.p_pct.setText("100%"); self.p_state.setText("✓ Kész: " + (path or self.folder.text()))
        self.history.insert(0, {"title": self.info["title"], "path": path or self.folder.text(),
                                "fmt": "MP3" if self.mp3 else "MP4"})
        self.history = self.history[:50]; save_json(self.data / "history.json", self.history)
        self.fill_hist(); self.refresh_btns()

    def on_fail(self, m): self.p_state.setText("Hiba: " + m); self.refresh_btns()
    def on_stop(self): self.set_bar(0); self.p_pct.setText("0%"); self.p_state.setText("Megszakítva."); self.refresh_btns()

    def fill_hist(self):
        self.hist.clear()
        for h in self.history[:20]: self.hist.addItem(f"[{h['fmt']}] {h['title']}")

    def open_item(self, it):
        p = Path(self.history[self.hist.row(it)]["path"])
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p if p.is_dir() else p.parent)))

    def closeEvent(self, e):
        if self.busy(): self.dw.cancel(); self.dw.wait(4000)
        super().closeEvent(e)


def main():
    app = QApplication(sys.argv); app.setStyleSheet(STYLE); app.setApplicationName(APP_NAME)
    w = Win(); w.show(); sys.exit(app.exec())


if __name__ == "__main__":
    main()
