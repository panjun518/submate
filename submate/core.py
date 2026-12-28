"""submate core: scan media library, find missing Chinese subtitles,
match subtitles from a local pool, fix encoding, apply with Emby naming.

Stdlib only. Never overwrites existing files.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

MEDIA_EXTS = {".strm", ".cas", ".mkv", ".mp4", ".avi", ".mov", ".ts", ".m2ts", ".wmv", ".flv", ".iso"}
SUB_EXTS = {".srt", ".ass", ".ssa", ".vtt", ".sub"}
ZH_HINTS = ("chs", "chi", "zho", "zh", "cn", "中文", "简体", "简中", "繁体", "繁中", "双语", "中字")
EP_RE = re.compile(r"[Ss](\d{1,2})[Ee](\d{1,3})")
YEAR_RE = re.compile(r"(19|20)\d{2}")
NOISE_RE = re.compile(
    r"\b(2160p|1080p|720p|480p|4k|uhd|hdr10?|dv|bluray|blu-ray|web-?dl|webrip|hdtv|"
    r"x26[45]|h\.?26[45]|hevc|avc|aac|dts|atmos|truehd|remux|proper|repack|extended|"
    r"10bit|8bit|chs|cht|chi|eng|sub|subs|subtitle)\b",
    re.I,
)


def episode_key(name: str):
    m = EP_RE.search(name)
    return (int(m.group(1)), int(m.group(2))) if m else None


def normalize_title(name: str) -> str:
    stem = Path(name).stem
    stem = EP_RE.sub(" ", stem)
    stem = YEAR_RE.sub(" ", stem)
    stem = NOISE_RE.sub(" ", stem)
    stem = re.sub(r"[\[\](){}._\-+]+", " ", stem)
    return re.sub(r"\s+", " ", stem).strip().lower()


def title_tokens(name: str) -> set[str]:
    return {t for t in normalize_title(name).split() if len(t) > 1}


def looks_chinese_sub(path: Path) -> bool:
    low = path.name.lower()
    if any(h in low for h in ZH_HINTS):
        return True
    try:
        text = decode_subtitle(path.read_bytes()[:65536])
    except OSError:
        return False
    cjk = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
    return cjk >= 20


def decode_subtitle(raw: bytes) -> str:
    for enc in ("utf-8-sig", "gb18030", "big5"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


@dataclass
class MediaItem:
    path: Path
    has_zh_sub: bool = False
    subs: list[str] = field(default_factory=list)

    @property
    def episode(self):
        return episode_key(self.path.name)


@dataclass
class Match:
    media: str
    subtitle: str
    score: float
    target: str


def scan_library(media_dir: Path) -> list[MediaItem]:
    items: list[MediaItem] = []
    by_dir: dict[Path, list[Path]] = {}
    for p in sorted(media_dir.rglob("*")):
        if p.is_file() and p.suffix.lower() in SUB_EXTS:
            by_dir.setdefault(p.parent, []).append(p)
    for p in sorted(media_dir.rglob("*")):
        if not (p.is_file() and p.suffix.lower() in MEDIA_EXTS):
            continue
        item = MediaItem(path=p)
        for sub in by_dir.get(p.parent, []):
            # subtitle belongs to this media if names share stem prefix
            if sub.stem.lower().startswith(p.stem.lower()):
                item.subs.append(sub.name)
                if looks_chinese_sub(sub):
                    item.has_zh_sub = True
        items.append(item)
    return items


def list_pool(pool_dir: Path | None) -> list[Path]:
    if not pool_dir or not pool_dir.is_dir():
        return []
    return [p for p in sorted(pool_dir.rglob("*")) if p.is_file() and p.suffix.lower() in SUB_EXTS]


def match_score(media: Path, sub: Path) -> float:
    me, se = episode_key(media.name), episode_key(sub.name)
    if me and se and me != se:
        return 0.0
    mt, st = title_tokens(media.name), title_tokens(sub.name)
    if not mt or not st:
        return 0.0
    overlap = len(mt & st) / max(len(mt), 1)
    score = overlap
    if me and se and me == se:
        score += 0.5
    if normalize_title(media.name) and normalize_title(media.name) in normalize_title(sub.name):
        score += 0.3
    return round(score, 3)


def plan_matches(items: list[MediaItem], pool: list[Path], threshold: float = 0.6) -> list[Match]:
    matches: list[Match] = []
    used: set[Path] = set()
    for item in items:
        if item.has_zh_sub:
            continue
        best, best_score = None, 0.0
        for sub in pool:
            if sub in used:
                continue
            s = match_score(item.path, sub)
            if s > best_score:
                best, best_score = sub, s
        if best is not None and best_score >= threshold:
            used.add(best)
            target = item.path.with_name(f"{item.path.stem}.chs{best.suffix.lower()}")
            matches.append(Match(str(item.path), str(best), best_score, str(target)))
    return matches


def apply_matches(matches: list[Match]) -> list[dict]:
    results = []
    for m in matches:
        target = Path(m.target)
        if target.exists():
            results.append({"target": m.target, "status": "skip-exists"})
            continue
        raw = Path(m.subtitle).read_bytes()
        if target.suffix in (".srt", ".ass", ".ssa", ".vtt"):
            target.write_text(decode_subtitle(raw), encoding="utf-8")
        else:
            shutil.copyfile(m.subtitle, target)
        results.append({"target": m.target, "status": "written", "from": m.subtitle, "score": m.score})
    return results


def shooter_filehash(path: Path) -> str:
    """Shooter.cn subtitle hash: md5 of four 4KB chunks. Local files only."""
    size = path.stat().st_size
    if size < 8192:
        raise ValueError("file too small for shooter hash")
    offsets = [4096, size // 3 * 2, size // 3, size - 8192]
    hashes = []
    with path.open("rb") as fh:
        for off in offsets:
            fh.seek(off)
            hashes.append(hashlib.md5(fh.read(4096)).hexdigest())
    return ";".join(hashes)


def shooter_download(media: Path, timeout: int = 15) -> Path | None:
    """Try shooter.cn for a local video file. Returns written subtitle path or None.
    STRM/CAS files have no local content, so they are skipped by caller."""
    data = urllib.parse.urlencode({
        "filehash": shooter_filehash(media),
        "pathinfo": media.name,
        "format": "json",
        "lang": "Chn",
    }).encode()
    req = urllib.request.Request(
        "https://www.shooter.cn/api/subapi.php", data=data,
        headers={"User-Agent": "submate/0.1"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8", "replace"))
    for entry in payload or []:
        for f in entry.get("Files", []):
            link, ext = f.get("Link"), (f.get("Ext") or "srt").lower()
            if not link:
                continue
            target = media.with_name(f"{media.stem}.chs.{ext}")
            if target.exists():
                return None
            with urllib.request.urlopen(link, timeout=timeout) as r:
                target.write_text(decode_subtitle(r.read()), encoding="utf-8")
            return target
    return None


def build_report(media_dir: Path, pool_dir: Path | None) -> dict:
    items = scan_library(media_dir)
    pool = list_pool(pool_dir)
    matches = plan_matches(items, pool)
    missing = [i for i in items if not i.has_zh_sub]
    return {
        "media_dir": str(media_dir),
        "pool_dir": str(pool_dir) if pool_dir else None,
        "total_media": len(items),
        "with_zh_sub": len(items) - len(missing),
        "missing_zh_sub": [str(i.path) for i in missing],
        "pool_subtitles": len(pool),
        "planned_matches": [m.__dict__ for m in matches],
    }
