import json
import os
import tempfile
import unittest

from vto.core import geometry as g
from vto.core import naming
from vto.core.reference import Reference
from vto.hardware import discovery
from vto.system import network


class TestFoul(unittest.TestCase):
    def _ref(self):
        r = Reference()
        r.set_point(1, (0, 100))
        r.set_point(2, (640, 100))
        r.set_point(3, (10, 0))    # board side is y < 100
        r.set_point(4, (630, 0))
        return r

    def test_sand_side_is_foul(self):
        r = self._ref()
        self.assertTrue(r.is_foul((300, 101)))
        self.assertTrue(r.is_foul((300, 180)))

    def test_board_side_and_line_not_foul(self):
        r = self._ref()
        self.assertFalse(r.is_foul((300, 50)))
        self.assertFalse(r.is_foul((300, 100)))

    def test_incomplete_reference_never_foul(self):
        r = Reference()
        r.set_point(1, (0, 100))
        r.set_point(2, (640, 100))
        self.assertFalse(r.is_foul((300, 180)))

    def test_is_beyond_line(self):
        line = g.line_through((0, 0), (10, 0))
        self.assertTrue(g.is_beyond_line(line, (5, -3), (5, 4)))
        self.assertFalse(g.is_beyond_line(line, (5, 2), (5, 4)))


class TestPhotoNaming(unittest.TestCase):
    def test_next_photo_path_increments(self):
        d = tempfile.mkdtemp()
        p1 = naming.next_photo_path(d, "VTO_sprong_003")
        self.assertEqual(os.path.basename(p1), "VTO_sprong_003_foto_01.png")
        open(p1, "w").close()
        p2 = naming.next_photo_path(d, "VTO_sprong_003")
        self.assertEqual(os.path.basename(p2), "VTO_sprong_003_foto_02.png")

    def test_missing_folder_starts_at_one(self):
        p = naming.next_photo_path("/nonexistent/x", "live")
        self.assertTrue(p.endswith("live_foto_01.png"))


class TestNdiConfig(unittest.TestCase):
    def test_build_config(self):
        self.assertEqual(network.build_ndi_config("192.168.1.5"),
                         {"ndi": {"adapters": {"allowed": ["192.168.1.5"]}}})
        self.assertEqual(network.build_ndi_config(""), {"ndi": {}})

    def test_apply_auto_writes_file_and_env(self):
        d = tempfile.mkdtemp()
        ip = network.apply_ndi_adapter(d, "")
        self.assertEqual(ip, "")
        path = os.path.join(d, "ndi", network.NDI_CONFIG_NAME)
        with open(path) as fh:
            self.assertEqual(json.load(fh), {"ndi": {}})
        self.assertEqual(os.environ["NDI_CONFIG_DIR"], os.path.join(d, "ndi"))

    def test_unknown_adapter_falls_back_to_auto(self):
        d = tempfile.mkdtemp()
        self.assertEqual(network.apply_ndi_adapter(d, "does-not-exist0"), "")


class TestDiscoveryParsing(unittest.TestCase):
    def test_visca_reply(self):
        data = b"\x02MAC:00-11-22-33-44-55\xffINFO:x\xffMODEL:ZC-1\xffIPADR:192.168.1.50\xffNAME:ZowieCam1\xff\x03"
        item = discovery.parse_visca_reply(data, "192.168.1.50")
        self.assertEqual(item, {"ip": "192.168.1.50", "name": "ZowieCam1", "via": "VISCA"})

    def test_visca_own_request_ignored(self):
        self.assertIsNone(discovery.parse_visca_reply(discovery.VISCA_ENQ, "1.2.3.4"))

    def test_ws_discovery(self):
        xml = ("<s:Envelope><s:Body><d:ProbeMatches><d:ProbeMatch>"
               "<d:Scopes>onvif://www.onvif.org/hardware/ZC onvif://www.onvif.org/name/Zowie%20Cam</d:Scopes>"
               "<d:XAddrs>http://192.168.1.60/onvif/device_service</d:XAddrs>"
               "</d:ProbeMatch></d:ProbeMatches></s:Body></s:Envelope>")
        item = discovery.parse_ws_discovery(xml, "192.168.1.99")
        self.assertEqual(item, {"ip": "192.168.1.60", "name": "Zowie Cam", "via": "ONVIF"})

    def test_ws_non_match_ignored(self):
        self.assertIsNone(discovery.parse_ws_discovery("<Probe/>", "1.2.3.4"))


if __name__ == "__main__":
    unittest.main()
