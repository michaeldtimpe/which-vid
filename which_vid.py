#!/usr/bin/env python3
"""which-vid: paste a release list, get best picks for your Plex setup.

Default profile: Plex on older Synology NAS -> Apple TV 4K.
Prefers Direct Play candidates (H.264 + DDP/Atmos; HEVC sinks, per the Radarr/Sonarr profile, WEB-DL over WEBRip,
no surprise 10-bit/multi-audio that tends to force NAS transcoding).

Usage:
    pbpaste | python3 which_vid.py      # pipe clipboard
    python3 which_vid.py                # reads clipboard automatically on macOS
    python3 which_vid.py < listing.txt  # from file
"""

import re
import subprocess
import sys
from dataclasses import dataclass, field

PROFILE_NAME = "Plex (Synology NAS, no HW transcode) -> Apple TV 4K -> Sonos — 1080p-first"

RES_RE = re.compile(r"\b(2160p|1080p|720p|480p)\b", re.I)
SIZE_RE = re.compile(r"([\d.]+)\s*(GiB|MiB|GB|MB)\b", re.I)
YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
# Any stated resolution, including odd ones (405p AMZN, 576p PAL). RES_RE stays
# the four standard tiers because vid-fix imports it.
ANY_RES_RE = re.compile(r"\b(\d{3,4})p\b", re.I)
# A single TV episode (S01E01, s02e06). Season packs don't match.
EP_RE = re.compile(r"\bs\d{1,2}e\d{1,3}", re.I)
# Source/codec tokens: lets a release with no resolution in its name still be
# recognised, and marks where an episode title ends and the tags begin.
MARKER_RE = re.compile(
    r"\b(web-?dl|webrip|web|dvdrip|dvd|bdrip|bluray|hdtv|sdtv|x264|x265|h\.?264"
    r"|h\.?265|hevc|xvid|divx)\b",
    re.I,
)
# Matched with a trailing guard so "HEVC10bit" counts but a group named
# "hevcFan" does not.
HEVC_RE = re.compile(r"\b(?:h\.?265|x265|hevc)(?![a-z])", re.I)
# AV1: the Direct Play profile scores it -10000 like HEVC, and the NAS has no hardware
# transcode to fall back on. Lookarounds, not \b, so "SAV1OR" doesn't match.
AV1_RE = re.compile(r"(?<![a-z0-9])av1(?![a-z0-9])", re.I)

# A 2.0 track is a permanent surround loss on an Apple TV -> Sonos chain: there
# is no centre or surround content to recover, however good the codec is.
# Only digits may precede: a dot is the release-name delimiter ("DDP.2.0"), so
# excluding it here would miss the common case while still catching "12.0".
STEREO_RE = re.compile(r"(?<!\d)2\.0(?!\d)")

# Foreign-audio markers. Deliberately NOT including NORDiC/SKST: those keep the
# original audio and are correctly tagged English (see home-infra lessons.md).
LANG_RE = re.compile(
    r"\b(truefrench|french|vff|vfq|vostfr|italian|ita|german|spanish"
    r"|castellano|latino|dubbed|dublado|pt-?br|brazilian|por"
    r"|rus|russian|ukr|ukrainian|pl|pol|polish|lektor|dubbing"
    r"|hindi|tamil|telugu|hun|hungarian|cze|czech|turkish)\b",
    re.I,
)
ENG_RE = re.compile(r"\b(eng|english)\b", re.I)
# Language words that are never an episode title, so they count even in title case.
UNAMBIGUOUS_LANG = {"truefrench", "vff", "vfq", "vostfr", "dubbed", "dublado", "lektor", "dubbing"}

# Release groups that are dubbing studios. Their names carry no language tag, and
# their releases often hold a foreign voice-over (sometimes as the default
# track). Not proof: The IT Crowd LostFilm WEBRips checked 2026-12-03 were
# English-only. So a match is a check-the-audio warning, lighter than a tagged
# dub. Matched anywhere in the name ("-LostFilm", "LostFilm.TV") but not inside
# a longer word. Add groups as they turn up.
DUB_STUDIOS = {
    "lostfilm": ("LostFilm", "Russian"),
    "newstudio": ("NewStudio", "Russian"),
    "hdrezka": ("HDRezka", "Russian"),
    "jaskier": ("Jaskier", "Russian"),
    "alexfilm": ("AlexFilm", "Russian"),
    "baibako": ("BaibaKo", "Russian"),
    "coldfilm": ("ColdFilm", "Russian"),
    "ideafilm": ("IdeaFilm", "Russian"),
}
DUB_STUDIO_RE = re.compile(r"(?<![a-z])(" + "|".join(DUB_STUDIOS) + r")(?![a-z])", re.I)


