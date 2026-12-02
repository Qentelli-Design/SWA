import sys
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from navigation import SECTIONS


class NavigationTests(unittest.TestCase):
    def test_every_section_uses_the_shared_heading(self):
        app = AppTest.from_string("""
import sys
from pathlib import Path
import streamlit as st
sys.path.insert(0, str(Path.cwd() / "src"))
from navigation import render_section_header
render_section_header(st.session_state.get("dashboard_section") or "Project Delivery Status")
""").run()
        for section in SECTIONS:
            with self.subTest(section=section):
                app.session_state["dashboard_section"] = section
                app.run()
                self.assertFalse(app.exception)
                self.assertEqual(app.title[0].value, section)
                section_key = section.casefold().replace(" ", "-")
                self.assertTrue(app.get("flex_container")[0].proto.id.endswith(f"-section-heading-{section_key}"))
                self.assertEqual(app.button[0].label, "Home")
                self.assertEqual(app.button[0].key, "return-home")
                self.assertEqual(app.button[0].proto.type, "primary")
        app.session_state["dashboard_section"] = "Project Delivery Status"
        app.session_state["project_delivery_view"] = "Active Releases"
        app.run()
        self.assertEqual([button.label for button in app.button], ["Home"])
        self.assertEqual(app.button[0].proto.type, "primary")
        self.assertEqual(app.session_state["dashboard_section"], "Project Delivery Status")
        self.assertEqual(app.session_state["project_delivery_view"], "Active Releases")
        app.button[0].click().run()
        self.assertIsNone(app.session_state["dashboard_section"])
        self.assertIsNone(app.session_state.get("project_delivery_view"))

    def test_home_has_no_releases_section(self):
        app = AppTest.from_string("""
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "src"))
from navigation import render_landing
render_landing()
""").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.title[0].value, "SWA Engagement - QMO")
        self.assertTrue(app.get("flex_container")[0].proto.id.endswith("-section-heading-home"))
        self.assertFalse(any(button.label == "Home" for button in app.button))
        logos = [item.value for item in app.markdown if '<img class="brand-logo"' in item.value]
        self.assertEqual(len(logos), 2)
        self.assertEqual([button.label for button in app.button], list(SECTIONS))
        self.assertNotIn("Releases/Milestones", SECTIONS)
        self.assertNotIn("Risks", SECTIONS)
        self.assertIn("Project Delivery Status", [button.label for button in app.button])

if __name__ == "__main__":
    unittest.main()
