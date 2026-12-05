# which-vid

Paste a release listing (NZB/torrent search results from Sonarr, Radarr, Prowlarr, etc.) and get the best picks ranked for your specific Plex setup.

Default profile: **Plex on a Synology NAS → Apple TV 4K → Sonos**. The scorer favors releases that play end-to-end without anything having to transcode or downmix.

## Why

The NAS (an Atom C2538) has **no hardware transcode** — it can only *stream* a file, never re-encode it in real time. So the golden rule is: whatever you download must **Direct Play** on the endpoint, or it stutters. Three constraints follow:

- **Resolution → 1080p is the sweet spot.** 1080p H.264 Direct-Plays on *every* client — the Apple TV, a phone, a browser, a remote stream, even an Apple TV whose output is set to 1080p. **4K only Direct-Plays when the entire endpoint is truly 4K;** the moment it isn't (1080p TV/output, a non-4K client, a bandwidth-capped remote session), Plex asks the transcode-less NAS to shrink 4K→1080p and it can't keep up. So the scorer now **prefers 1080p over 4K**.
- **Audio → Sonos:** Sonos decodes Dolby (Dolby Digital / DD+ / DDP-Atmos), but **DTS, DTS-HD MA, TrueHD, and FLAC don't pass cleanly** through the Apple TV → Sonos hop — they downmix or drop surround. Prefer DDP/EAC3/AC3.
- **Legacy video codecs:** the Apple TV can't hardware-decode **VC-1 or MPEG-2** (common on old BluRay/broadcast rips), which forces a heavy transcode or fails outright.

This tool reads the release names, scores each candidate against those realities, and surfaces the few that will Just Work.

## Install

No dependencies — just stdlib Python 3.10+.

```bash
git clone git@github.com:michaeldtimpe/which-vid.git
cd which-vid
chmod +x which_vid.py
```

## Usage

```bash
# Auto-read from macOS clipboard
python3 which_vid.py

# Pipe from clipboard explicitly
pbpaste | python3 which_vid.py

# From a file
python3 which_vid.py < listing.txt

# Say which film you are searching for, so a foreign retitle can't win
python3 which_vid.py --title "I Love You Phillip Morris"
```

`--title` is worth using on older or well-travelled catalogue titles. Scoring a
release name on its own cannot tell a foreign-language edition from the film you
wanted — `L'artista.della.truffa.2010.1080p.WEB-DL.DD+.2.0.H.264` is a
structurally excellent WEB-DL, and without `--title` it outranks every genuine
English release of *I Love You Phillip Morris*. This is the same failure mode as
the Quebec-French dub that once imported cleanly: a bad grab is rarely the first
choice, it's the last one after the good options die.

Paste the multi-line search output from your indexer UI. The script extracts release titles, infers resolution/codec/source/audio/size from the names, dedupes cross-indexer duplicates, scores each release, and prints a ranked **Top Picks** list plus an **Avoid** list.

## Example

Input (abridged; the FLUX line is illustrative):

```
nzb    44 days
Train.Dreams.2025.2160p.NF.WEB-DL.DDP5.1.Atmos.H.265-XEBEC-AsRequested
NZBgeek        11.9 GiB        English    WEBDL-2160p
nzb    51 days
Train.Dreams.2025.1080p.NF.WEB-DL.DDP5.1.Atmos.H.264-FLUX
NZBgeek        6.2 GiB        English    WEBDL-1080p
nzb    178 days
Train.Dreams.2025.1080p.10bit.WEBRip.6CH.X265.HEVC-PSA
NzbPlanet        1.7 GiB        English    WEBRip-1080p
```

Output:

```
TOP PICKS
  [ 66] Train.Dreams.2025.1080p.NF.WEB-DL.DDP5.1.Atmos.H.264-FLUX
        1080p - 6.2 GiB
        + 1080p (universal Direct Play), H.264, WEB-DL, Atmos (DDP), DDP/EAC3

  [  5] Train.Dreams.2025.2160p.NF.WEB-DL.DDP5.1.Atmos.H.265-XEBEC-AsRequested
        2160p - 11.9 GiB
        + WEB-DL, Atmos (DDP), DDP/EAC3
        - 4K (Direct Plays only if the endpoint is truly 4K, else NAS transcode), HEVC (Direct Play profile rejects it)

  [ -8] Train.Dreams.2025.1080p.10bit.WEBRip.6CH.X265.HEVC-PSA
        1080p - 1.7 GiB
        + 1080p (universal Direct Play)
        - HEVC (Direct Play profile rejects it), WEBRip, small 1080p
```