@dataclass
class Release:
    title: str
    size_gb: float = 0.0
    resolution: str = ""
    score: int = 0
    pros: list = field(default_factory=list)
    cons: list = field(default_factory=list)


def parse_size(line: str) -> float:
    m = SIZE_RE.search(line)
    if not m:
        return 0.0
    val, unit = float(m.group(1)), m.group(2).lower()
    return val / 1024 if unit.startswith("m") else val


def looks_like_title(line: str) -> bool:
    line = line.strip()
    # release titles are dot-separated; 4+ dots filters out prose
    if line.count(".") < 4:
        return False
    if RES_RE.search(line):
        return True
    # No standard resolution (405p, or none stated, as on many SD and
    # streaming-service TV releases): accept only a single whitespace-free token
    # carrying a source/codec marker, so size and prose lines stay out.
    return not re.search(r"\s", line) and bool(ANY_RES_RE.search(line) or MARKER_RE.search(line))


def parse(text: str) -> list[Release]:
    lines = [l for l in text.splitlines() if l.strip()]
    releases: list[Release] = []
    for i, line in enumerate(lines):
        line = line.strip()
        if not looks_like_title(line):
            continue
        r = Release(title=line)
        m = RES_RE.search(line) or ANY_RES_RE.search(line)
        r.resolution = m.group(0).lower() if m else ""
        # size is usually on the next non-title line within a few lines
        for j in range(i + 1, min(i + 4, len(lines))):
            if not looks_like_title(lines[j]) and SIZE_RE.search(lines[j]):
                r.size_gb = parse_size(lines[j])
                break
        # dedupe identical titles (same release listed on multiple indexers)
        if not any(x.title == r.title and abs(x.size_gb - r.size_gb) < 0.1 for x in releases):
            releases.append(r)
    return releases


def split_release(title: str) -> tuple[str, str]:
    """Split a release name into (title part, tag part) at the year, falling back
    to the resolution token.

    Language tags only ever live in the tag part, so scanning only that half is
    what stops "The.Italian.Job.2003.1080p..." from reading as an Italian dub.
    If neither marker is present we return an empty tag part rather than guess --
    a missed dub is cheaper than demoting a good release on a false positive.
    """
    starts = [m.start() for m in (YEAR_RE.search(title), EP_RE.search(title)) if m]
    if not starts:
        m = ANY_RES_RE.search(title)
        starts = [m.start()] if m else []
    if not starts:
        return title, ""
    cut = min(starts)
    return title[:cut], title[cut:]


def language_tags(tag_part: str) -> list[str]:
    """Foreign-language tags in the part of a release name after the title.

    On a TV episode the episode title sits between SxxEyy and the resolution or
    source, and a dub tag can sit there too ("S02E01.FRENCH.720p"). An episode
    title can also contain a language word ("S04E04.Italian.for.Beginners"). In
    that stretch only an all-caps tag, or one that is never a title word, counts.
    """
    ep = EP_RE.search(tag_part)
    if not ep:
        return LANG_RE.findall(tag_part)
    rest = tag_part[ep.end():]
    m = ANY_RES_RE.search(rest) or MARKER_RE.search(rest)
    episode_title, tail = (rest[: m.start()], rest[m.start():]) if m else (rest, "")
    hits = LANG_RE.findall(tail)
    for w in re.findall(r"[A-Za-z-]+", episode_title):
        if LANG_RE.fullmatch(w) and (w.isupper() or w.lower() in UNAMBIGUOUS_LANG):
            hits.append(w)
    return hits


def words(text: str) -> set:
    return {w.lower() for w in re.findall(r"[A-Za-z]{4,}", text)}


