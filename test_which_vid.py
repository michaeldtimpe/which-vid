"""Regression tests for which_vid. Run: python3 -m unittest -v test_which_vid

Fixtures are real release names from a 2026-12-03 NZBgeek/NZBPlanet search for
The IT Crowd, where the scorer ranked an HEVC encode and an AI upscale first and
missed a French dub.
"""

import unittest

import which_vid as wv


def scored(title: str, size: float = 0.0, expect: str = "") -> wv.Release:
    rels = wv.parse(f"{title}\nindexer {size} GiB\n")
    assert len(rels) == 1, f"parse() found {len(rels)} releases in {title!r}"
    return wv.score(rels[0], expect)


class TestTvDub(unittest.TestCase):
    def test_dub_before_resolution_in_episode_title(self):
        r = scored("The.IT.Crowd.S02E01.FRENCH.720p.WEB-DL.AAC.H.264-Cireme", 0.5)
        self.assertIn("non-original language (dub)", r.cons)

    def test_episode_name_is_not_scanned_for_language(self):
        # "Italian" here is the episode title, not an audio tag.
        r = scored("The.IT.Crowd.S04E04.Italian.for.Beginners.1080p.WEB.h264-TheWretched", 0.58)
        self.assertNotIn("non-original language (dub)", r.cons)

    def test_movie_year_split_unchanged(self):
        r = scored("The.Italian.Job.2003.1080p.WEB-DL.DDP5.1.H.264-NTb", 6.0)
        self.assertNotIn("non-original language (dub)", r.cons)


class TestUnlabelledResolution(unittest.TestCase):
    def test_405p_is_parsed(self):
        r = scored("The.IT.Crowd.S01E01.Yesterdays.Jam.405p.AMZN.WEB-DL.DDP2.0.H.264-redd", 0.38)
        self.assertEqual(r.resolution, "405p")
        self.assertIn("SD (below 720p)", r.cons)

    def test_no_resolution_is_parsed_as_unknown(self):
        r = scored("The.IT.Crowd.S01E01.Yesterdays.Jam.NF.WEB-DL.DDP2.0.x264-Mr.Lahey", 0.24)
        self.assertEqual(r.resolution, "")
        self.assertIn("resolution not stated (likely SD)", r.cons)

    def test_prose_and_size_lines_are_not_titles(self):
        text = "nzb    44 days\nNZBgeek        11.9 GiB        English    WEBDL-2160p\n"
        self.assertEqual(wv.parse(text), [])

    def test_sd_ranks_below_real_1080p(self):
        sd = scored("The.IT.Crowd.S01E01.Yesterdays.Jam.NF.WEB-DL.DDP2.0.x264-Mr.Lahey", 0.24)
        hd = scored("The.IT.Crowd.S01E01.1080p.WEB.h264-TheWretched", 0.56)
        self.assertGreater(hd.score, sd.score)


class TestEpisodeSize(unittest.TestCase):
    def test_normal_episode_is_not_small(self):
        r = scored("The.IT.Crowd.S01E01.1080p.WEB.h264-TheWretched", 0.56)
        self.assertNotIn("small 1080p", r.cons)

    def test_starved_episode_is_small(self):
        r = scored("The.IT.Crowd.S03E06.1080p.WEB.h264-Starved", 0.2)
        self.assertIn("small 1080p", r.cons)

    def test_movie_threshold_unchanged(self):
        r = scored("Some.Film.2020.1080p.WEB-DL.DDP5.1.H.264-NTb", 2.0)
        self.assertIn("small 1080p", r.cons)


class TestUpscale(unittest.TestCase):
    def test_ai_upscale_penalised_below_native_web(self):
        up = scored("The.IT.Crowd.S01E01.Yesterdays.Jam.1080p.DvDrip.AI.Upscale.x264-Cyan", 1.22)
        web = scored("The.IT.Crowd.S01E01.1080p.WEB.h264-TheWretched", 0.56)
        self.assertIn("upscale (no real detail added)", up.cons)
        self.assertGreater(web.score, up.score)


