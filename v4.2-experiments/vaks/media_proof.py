"""Local WAV fingerprints and time codes copied from transcript text.

No audio is played, decoded or transcribed. A matching digest only means the
bytes are unchanged since the first successful binding in this catalog.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import PurePosixPath
import re
import stat
import wave

MAX_WAV_BYTES = 64 * 1024 * 1024
_EMBED = re.compile(r"!\[\[([^\[\]\r\n]+?)\]\]|!\[[^\[\]\r\n]*\]\(([^()\r\n]+)\)")
_AUDIO = re.compile(r"\.(wav|mp3|m4a|flac|mp4|ogg|webm|aac)(?:[?#|]|$)", re.I)
_TC = r"(?:(?:\d{1,3}):)?\d{1,2}:\d\d(?:[.,]\d{1,3})?"
_INTERVAL = re.compile(rf"(?<![\d:])({_TC})(?![\d:]|[.,]\d)"
                       rf"(?:\s*(?:--?>?|[–—~至])\s*({_TC})(?![\d:]|[.,]\d))?")
_SPEAKER = re.compile(r"^\s*([^\[\]:：#<>]{1,48}?)\s*[：:]")


def _path(rel, target, wiki):
    # Use exact paths only. No suffix lookup, URL decoding, or parent traversal.
    if (len(target)>1024 or re.search(r"[\x00-\x1f\\:%?#|]", target)
            or not target.lower().endswith(".wav")
            or any(not p or p.startswith(".") for p in target.split("/"))):
        return None
    if wiki and "/" in target:  # explicit vault-relative Wiki path
        return target
    return str(PurePosixPath(rel).parent / target)


def _fingerprint(root, path):
    """Bounded, descriptor-relative reads, including every parent directory."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    parts = path.split("/")
    if (len(parts)>32 or any(not p or p.startswith(".") for p in parts)
            or not path.lower().endswith(".wav") or "\\" in path):
        return {"status":"unsafe"}
    try:
        parent = os.open(root, flags)
        try:
            for part in parts[:-1]:
                sub = os.open(part, flags, dir_fd=parent)
                os.close(parent)
                parent = sub
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, "rb") as stream:
                before = os.fstat(fd)
                if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                    return {"status":"unsafe"}
                if before.st_size > MAX_WAV_BYTES:
                    return {"status":"too_large"}
                head = stream.read(12)
                if head[:4] != b"RIFF" or head[8:] != b"WAVE":
                    return {"status":"invalid_wav"}
                # Read header metadata only. No frames are decoded or listened to.
                stream.seek(0)
                try:
                    with wave.open(stream, "rb") as info:
                        duration = info.getnframes()*1000 // info.getframerate()
                except (wave.Error, EOFError, ZeroDivisionError, RuntimeError):
                    duration = None
                stream.seek(12)
                sha = hashlib.sha256(head)
                count = len(head)
                while chunk := stream.read(min(1024*1024, MAX_WAV_BYTES+1-count)):
                    count += len(chunk)
                    sha.update(chunk)
                after = os.fstat(fd)
                entry = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
                if (count != before.st_size or before.st_mtime_ns != after.st_mtime_ns
                        or before.st_ctime_ns != after.st_ctime_ns or not os.path.samestat(after, entry)):
                    return {"status":"unstable"}
                return {"status":"bound","sha256":sha.hexdigest(),"duration_ms":duration}
        finally:
            os.close(parent)
    except FileNotFoundError:
        return {"status":"missing"}
    except (OSError, ValueError):
        return {"status":"unsafe"}


def media_binding(root, rel, lines, previous):
    """Bind one explicit local embed. Retain its old baseline across syncs."""
    from .cellproof import markup_lines
    paths = set()
    for line, hidden in markup_lines(lines):
        if hidden or "![" not in line:
            continue
        for m in _EMBED.finditer(line):
            target = (m[1].split("|",1)[0] if m[1] else m[2]).strip()
            if not _AUDIO.search(target):
                continue
            paths.add(_path(rel, target, bool(m[1])))
            if len(paths)>1:
                return {"status":"ambiguous"}
    if not paths:
        return None
    path = paths.pop()
    if path is None:
        return {"status":"unsafe"}
    old = json.loads(previous["properties"]).get("_vaks_media", {}) if previous else {}
    current = _fingerprint(root, path)
    baseline = old.get("baseline_sha256") if old.get("path") == path else None
    return dict(current, path=path, baseline_sha256=baseline or current.get("sha256"))


_MESSAGES = {
    "unbound":"未绑定唯一的本地 WAV 音源。",
    "ambiguous":"有多个音源，无法为这段转录指定唯一录音。",
    "unsafe":"音源路径、格式或链接不受支持，未绑定。",
    "missing":"找不到登记的 WAV 音源。",
    "too_large":"WAV 超过 64 MiB，未核对指纹。",
    "invalid_wav":"音源缺少 RIFF/WAVE 标识，未绑定。",
    "unstable":"读取时音源发生变化，请重新核对。",
    "changed":"同名 WAV 音源指纹已变化，可能被替换，请核对原录音与转录版本。",
    "budget":"本次音源核对数量已达上限，请单独复查。"
}