def score(r: Release, expect: str = "") -> Release:
    t = re.sub(r"[\s._\-]+", "", r.title.lower())
    raw = r.title.lower()  # delimiters kept, for word-boundary token matches
    s = 0
    pros: list[str] = []
    cons: list[str] = []

    # 1080p is the sweet spot for THIS chain. The NAS (Atom C2538) has no hardware
    # transcode, so anything that isn't Direct-Played stutters. 1080p H.264/HEVC
    # Direct-Plays on *every* client and survives an Apple TV set to 1080p output,
    # a weaker phone/browser, or a remote stream. 4K only Direct-Plays when the whole
    # endpoint is truly 4K; the moment it isn't, the NAS is asked to do a 4K->1080p
    # transcode it physically cannot keep up with. So we prefer 1080p over 4K.
    if r.resolution == "1080p":
        s += 30
        pros.append("1080p (universal Direct Play)")
    elif r.resolution == "2160p":
        s += 18
        cons.append("4K (Direct Plays only if the endpoint is truly 4K, else NAS transcode)")
    elif r.resolution == "720p":
        s += 10
        pros.append("720p")
    elif r.resolution:
        cons.append("SD (below 720p)")
    else:
        cons.append("resolution not stated (likely SD)")

    # HEVC: the Radarr/Sonarr "Direct Play (1080p)" profile scores it -10000
    # (decided 2026-07-28: the profile is the authority). The Apple TV plays it,
    # but any other client makes the NAS transcode. Sink it below every non-HEVC
    # option so which-vid never recommends a grab the profile would refuse.
    if HEVC_RE.search(raw):
        s -= 40
        cons.append("HEVC (Direct Play profile rejects it)")
    elif AV1_RE.search(raw):
        s -= 40
        cons.append("AV1 (Direct Play profile rejects it)")
    elif any(c in t for c in ("h264", "x264")):
        s += 9
        pros.append("H.264")

    if "webdl" in t:
        s += 15
        pros.append("WEB-DL")
    elif "webrip" in t:
        s += 4
        cons.append("WEBRip")
    elif "hdtv" in t:
        s -= 5
        cons.append("HDTV")

    # --- Audio tuned for the real chain: Apple TV 4K -> Sonos (Dolby-only).
    # The NAS direct-plays, so the constraint isn't NAS transcode anymore --
    # it's what survives the Apple TV -> Sonos hop. Dolby (DDP/EAC3/AC3, incl.
    # DDP-Atmos) passes; DTS/TrueHD/FLAC downmix or drop surround at the endpoint.
    if "atmos" in t and "truehd" not in t:
        s += 8
        pros.append("Atmos (DDP)")
    if "ddp" in t or "eac3" in t:
        s += 4
        pros.append("DDP/EAC3")
    elif "ac3" in t or any(x in t for x in ("dd5", "dd2", "dd71")):
        s += 3
        pros.append("AC3 (Dolby)")

    # Match on raw (delimited) title so "HDTS" (HD-Telesync) isn't read as DTS.
    if re.search(r"\bdts|\btruehd\b|\bflac\b", raw):
        s -= 8
        cons.append("DTS/TrueHD (Sonos endpoint won't pass cleanly)")

    if "aac" in t:
        s -= 2
        cons.append("AAC (no Dolby surround for Sonos)")

    # A 2.0 track costs the surround field outright, which is the whole point of
    # feeding a Sonos setup. Weighted heavier than the AAC penalty because a good
    # codec carrying only two channels is still only two channels.
    if STEREO_RE.search(raw):
        s -= 10
        cons.append("2.0 stereo (no surround for Sonos)")

    # Language. The fallback chain is where this bites: when every clean English
    # post is incomplete, the next candidate down is often a dub, and nothing
    # else in this scorer would notice.
    # A foreign tag alongside an English one is dual audio, not a dub: English is
    # present, the risk is only which track plays by default. A foreign tag with
    # no English anywhere is the real trap -- the release has no track you can use.
    name_part, tag_part = split_release(r.title)
    if language_tags(tag_part):
        if ENG_RE.search(tag_part):
            s -= 5
            cons.append("dual audio (wrong default-track risk)")
        else:
            s -= 12
            cons.append("non-original language (dub)")

    m = DUB_STUDIO_RE.search(r.title)
    if m:
        name, lang = DUB_STUDIOS[m.group(1).lower()]
        s -= 6
        cons.append(f"{name} is a {lang} dub studio (check the audio language after import)")

    # Standalone, a release name gives no way to tell a foreign retitle from the
    # film you actually wanted -- "L'artista della truffa" looks like a perfectly
    # good WEB-DL. Only checkable when the caller says what it is searching for.
    if expect and (ew := words(expect)) and not (ew & words(name_part)):
        s -= 25
        cons.append("title mismatch (likely a foreign-language release)")

    # Apple TV 4K direct-plays 10-bit HEVC, so no 10-bit penalty anymore.

    if any(m in t for m in ("multi", "dual", "itaeng")):
        s -= 3
        cons.append("multi-audio (wrong-track risk)")

    # Legacy video codecs the Apple TV cannot hardware-decode (the VC-1/MPEG-2 trap).
    # Word-boundary match so "VC-1" is caught but "HEVC" / "hevc10bit" is not.
    if re.search(r"\bvc-?1\b|\bmpeg-?2\b|\bxvid\b|\bdivx\b", raw):
        s -= 12
        cons.append("legacy video codec (Apple TV can't decode)")

    # An upscale (AI or otherwise) of an SD source labelled 1080p: bigger file,
    # invented detail, and it outranks an honest SD release on resolution alone.
    if re.search(r"\bupscal", raw):
        s -= 20
        cons.append("upscale (no real detail added)")

    if "sdr" in t:
        pros.append("SDR (no HDR remap)")

    if r.resolution == "2160p":
        if 0 < r.size_gb < 8:
            s -= 5
            cons.append("low 4K bitrate")
        elif r.size_gb > 20:
            s -= 3
            cons.append("very large")
    elif r.resolution == "1080p":
        # A 1080p TV episode is commonly 0.5-1.5 GiB; the 2.5 GiB floor is a
        # feature-length one and flagged every episode.
        floor = 0.4 if EP_RE.search(raw) else 2.5
        if 0 < r.size_gb < floor:
            s -= 2
            cons.append("small 1080p")

    r.score = s
    r.pros = pros
    r.cons = cons
    return r


