"""Watermark at post time: a short text (your channel name, @handle) is put on the copy that is uploaded.

The clip in your library is never changed. The marked copy is made in a temporary folder just before the
upload and deleted right after it. Each creator chooses the text, the corner and the platforms it goes on.
"""
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import config

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
FONT = "Poppins-ExtraBold.ttf"
MARGIN = 48
# x, y for drawtext; w/h are the video's, tw/th the text's
POS = {"tl": (f"{MARGIN}", f"{MARGIN + 60}"), "tr": (f"w-tw-{MARGIN}", f"{MARGIN + 60}"),
       "bl": (f"{MARGIN}", f"h-th-{MARGIN + 140}"), "br": (f"w-tw-{MARGIN}", f"h-th-{MARGIN + 140}"),
       "center": ("(w-tw)/2", "(h-th)/2")}


def wanted(creator: dict, platform: str) -> bool:
    return bool((creator or {}).get("watermark")) and platform in ((creator or {}).get("wm_on") or [])


def make(src: Path, text: str, pos: str = "br") -> tuple:
    """Write a marked copy of src. Returns (path, temp folder to delete afterwards)."""
    work = Path(tempfile.mkdtemp(prefix="wm", dir=config.TMP_DIR if config.TMP_DIR.exists() else None))
    try:
        # The text goes through a file and the font is copied in under a short name, so no quoting or drive
        # colons ever reach the filter: anything the person typed is safe.
        (work / "t.txt").write_text(text, encoding="utf-8")
        font = next((f for f in (config.FONTS_DIR / FONT, Path(__file__).parent / "fonts" / FONT) if f.exists()), None)
        if font:
            shutil.copyfile(font, work / "f.ttf")
        x, y = POS.get(pos, POS["br"])
        draw = (f"drawtext=textfile=t.txt{':fontfile=f.ttf' if font else ''}:fontsize=46:fontcolor=white@0.82:"
                f"borderw=3:bordercolor=black@0.55:shadowx=2:shadowy=2:shadowcolor=black@0.4:x={x}:y={y}")
        out = work / "post.mp4"
        cmd = ["ffmpeg", "-y", "-v", "error", "-i", str(src), "-vf", draw, "-c:v", "libx264", "-crf", "20",
               "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", "post.mp4"]
        p = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=NO_WINDOW, timeout=600)
        if p.returncode != 0 or not out.exists():
            raise RuntimeError("Could not add the watermark: " + (p.stderr or "")[-300:])
        return out, work
    except Exception:
        shutil.rmtree(work, ignore_errors=True)
        raise


def for_post(src: Path, creator: dict, platform: str):
    """The file to upload: a marked copy (path, temp folder) when this creator wants a watermark on this platform,
    otherwise the clip itself."""
    if not wanted(creator, platform):
        return src
    return make(src, creator["watermark"], creator.get("wm_pos") or "br")


def cleanup(work):
    if work:
        shutil.rmtree(work, ignore_errors=True)