def _audio(root, note, cache):
    binding = note.meta.get("_vaks_media", {})
    status = binding.get("status","unbound")
    path = binding.get("path")
    baseline = binding.get("baseline_sha256")
    latest = duration = None
    if path:
        if path not in cache and len(cache)<4:
            cache[path] = _fingerprint(root, path)
        live = cache.get(path, {"status":"budget"})
        latest = live.get("sha256")
        duration = live.get("duration_ms")
        status = live["status"]
        if latest:
            status = "unbound" if not baseline else "unchanged" if latest==baseline else "changed"
    return dict(status=status, audio_verified=False, path=path, duration_ms=duration, baseline_sha256=baseline,
                indexed_sha256=binding.get("sha256"), current_sha256=latest)


def _ms(stamp):
    if not stamp:
        return None
    whole, _, fraction = stamp.replace(",",".").partition(".")
    fields = list(map(int,whole.split(":")))
    if fields[-1]>=60 or len(fields)==3 and fields[-2]>=60:
        return None
    total = 0
    for value in fields:
        total = total*60+value
    return total*1000+int(fraction.ljust(3,"0"))


def _times(lines, start, end):
    intervals, missing, invalid, overlaps = [], [], [], []
    truncated = False
    for number in range(start, end+1):
        if number-start>=256:
            truncated = True
            break
        line = lines[number-1].strip()
        if not line or _EMBED.fullmatch(line) or line.startswith("#"):
            continue
        m = _INTERVAL.search(line)
        label = line
        if m:
            label = (line[:m.start()].rstrip("[ (【") + " " + line[m.end():].lstrip("] )】")).strip()
        speaker = _SPEAKER.match(label)
        if not m and not speaker:
            continue
        a,b = (_ms(m[1]),_ms(m[2])) if m else (None,None)
        if m and (a is None or m[2] and (b is None or b<=a)):
            invalid.append(number)
            a=b=None
        elif b is None:
            missing.append(number)
        intervals.append(dict(line=number,speaker=speaker[1].strip() if speaker else None,
                              stamp=m[0] if m else None,start_ms=a,end_ms=b))
    active=[]
    for row in sorted((r for r in intervals if r["end_ms"] is not None),key=lambda r:r["start_ms"]):
        a = row["start_ms"]
        active = [r for r in active if r["end_ms"]>a]
        for other in active:
            if len(overlaps)>=64:
                truncated = True
                break
            overlaps.append(dict(lines=[other["line"],row["line"]],start_ms=a,
                                 end_ms=min(other["end_ms"],row["end_ms"])))
        active.append(row)
    return dict(intervals=intervals,overlaps=overlaps,missing_lines=missing,
                invalid_lines=invalid,truncated=truncated)


def transcript_proof(root, note, start, end, cache, is_transcript=False, context=None):
    # Avoid treating ordinary schedules such as 09:00–17:00 as speech.
    if not is_transcript and not context and not any(
            ":" in s and (m:=_INTERVAL.search(s)) and m[2]
            and (m[1].count(":")==2 or "_vaks_media" in note.meta)
            for s in note.lines[start-1:end]):
        return {}
    audio = _audio(root,note,cache)
    times = _times(note.lines,start,end)
    warnings = ["时间码和说话人取自转录文字，仅供定位，未回听音频。"]
    if context:
        # Preserve the risk, without extending a narrowed citation to the other speaker.
        outside = [r for r in context["overlaps"] if sum(start<=n<=end for n in r["lines"])==1]
        if outside:
            times["context_overlaps"] = outside
            warnings.append("所引时间与本次上下文中的另一段重叠，请核对相邻发言。")
    if audio["status"] in _MESSAGES:
        warnings.append(_MESSAGES[audio["status"]])
    duration = audio["duration_ms"]
    if duration is not None:
        times["out_of_bounds"] = [r["line"] for r in times["intervals"]
                                  if r["start_ms"] is not None and
                                  (r["start_ms"]>=duration or (r["end_ms"] or 0)>duration)]
        if times["out_of_bounds"]:
            warnings.append(f"转录时间码超出 WAV 文件头标示的时长（{duration} 毫秒），请核对音源版本。")
    elif audio["current_sha256"]:
        warnings.append("无法从 WAV 文件头确认时长，时间码范围待核。")
    if times["overlaps"]:
        warnings.append("转录时间区间存在重叠，请逐段核对说话人。")
    if times["missing_lines"] or not times["intervals"]:
        warnings.append("转录缺少完整时间码，不推算起止时间。")
    if times["invalid_lines"]:
        warnings.append("转录中有无效或倒置的时间码。")
    if times["truncated"]:
        warnings.append("仅检查前 256 行，最多显示 64 处时间重叠。")
    return dict(transcript_time=times,audio=audio,transcript_warnings=warnings)
