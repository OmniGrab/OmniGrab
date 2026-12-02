"""Converting files: video and audio to another format, size or quality. Part of OmniGrab's job queue."""
from core.app import *  # noqa: F401,F403 - the shared settings, helpers and tools of OmniGrab


class ConvertJobs:
    def add_convert(self, files, opts):
        if not isinstance(files, list) or not files:
            raise ValueError("Choose at least one file.")
        if len(files) > 50:
            raise ValueError("Please convert at most 50 files at a time.")
        self._need_room(len(files))
        c = media.clean_convert_opts(opts)
        paths = list(dict.fromkeys(media.clean_media_path(f, media.MEDIA_EXT, EXTRA_FORBIDDEN) for f in files))
        chosen = None if c["same_folder"] else sec.clean_folder((opts or {}).get("folder") or self.settings["folder"], EXTRA_FORBIDDEN)
        with self.lock:
            for p in paths:
                fol = chosen or os.path.dirname(p)
                try:
                    fol = sec.clean_folder(fol, EXTRA_FORBIDDEN)
                except sec.ValidationError:
                    fol = self.settings["folder"]
                t = self._local(p, {"kind": "Convert", "fmt": c["fmt"], "quality": c["res"], "folder": fol, "conv": c}, "convert", os.path.basename(p))
                self.tasks.append(t)
        for t in self.tasks[-len(paths):]:
            if t.job == "convert" and not t.thumb:
                threading.Thread(target=lambda x=t: setattr(x, "thumb", x.thumb or self.local_thumb(x.src)), daemon=True).start()
        return {"added": len(paths)}

    def run_convert(self, t):
        o, c = t.opts, t.opts["conv"]
        ff = self._ready(t, "Reading the file")
        info = media.probe(t.src)
        if c["fmt"] in media.VIDEO_FMTS + ("GIF",) and not info.get("has_video"):
            raise ValueError("This file has no video. Choose an audio format.")
        if c["fmt"] in media.AUDIO_FMTS and not info.get("has_audio"):
            raise ValueError("This file has no sound, so it cannot become an audio file.")
        os.makedirs(o["folder"], exist_ok=True)
        if shutil.disk_usage(o["folder"]).free < 200 * 1048576:
            raise ValueError("Not enough free disk space in this folder.")
        out = media.unique_path(o["folder"], media.safe_stem(t.src), " (converted)", media.EXT.get(c["fmt"], "." + c["fmt"].lower()))
        try:
            media.run_ffmpeg(media.build_convert(ff, t.src, out, c, info), info.get("duration") or 0, self._prog(t, f"Converting to {c['fmt']}"), lambda: t.cancel)
        except BaseException:
            if os.path.exists(out):
                os.remove(out)
            raise
        self._finish_local(t, out)
