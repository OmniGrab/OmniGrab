"""Caption and hashtag suggestions for clips.

Signals used, from strongest to weakest:
  1. What is actually said in that part of the video (the video's captions, when available)
  2. The video's own tags, category and title
  3. Optional: popular searches from Google's public autocomplete (clearly labelled as searches, not official trends)
There is no AI model involved, so tags are keyword based and always shown for the user to edit.
"""
import json
import math
import re
import urllib.parse
from collections import Counter

from core import security as sec

STOP = set("""a about above after again all also am an and any are as at be because been before being below between both but by can
could did do does doing down during each few for from further had has have having he her here hers him his how i if in into is it its
just me more most my no nor not now of off on once only or other our out over own same she should so some such than that the their them
then there these they this those through to too under until up very was we were what when where which while who why will with would you
your yours really like going know think want get got say said one two thing things people yeah okay right actually kind lot gonna
hai hain ka ki ke ko se mein par aur ya yeh woh kya nahi tha thi hum aap main bhi hota hoti kar kuch iss uss toh""".split())
GENERIC_LABEL = re.compile(r"^(peak|part|clip|chapter)\s*\d*$", re.I)
WORD = re.compile(r"[^\W\d_]{3,}(?:['’][^\W\d_]+)?", re.UNICODE)
PLATFORM_TAGS = {"shorts": ["#shorts", "#youtubeshorts"], "reels": ["#reels", "#instagramreels"], "tiktok": ["#fyp", "#foryou"]}
TS = re.compile(r"(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d+):)?(\d{2}):(\d{2})[.,](\d{3})")
_SUG_CACHE = {}


# ------------------------------------------------------------------ captions
def pick_caption(info):
    lang = str(info.get("language") or "en")
    base = lang.split("-")[0]
    for pool in (info.get("subtitles") or {}, info.get("automatic_captions") or {}):
        if not isinstance(pool, dict):
            continue
        for key in (lang, base, base + "-orig", "en", "en-orig"):
            files = pool.get(key)
            if not isinstance(files, list) or not files:
                continue
            by = {f.get("ext"): f for f in files if isinstance(f, dict) and f.get("url")}
            for ext in ("json3", "vtt"):
                if ext in by:
                    return {"url": by[ext]["url"], "ext": ext, "lang": key}
    return None


def parse_json3(raw):
    segs = []
    for ev in json.loads(raw).get("events", []):
        text = "".join(p.get("utf8", "") for p in (ev.get("segs") or [])).replace("\n", " ").strip()
        if text and "tStartMs" in ev:
            s = ev["tStartMs"] / 1000.0
            segs.append((s, s + (ev.get("dDurationMs") or 2000) / 1000.0, text))
    return segs


def json3_words(raw):
    """Timed words from YouTube json3 captions. Auto captions carry a time for every word; others are spread evenly."""
    words = []
    events = [e for e in json.loads(raw).get("events", []) if "tStartMs" in e and e.get("segs")]
    for k, ev in enumerate(events):
        base = ev["tStartMs"] / 1000.0
        end = base + (ev.get("dDurationMs") or 2000) / 1000.0
        if k + 1 < len(events):
            end = min(end, events[k + 1]["tStartMs"] / 1000.0) if ev.get("segs") and len(ev["segs"]) > 1 else end
        segs = [(p.get("utf8", ""), p.get("tOffsetMs")) for p in ev["segs"]]
        if len(segs) > 1 or segs[0][1] is not None:
            parts = [(t.strip(), base + (off or 0) / 1000.0) for t, off in segs if t.strip()]
            for i, (t, s) in enumerate(parts):
                e = parts[i + 1][1] if i + 1 < len(parts) else max(s + 0.2, min(end, s + 1.2))
                for tok in t.split():
                    words.append({"w": tok, "s": round(s, 3), "e": round(max(s + 0.05, e), 3)})
        else:
            toks = segs[0][0].replace("\n", " ").split()
            span = max(0.3, end - base)
            for i, tok in enumerate(toks):
                s = base + span * i / len(toks)
                words.append({"w": tok, "s": round(s, 3), "e": round(s + span / len(toks), 3)})
    words.sort(key=lambda w: w["s"])
    return words[:60000]


