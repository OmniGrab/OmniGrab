"""Chat replay of past streams: where viewers suddenly typed a lot, so the AI can see (CHAT) marks on old videos too.

Live streams already have this (live.py reads the chat as it happens). For a past stream the replay is read once:
  - YouTube past live streams: the "live_chat" replay that yt-dlp can save.
  - Twitch VODs: the public comments endpoint, read in parallel time slices.
Anything else, or a replay the platform won't give, simply means no (CHAT) marks: clips are then picked from the
words and the loudness as before. Nothing here can stop a job.
"""
import json
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np

TWITCH_GQL = "https://gql.twitch.tv/gql"
TWITCH_CLIENT = "kimne78kx3ncx6brgo4mv6wki5h1ko"       # the public web client id that twitch.tv itself sends
BUDGET_SEC = 240                                        # longest time spent reading one replay


def _youtube(url: str) -> list:
    from . import media
    work = Path(tempfile.mkdtemp(prefix="chat"))
    try:
        with media._ydl({"skip_download": True, "writesubtitles": True, "subtitleslangs": ["live_chat"],
                         "outtmpl": str(work / "c.%(ext)s")}) as y:
            y.download([url])
        f = next(iter(work.glob("*.live_chat.json")), None)
        if not f:
            return []
        out = []
        with f.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = re.search(r'"videoOffsetTimeMsec"\s*:\s*"(\d+)"', line)
                if m and '"addChatItemAction"' in line:
                    out.append(int(m.group(1)) / 1000)
        return out
    finally:
        import shutil
        shutil.rmtree(work, ignore_errors=True)


def _twitch_slice(vid: str, start: int, end: int, deadline: float) -> list:
    out, offset, cursor = [], start, None
    with httpx.Client(timeout=15, headers={"Client-Id": TWITCH_CLIENT}) as cl:
        while time.time() < deadline:
            var = {"videoID": vid, "cursor": cursor} if cursor else {"videoID": vid, "contentOffsetSeconds": offset}
            q = [{"operationName": "VideoCommentsByOffsetOrCursor", "variables": var,
                  "query": "query VideoCommentsByOffsetOrCursor($videoID: ID!, $contentOffsetSeconds: Int, $cursor: Cursor) {"
                           " video(id: $videoID) { comments(contentOffsetSeconds: $contentOffsetSeconds, after: $cursor) {"
                           " edges { cursor node { contentOffsetSeconds } } pageInfo { hasNextPage } } } }"}]
            r = cl.post(TWITCH_GQL, json=q)
            if r.status_code != 200:
                break
            data = (((r.json() or [{}])[0].get("data") or {}).get("video") or {}).get("comments") or {}
            edges = data.get("edges") or []
            if not edges:
                break
            for e in edges:
                t = (e.get("node") or {}).get("contentOffsetSeconds")
                if isinstance(t, (int, float)):
                    out.append(float(t))
            last = out[-1] if out else offset
            if last >= end or not (data.get("pageInfo") or {}).get("hasNextPage"):
                break
            cursor = edges[-1].get("cursor")
            if not cursor:
                break
    return [t for t in out if start <= t < end]


def _twitch(url: str, duration: float) -> list:
    m = re.search(r"twitch\.tv/(?:\w+/)?videos?/(\d+)", url)
    if not m or duration <= 0:
        return []
    vid, deadline = m.group(1), time.time() + BUDGET_SEC
    step = max(300, int(duration / 16) + 1)
    with ThreadPoolExecutor(8) as ex:
        parts = list(ex.map(lambda s: _twitch_slice(vid, s, min(int(duration) + 1, s + step), deadline),
                            range(0, int(duration) + 1, step)))
    return sorted(t for p in parts for t in p)


def fetch(url: str, duration: float) -> list:
    """Message times (seconds into the video) of a past stream's chat, or [] when there is no replay to read."""
    try:
        h = (re.search(r"https?://([^/]+)", url or "") or [None, ""])[1].lower()
        if "youtube.com" in h or h == "youtu.be":
            return _youtube(url)
        if "twitch.tv" in h:
            return _twitch(url, duration)
    except Exception:  # noqa: BLE001
        pass
    return []


def spikes(times: list, duration: float, offset: float = 0.0):
    """A function (start, end) -> True when chat got much busier than usual somewhere in that stretch.

    Messages are counted per second, summed over 10 seconds, and compared with the typical rate around them.
    `offset` is subtracted from every time, for videos where only a part was chosen."""
    n = int(duration) + 2
    if len(times) < 50 or n < 30:
        return None                       # too little chat to tell a burst from normal
    per = np.zeros(n, dtype=np.float32)
    for t in times:
        i = int(t - offset)
        if 0 <= i < n:
            per[i] += 1
    win = np.convolve(per, np.ones(10, dtype=np.float32), mode="same")
    k = 301                               # five minutes either side sets what "usual" means
    pad = np.pad(win, (k // 2, k // 2), mode="edge")
    base = np.array([np.median(pad[i:i + k]) for i in range(0, n)], dtype=np.float32) if n < 40000 else np.full(n, np.median(win))
    hot = win > np.maximum(base * 2.2, base + 6)
    marks = np.flatnonzero(hot)
    if not len(marks):
        return None

    def busy(s: float, e: float) -> bool:
        a, b = int(s) - 3, int(e) + 1          # people react a moment after it happens
        i = np.searchsorted(marks, a)
        return bool(i < len(marks) and marks[i] <= b)
    return busy