## Scoring

| Signal | Effect |
| --- | --- |
| 1080p / 2160p / 720p | +30 / +18 / +10 (1080p preferred — universal Direct Play; 4K flagged as endpoint-dependent) |
| Below 720p (480p, 405p, 576p) or no resolution stated | 0, flagged as SD |
| HEVC (H.265/x265) | −40 (the Radarr/Sonarr Direct Play profile scores it −10000; the profile is the authority) |
| AV1 | −40 (same profile rule as HEVC, and the NAS has no hardware transcode to fall back on) |
| H.264 / x264 | +9 |
| WEB-DL source | +15 |
| WEBRip source | +4 |
| HDTV source | −5 |
| Atmos audio (in DDP/EAC3) | +8 |
| DDP / EAC3 audio | +4 |
| AC3 / Dolby Digital audio | +3 |
| DTS / DTS-HD / TrueHD / FLAC | −8 (won't pass Apple TV → Sonos cleanly) |
| AAC audio | −2 (no Dolby surround for Sonos) |
| 2.0 stereo audio | −10 (surround is gone for good, whatever the codec) |
| Dub tag (TRUEFRENCH / ITA / LATINO / CASTELLANO / RUS / UKR / PL / Lektor / Hindi…) | −12 (NORDiC/SKST exempt — they keep original audio). On TV episodes the tag can sit between SxxEyy and the resolution (`S02E01.FRENCH.720p`); there only an all-caps tag or an unambiguous word like `Dubbed` counts, so an episode title such as `Italian.for.Beginners` doesn't |
| Dub-studio release group (LostFilm, NewStudio, HDRezka, Jaskier, AlexFilm, BaibaKo, ColdFilm, IdeaFilm) | −6 and a check-the-audio warning: no language tag, but a foreign voice-over is common. Not proof (The IT Crowd LostFilm WEBRips were English-only), so lighter than a tagged dub. Extend `DUB_STUDIOS` as new ones turn up |
| Title mismatch vs `--title` | −25 (foreign retitle, e.g. *L'artista della truffa*) |
| Legacy video (VC-1 / MPEG-2 / XviD / DivX) | −12 (Apple TV can't hardware-decode) |
| Multi-audio (MULTI/DUAL/iTA-ENG) | −3 (wrong default track risk) |
| SDR tag | label only (no HDR tone-mapping required) |
| 2160p under 8 GiB | −5 (low bitrate) |
| 2160p over 20 GiB | −3 (very large) |
| 1080p under 2.5 GiB (a single TV episode: under 0.4 GiB) | −2 (small) |
| Upscale (`AI.Upscale`, `Upscaled`) | −20 (an SD source relabelled 1080p) |

## Tests

```bash
python3 -m unittest -v test_which_vid
```

## Tuning the profile

Open `which_vid.py` and edit the `score()` function. Each heuristic is a few lines — adjust weights, add codecs, or comment out checks that don't apply to your client.

If you have a different setup (Nvidia Shield, beefy NAS that transcodes happily, an old Roku that hates HEVC), the weights to flip are:

- **Strong NAS, weak client**: penalize HEVC, reward H.264.
- **Weak NAS, strong client**: keep defaults — Direct Play matters most.
- **HDR-capable client**: remove the SDR pro, and consider rewarding `DV` / `HDR10` / `HDR10+` tokens.

## Limitations

- Heuristic-only: scoring is based on the release *name*, not file inspection. A mislabeled release will be misranked.
- macOS-first: clipboard auto-read uses `pbpaste`. On Linux/Windows, pipe input via stdin.
- Format-tolerant but not format-agnostic: parsing assumes dot-separated release names. A name with a resolution tag is always read; one without (common on SD and streaming TV releases) is read only when it is a single token with a source or codec marker (WEB-DL, DVDRip, x264, XviD…). Works with Sonarr/Radarr/Prowlarr interactive search output and most indexer dumps.
- A dub with no year, episode number or resolution in its name (`Show.Staffel3.German.DL.DVDR`) has no tag section to scan, so it isn't caught.

## License

Personal-use script. Do whatever.
