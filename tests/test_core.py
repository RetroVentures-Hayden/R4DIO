import unittest

from r4dio.core import (
    Channel,
    build_sdr_commands,
    build_stream_command,
    dedupe_channels,
    filter_channels,
    haversine_km,
    parse_coords,
    parse_frequency_mhz,
)
from r4dio.player import plan_playback
from r4dio.sources import common_channels


class TestDistance(unittest.TestCase):
    def test_same_point_zero(self):
        self.assertAlmostEqual(haversine_km(35.7, -81.7, 35.7, -81.7), 0.0, places=6)

    def test_known_distance(self):
        # Morganton NC -> Hickory NC is roughly 27 km.
        d = haversine_km(35.7454, -81.6848, 35.7345, -81.3798)
        self.assertTrue(24 < d < 30, d)

    def test_antipodal(self):
        d = haversine_km(0, 0, 0, 180)
        self.assertTrue(19900 < d < 20100, d)


class TestParsing(unittest.TestCase):
    def test_coords(self):
        self.assertEqual(parse_coords("35.7454, -81.6848"), (35.7454, -81.6848))
        self.assertEqual(parse_coords("35.7 -81.7"), (35.7, -81.7))
        self.assertIsNone(parse_coords("Morganton"))
        self.assertIsNone(parse_coords("999, 999"))

    def test_frequency(self):
        self.assertEqual(parse_frequency_mhz("122.700"), 122.7)
        self.assertEqual(parse_frequency_mhz("122.7 MHz"), 122.7)
        self.assertEqual(parse_frequency_mhz("162400 kHz"), 162.4)
        self.assertEqual(parse_frequency_mhz("146520000 Hz"), 146.52)
        self.assertIsNone(parse_frequency_mhz(""))
        self.assertIsNone(parse_frequency_mhz("abc"))
        self.assertIsNone(parse_frequency_mhz("-5"))


class TestFiltering(unittest.TestCase):
    def setUp(self):
        self.channels = [
            Channel("Tower", "aviation", "AM", 118.1, distance_km=10),
            Channel("CTAF", "aviation", "AM", 122.8, distance_km=200),
            Channel("Rock FM", "music", "FM", stream_url="http://x", distance_km=5),
            Channel("NOAA", "emergency", "FM", 162.4),
        ]

    def test_band_filter(self):
        self.assertEqual(len(filter_channels(self.channels, band="AM")), 2)
        self.assertEqual(len(filter_channels(self.channels, band="fm")), 2)

    def test_distance_filter_keeps_unknown(self):
        out = filter_channels(self.channels, max_distance_km=50)
        names = {c.name for c in out}
        self.assertNotIn("CTAF", names)
        self.assertIn("NOAA", names)  # no distance = common channel, kept

    def test_dedupe(self):
        dup = self.channels + [Channel("Tower", "aviation", "AM", 118.1, distance_km=10)]
        self.assertEqual(len(dedupe_channels(dup)), 4)


class TestCommands(unittest.TestCase):
    def test_sdr_am_aviation(self):
        rtl, player = build_sdr_commands(122.7, "AM")
        self.assertEqual(rtl[:3], ["rtl_fm", "-f", "122.700000M"])
        self.assertIn("am", rtl)
        self.assertIn("12000", player)

    def test_sdr_wbfm_broadcast(self):
        rtl, player = build_sdr_commands(98.5, "FM")
        self.assertIn("wbfm", rtl)
        self.assertIn("48000", player)

    def test_sdr_narrowband_fm(self):
        rtl, _ = build_sdr_commands(162.4, "FM")
        self.assertIn("fm", rtl)
        self.assertNotIn("wbfm", rtl)

    def test_sdr_gain_ppm(self):
        rtl, _ = build_sdr_commands(121.5, "AM", gain="40", ppm=12)
        self.assertIn("40", rtl)
        self.assertIn("12", rtl)

    def test_stream_command(self):
        self.assertEqual(build_stream_command("http://x", "mpv")[0], "mpv")
        self.assertEqual(build_stream_command("http://x", "ffplay")[0], "ffplay")


class TestPlaybackPlan(unittest.TestCase):
    def test_encrypted_never_plays(self):
        ch = Channel("Secret", "emergency", "FM", 851.0, encrypted=True,
                     stream_url="http://x")
        plan = plan_playback(ch)
        self.assertEqual(plan.kind, "unavailable")
        self.assertIn("Encrypted", plan.note)

    def test_common_channels_bands(self):
        am = common_channels("AM")
        fm = common_channels("FM")
        self.assertTrue(all(c.mode == "AM" for c in am))
        self.assertTrue(any(c.freq_mhz == 121.5 for c in am))
        self.assertTrue(any(c.freq_mhz == 162.4 for c in fm))
        self.assertTrue(any(c.encrypted for c in fm))  # locked info row


if __name__ == "__main__":
    unittest.main()