class TestHevcPolicy(unittest.TestCase):
    """Radarr/Sonarr profile 7 scores HEVC -10000; the profile is the authority."""

    def test_hevc_ranks_below_h264_at_same_tier(self):
        hevc = scored("Film.2020.1080p.WEB-DL.DDP5.1.H.265-NTb", 4.0)
        avc = scored("Film.2020.1080p.WEB-DL.DDP5.1.H.264-NTb", 5.0)
        self.assertGreater(avc.score, hevc.score)
        self.assertNotIn("HEVC", hevc.pros)

    def test_hevc_ranks_below_720p_h264(self):
        hevc = scored("The.IT.Crowd.S01E01.1080p.HEVC.x265-MeGusta", 0.24)
        avc = scored("The.IT.Crowd.S01E01.720p.WEB-DL.AAC.H.264-Cireme", 0.49)
        self.assertGreater(avc.score, hevc.score)

    def test_hevc_not_matched_inside_words(self):
        r = scored("Film.2020.1080p.WEB-DL.DDP5.1.H.264-hevcFan", 5.0)
        self.assertNotIn("HEVC (Direct Play profile rejects it)", r.cons)


class TestAv1Policy(unittest.TestCase):
    """Profile 7 scores AV1 -10000 like HEVC, and the NAS can't transcode it in hardware.
    Fixture: the only 1080p Dolby result for The End of the Tour (2026-12-05) ranked first."""

    AV1 = "The.End.of.the.Tour.2015.1080p.NF.WEB-DL.DDP5.1.AV1-Saon"

    def test_av1_flagged(self):
        self.assertIn("AV1 (Direct Play profile rejects it)", scored(self.AV1, 3.9).cons)

    def test_av1_ranks_below_720p_h264(self):
        avc = scored("The.End.of.the.Tour.2015.720p.WEB-DL.DD5.1.H264-RARBG", 3.7)
        self.assertGreater(avc.score, scored(self.AV1, 3.9).score)

    def test_av1_not_matched_inside_words(self):
        r = scored("Film.2020.1080p.WEB-DL.DDP5.1.H.264-SAV1OR", 5.0)
        self.assertNotIn("AV1 (Direct Play profile rejects it)", r.cons)


class TestLanguageCoverage(unittest.TestCase):
    def test_russian_tag_is_a_dub(self):
        r = scored("Some.Film.2019.1080p.WEB-DL.RUS.DDP5.1.H.264-Group", 5.0)
        self.assertIn("non-original language (dub)", r.cons)

    def test_russian_plus_english_is_dual_audio(self):
        r = scored("Some.Film.2019.1080p.WEB-DL.Rus.Eng.DDP5.1.H.264-Group", 5.0)
        self.assertIn("dual audio (wrong default-track risk)", r.cons)

    def test_polish_lektor_in_episode_region(self):
        r = scored("Show.S01E01.Lektor.PL.1080p.WEB-DL.H.264-Group", 1.0)
        self.assertIn("non-original language (dub)", r.cons)


class TestDubStudioGroups(unittest.TestCase):
    """Some release groups are dubbing studios: no language tag, foreign voice-over
    is common. The IT Crowd LostFilm files checked 2026-12-03 were English-only,
    so this is a check-the-audio warning, not the full dub penalty."""

    LOSTFILM = "The.IT.Crowd.S01E02.Calamity.Jen.1080p.Webrip.AAC.2.0.h.264-Lostfilm"

    def test_lostfilm_flagged(self):
        r = scored(self.LOSTFILM, 1.18)
        self.assertTrue(any(c.startswith("LostFilm is a Russian dub studio") for c in r.cons), r.cons)
        self.assertNotIn("non-original language (dub)", r.cons)

    def test_lostfilm_tv_spelling(self):
        r = scored("Show.S01E01.1080p.WEBRip.LostFilm.TV.AAC.H.264", 1.0)
        self.assertTrue(any(c.startswith("LostFilm") for c in r.cons), r.cons)

    def test_warning_costs_less_than_a_tagged_dub(self):
        warned = scored(self.LOSTFILM, 1.18)
        clean = scored("The.IT.Crowd.S01E02.Calamity.Jen.1080p.Webrip.AAC.2.0.h.264-Other", 1.18)
        dub = scored("The.IT.Crowd.S01E02.Calamity.Jen.RUS.1080p.Webrip.AAC.2.0.h.264-Other", 1.18)
        self.assertGreater(clean.score, warned.score)
        self.assertGreater(warned.score, dub.score)

    def test_group_name_inside_a_word_is_not_matched(self):
        r = scored("Coldfilmmakers.2020.1080p.WEB-DL.DDP5.1.H.264-NTb", 5.0)
        self.assertFalse(any("dub studio" in c for c in r.cons), r.cons)


if __name__ == "__main__":
    unittest.main()
