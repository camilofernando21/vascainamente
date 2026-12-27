import importlib.util
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
spec = importlib.util.spec_from_file_location("fetch_news", Path(__file__).parent / "fetch-news.py")
fn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fn)


class RssSources(unittest.TestCase):
    def test_full_text_keeps_the_credit_and_drops_the_footer(self):
        entry = {"content": [{"value": "<p>Segundo Ven&ecirc; Casagrande, o Vasco negocia.</p>"
                                       "<p>O post Vasco negocia apareceu primeiro em X.</p>"}]}
        self.assertEqual(fn.full_text(entry), "Segundo Venê Casagrande, o Vasco negocia.")

    def test_old_or_undated_entries_are_left_out(self):
        since = "2026-12-27T15:00:00-03:00"
        at = lambda h: {"published_parsed": time.strptime(f"2026-12-27 {h}:00", "%Y-%m-%d %H:%M")}  # UTC
        self.assertTrue(fn.published_before(at(17), since))
        self.assertFalse(fn.published_before(at(19), since))
        self.assertTrue(fn.published_before({}, since))

    def photo(self, caption):
        page = ('<meta property="og:image" content="https://x.com/f.jpg">'
                f'<script>"Foto: Outro/Vasco"</script><figcaption>{caption}</figcaption><p>O Vasco.</p>')
        original, fn.fetch_page = fn.fetch_page, lambda url: page
        try:
            return fn.club_photo("https://x.com/materia")
        finally:
            fn.fetch_page = original

    def test_only_photos_credited_to_the_club_are_used(self):
        self.assertEqual(self.photo("Foto: Matheus Lima/Vasco"), ("https://x.com/f.jpg", "Matheus Lima/Vasco"))
        for caption in ("Foto: Wagner Meier/Getty Images", "Foto: Reprodução/ Vasco TV", "Foto: Divulgação/Internacional",
                        "sem crédito"):
            self.assertEqual(self.photo(caption), ("", ""), caption)

    def test_x_photos_only_from_the_official_profile(self):
        self.assertEqual(fn.photo_for({"from_x": True, "official": True, "image": "u"}), ("u", ""))
        self.assertEqual(fn.photo_for({"from_x": True, "image": "u"}), ("", ""))


if __name__ == "__main__":
    unittest.main()