def vtt_words(raw):
    words = []
    for s, e, text in parse_vtt(raw):
        toks = text.split()
        for i, tok in enumerate(toks):
            a = s + (e - s) * i / len(toks)
            words.append({"w": tok, "s": round(a, 3), "e": round(a + (e - s) / len(toks), 3)})
    return words[:60000]


def load_words(cap):
    data, _ = sec.safe_fetch(cap["url"], 8_000_000, timeout=20)
    raw = data.decode("utf-8", "replace")
    return json3_words(raw) if cap["ext"] == "json3" else vtt_words(raw)


def parse_vtt(raw):
    segs, lines, i, last = [], raw.splitlines(), 0, ""
    while i < len(lines):
        m = TS.search(lines[i])
        if not m:
            i += 1
            continue
        g = m.groups()
        s = int(g[0] or 0) * 3600 + int(g[1]) * 60 + int(g[2]) + int(g[3]) / 1000
        e = int(g[4] or 0) * 3600 + int(g[5]) * 60 + int(g[6]) + int(g[7]) / 1000
        i += 1
        buf = []
        while i < len(lines) and lines[i].strip():
            buf.append(re.sub(r"<[^>]+>", "", lines[i]))
            i += 1
        text = " ".join(buf).strip()
        if text and text != last:
            segs.append((s, e, text))
            last = text
    return segs


def load_transcript(cap):
    data, _ = sec.safe_fetch(cap["url"], 4_000_000, timeout=15)
    raw = data.decode("utf-8", "replace")
    segs = parse_json3(raw) if cap["ext"] == "json3" else parse_vtt(raw)
    return segs[:20000]


# ------------------------------------------------------------------ keywords
def _terms(text):
    ws = [w.lower() for w in WORD.findall(text)]
    out = Counter(w for w in ws if w not in STOP and len(w) >= 4)
    for a, b in zip(ws, ws[1:]):
        if a not in STOP and b not in STOP and len(a) >= 3 and len(b) >= 3:
            out[a + " " + b] += 1
    return out