def read_input() -> str:
    if not sys.stdin.isatty():
        return sys.stdin.read()
    try:
        out = subprocess.run(
            ["pbpaste"], capture_output=True, text=True, timeout=2, check=False
        )
        if out.stdout.strip():
            print("(read from clipboard)\n")
            return out.stdout
    except FileNotFoundError:
        pass
    print("Paste the release listing, then Ctrl+D:\n")
    return sys.stdin.read()


def parse_args(argv: list) -> str:
    """--title "The Movie" / --title=... -- the film you are actually searching
    for, so a foreign retitle can be caught."""
    for i, a in enumerate(argv):
        if a == "--title" and i + 1 < len(argv):
            return argv[i + 1]
        if a.startswith("--title="):
            return a.split("=", 1)[1]
    return ""


def main() -> None:
    expect = parse_args(sys.argv[1:])
    print(f"Profile: {PROFILE_NAME}")
    if expect:
        print(f"Expecting: {expect}")
    text = read_input()
    releases = [score(r, expect) for r in parse(text)]
    if not releases:
        print("No releases detected.")
        return
    releases.sort(key=lambda r: -r.score)

    print(f"Parsed {len(releases)} releases. Ranked best -> worst for Direct Play.\n")
    print("=" * 78)
    print("TOP PICKS")
    print("=" * 78)
    for r in releases[:5]:
        size = f"{r.size_gb:.1f} GiB" if r.size_gb else "size?"
        print(f"\n  [{r.score:>3}] {r.title}")
        print(f"        {r.resolution} - {size}")
        if r.pros:
            print(f"        + {', '.join(r.pros)}")
        if r.cons:
            print(f"        - {', '.join(r.cons)}")

    if len(releases) > 8:
        print("\n" + "-" * 78)
        print("AVOID")
        print("-" * 78)
        for r in releases[-3:]:
            print(f"  [{r.score:>3}] {r.title}")
            if r.cons:
                print(f"        - {', '.join(r.cons)}")


if __name__ == "__main__":
    main()