def build_df(segs, duration, win=30):
    n = max(1, int(duration // win) + 1)
    buckets = [[] for _ in range(n)]
    for s, _e, t in segs:
        buckets[min(n - 1, int(s // win))].append(t)
    df = Counter()
    for b in buckets:
        df.update(set(_terms(" ".join(b))))
    return df, n


def extract(text, df, n, k=5):
    scored = []
    for term, c in _terms(text).items():
        if " " in term and c < 2:
            continue
        idf = math.log(1 + n / (1 + df.get(term, 0)))
        scored.append((c * idf * (1.4 if " " in term else 1.0), term))
    scored.sort(reverse=True)
    out = []
    for _s, t in scored:
        if any(t in o or o in t for o in out):
            continue
        out.append(t)
        if len(out) >= k:
            break
    return out


def to_tag(phrase):
    words = re.findall(r"[^\W_]+", re.sub(r"['\u2019]", "", phrase), re.UNICODE)  # "don't" -> Dont, not DonT
    tag = "".join(w[:1].upper() + w[1:].lower() for w in words)
    return "#" + tag if 3 <= len(tag) <= 30 else None


def clip_text(segs, clip):
    return " ".join(t for s, e, t in segs if e > clip["start"] and s < clip["end"])


# Words that are common in speech but say nothing about the topic. They make weak hashtags.
WEAK_TAG = set("""week weeks year years day days month months time times today tomorrow yesterday thing things stuff people person
guy guys talk talking said says say tell told know knew think thought really actually basically literally going gonna want wanted
make made get got take took look looked come came went goes video videos watching watch channel trending without understanding
something anything everything nothing someone everyone anyone always never maybe still even much many lot lots kind sort way
first second third one two three four five six seven eight nine ten twenty thirty forty fifty hundred thousand
every thanks stay wants need needs better good great bad matlab yaani bhai yaar acha accha theek haan nahi bohat bahut kuch sab koi
yourself myself himself herself themselves ourselves itself problem problems start starts started starting stop stops stopped stopping
work works worked working write writes wrote writing written best worst most less more find found give gave keep kept let lets put use
used using try tried call called mean means begin began end ended ends next last other another same here there now then right left
dont doesnt didnt cant couldnt wont wouldnt isnt arent wasnt werent im ive youre youve thats theres whats lets well yeah okay
episode episodes part full final official clip clips copy new raw edit edited version podcast mp4 live stream streaming""".split())
NUMBER_WORDS = set("""zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen
nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million lakh lakhs crore crores first second third""".split())


def weak_tag(c):
    """True for tags nobody searches for: filler words, pronouns, verbs on their own, number words."""
    ws = re.findall(r"[^\W\d_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", re.sub(r"['\u2019]", "", str(c))).lower())  # "TwelveThousand" -> twelve thousand
    return not ws or all(w in WEAK_TAG for w in ws) or any(w in NUMBER_WORDS for w in ws) or len("".join(ws)) < 3


def make_tags(clip, segs, df, n, meta, platforms, trending=(), k=10, topics=()):
    text = clip_text(segs, clip)
    kws = [w for w in (extract(text, df, n, 12) if text else []) if not weak_tag(w)][:5]
    low_text = text.lower()
    lead = [t for t in topics if not weak_tag(t) and str(t).lower() in low_text][:3]  # the video's own subject first
    cands = lead + [w for w in kws if w not in lead]
    label = (clip.get("label") or "").strip()
    if label and not GENERIC_LABEL.match(label):
        cands.append(label)
    cands += [w for w in extract(meta.get("title", ""), Counter(), 1, 4) if not weak_tag(w)][:2]
    low = (text + " " + meta.get("title", "")).lower()
    own = [t for t in (meta.get("tags") or []) if any(w in low for w in re.findall(r"[^\W_]{4,}", str(t).lower()))]
    cands += (own or list(meta.get("tags") or []))[:3] if not text else own[:3]
    cands += list(meta.get("categories") or [])[:1]
    cands += list(trending)
    fixed = []
    for p in platforms or []:
        fixed += PLATFORM_TAGS.get(p, [])
    out, seen = [], set()
    for c in cands:
        t = to_tag(str(c))
        if t and t.lower() not in seen:
            seen.add(t.lower())
            out.append(t)
        if len(out) >= max(1, k - len(fixed)):
            break
    for t in fixed:
        if t.lower() not in seen:
            out.append(t)
    return sec.clean_hashtags(out, limit=k + 2)


def make_caption(clip, meta):
    label = (clip.get("label") or "").strip()
    title = (meta.get("title") or "").strip()
    cap = title if (not label or GENERIC_LABEL.match(label)) else f"{label}: {title}"
    return sec.clean_text(cap, 120)


def suggestions(q, lang="en"):
    """Popular searches for a keyword from Google's public autocomplete. Raises on network problems."""
    lang = re.sub(r"[^A-Za-z-]", "", str(lang))[:5] or "en"
    key = (q, lang)
    if key in _SUG_CACHE:
        return _SUG_CACHE[key]
    url = "https://suggestqueries.google.com/complete/search?client=firefox&ds=yt&hl=%s&q=%s" % (
        lang, urllib.parse.quote(q))
    data, _ = sec.safe_fetch(url, 200_000, timeout=6)
    arr = json.loads(data.decode("utf-8", "replace"))
    out = [s for s in arr[1] if isinstance(s, str)][:6]
    _SUG_CACHE[key] = out
    return out
