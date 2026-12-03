import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from team_data import (
    LEADERSHIP_ROOT, PORTFOLIO_GROUPS, build_team_metrics, email_display_name,
    get_leadership_hierarchy, get_portfolio_members, get_portfolio_team,
    get_products, get_sub_products, load_data,
)


class DisplayNameTests(unittest.TestCase):
    def test_concourse_summary_counts_use_excel_location_column(self):
        frame = pd.DataFrame([
            {
                "Portfolio": "Concourse", "Product": "Automation", "Resource Name": "Onsite",
                "XID": "1", "Location": "Onsite - US", "Role": "QA Engineer", "Lead": "Onsite Lead",
                "Vendor": "", "Reporting Manager": "",
            },
            {
                "Portfolio": "Concourse", "Product": "Automation", "Resource Name": "Offshore 1",
                "XID": "2", "Location": "Offshore - India", "Role": "QA Engineer",
                "Lead": "Offshore Lead",
                "Vendor": "", "Reporting Manager": "",
            },
            {
                "Portfolio": "Concourse", "Product": "Functional", "Resource Name": "Offshore 2",
                "XID": "3", "Location": "Offshore", "Role": "QA Engineer",
                "Lead": "Offshore Lead",
                "Vendor": "", "Reporting Manager": "",
            },
        ])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "resources.xlsx"
            frame.to_excel(path, sheet_name="Resource List", index=False)
            loaded = load_data(str(path))

        metrics = dict(build_team_metrics(get_portfolio_members(loaded, "Concourse")))
        self.assertEqual(metrics["Onsite"], 1)
        self.assertEqual(metrics["Offshore"], 2)
        self.assertEqual(metrics["Onsite leads"], 1)
        self.assertEqual(metrics["Offshore leads"], 1)

    def test_workbook_xid_loading_and_missing_column(self):
        frame = pd.DataFrame([{
            "Portfolio": "CCC", "Product": "Alpha", "Resource Name": "Test",
            "XID": " x123 ", "Location": "Onsite", "Role": "Engineer",
            "Vendor": "", "Reporting Manager": "",
        }, {
            "Portfolio": "CCC", "Product": "Alpha", "Resource Name": "Other",
            "XID": None, "Location": "Offshore", "Role": "Engineer",
            "Vendor": "", "Reporting Manager": "",
        }])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "resources.xlsx"
            frame.to_excel(path, sheet_name="Resource List", index=False)
            loaded = load_data(str(path))
            self.assertEqual(loaded["XID"].tolist(), ["x123", ""])
            self.assertEqual(loaded["Sub- Product"].tolist(), ["", ""])
            self.assertEqual(loaded["Lead"].tolist(), ["", ""])
            frame.drop(columns=["XID"]).to_excel(path, sheet_name="Resource List", index=False)
            with self.assertRaisesRegex(ValueError, "missing: XID"):
                load_data(str(path))

    def test_email_names_and_fallbacks(self):
        examples = [
            (" first.last@qentelli.com ", "First Last"),
            ("FIRST.MIDDLE.LAST@QENTELLI.COM", "First Middle Last"),
            ("firstname@qentelli.com", "Firstname"),
            ("", "Original Name"),
            ("first.last@example.com", "Original Name"),
            ("@qentelli.com", "Original Name"),
        ]
        for email, expected in examples:
            with self.subTest(email=email):
                self.assertEqual(email_display_name(email, "Original Name"), expected)

    def test_leadership_names_use_email_without_changing_reporting_links(self):
        governance = pd.DataFrame([
            ("Original Manager", LEADERSHIP_ROOT, "first.manager@qentelli.com", "x111"),
            ("Original Report", "Original Manager", "second.report@qentelli.com", ""),
        ], columns=["Resource Name", "Reporting Manager", "Qentelli Mail ID", "XID"])
        hierarchy = get_leadership_hierarchy(governance)
        self.assertEqual(hierarchy["name"], LEADERSHIP_ROOT)
        self.assertEqual(hierarchy["children"][0]["name"], "First Manager")
        self.assertEqual(hierarchy["children"][0]["children"][0]["name"], "Second Report")


class PortfolioGroupingTests(unittest.TestCase):
    def setUp(self):
        self.frame = pd.DataFrame(
            [
                ("CCC", "Shared", "Engineer"),
                (" concourse ", "Shared", "Engineer"),
                ("C360", "C360", "Engineer"),
                ("", "Unassigned", "Engineer"),
                ("CCC", "Governance", "Governance lead"),
                ("CCC", "", "Engineer"),
            ],
            columns=["Portfolio", "Product", "Role"],
        )

    def test_grouping_uses_each_resource_row(self):
        expected = [
            ["Shared"],
            ["Shared"],
            ["C360", "Unassigned"],
        ]
        for group, products in zip(PORTFOLIO_GROUPS, expected):
            with self.subTest(group=group):
                team = get_portfolio_team(self.frame, group)
                self.assertEqual(get_products(team), products)
                self.assertFalse(team["Role"].str.startswith("Governance").any())

    def test_unknown_group_is_rejected(self):
        with self.assertRaises(ValueError):
            get_portfolio_team(self.frame, "Unknown")

    def test_summary_metrics_use_selected_portfolio_including_governance(self):
        frame = pd.DataFrame(
            [
                ("CCC", "Engineer", "Onsite", False, "Onsite Lead"),
                ("CCC", "Engineer", "Onsite", True, "Onsite Lead"),
                ("CCC", "Governance lead", "Other", False, "Governance Lead"),
                ("Concourse", "Engineer", "Offshore", True, "Offshore Lead"),
                ("Other", "Engineer", "Offshore", False, ""),
            ],
            columns=["Portfolio", "Role", "Location Normalized", "Is Consultant", "Lead"],
        )
        expected = {
            "C&C": [("Total team", 3), ("Onsite", 2), ("Offshore", 0), ("Governance", 1),
                    ("Onsite leads", 1), ("Offshore leads", 0), ("Q Consultants", 1)],
            "Concourse": [("Total team", 1), ("Onsite", 0), ("Offshore", 1), ("Governance", 0),
                          ("Onsite leads", 0), ("Offshore leads", 1), ("Q Consultants", 1)],
            "C360 and Other Products": [("Total team", 1), ("Onsite", 0), ("Offshore", 1),
                                        ("Governance", 0), ("Onsite leads", 0),
                                        ("Offshore leads", 0), ("Q Consultants", 0)],
        }
        for group, metrics in expected.items():
            with self.subTest(group=group):
                self.assertEqual(
                    build_team_metrics(get_portfolio_members(frame, group)),
                    metrics,
                )
        self.assertEqual(build_team_metrics(frame)[0], ("Total team", 5))

    def test_sub_products_are_unique_sorted_and_scoped_to_product(self):
        frame = pd.DataFrame(
            [
                ("Automation", "CM Automation"),
                ("Automation", "ACA Automation"),
                ("Automation", "CM Automation"),
                ("Automation", "ARD Automation"),
                ("Functional", ""),
            ],
            columns=["Product", "Sub- Product"],
        )
        self.assertEqual(
            get_sub_products(frame, "Automation"),
            ["ACA Automation", "ARD Automation", "CM Automation"],
        )
        self.assertEqual(get_sub_products(frame, "Functional"), [])


APP_SCRIPT = """
import sys
from pathlib import Path
from unittest.mock import patch
import pandas as pd
sys.path.insert(0, str(Path.cwd() / "src"))
import team_structure

frame = pd.DataFrame([
    ("CCC", "Alpha", "", "CCC Person", "Engineer", "Onsite", "CCC Onsite Lead"),
    ("CCC", "Shared", "", "CCC Shared", "Engineer", "Offshore", "CCC Offshore Lead"),
    ("Concourse", "Automation", "ACA Automation", "Concourse Shared", "Engineer", "Onsite",
     "Concourse Onsite Lead"),
    ("Concourse", "Automation", "ARD Automation", "Concourse Person", "Engineer", "Offshore",
     "Concourse Offshore Lead"),
    ("Concourse", "Automation", "CM Automation", "Concourse Automation CM", "Engineer", "Offshore",
     "Concourse Offshore Lead"),
    ("Concourse", "Automation", "Fourth Automation", "Concourse Automation Fourth", "Engineer", "Offshore",
     "Concourse Offshore Lead"),
    ("Concourse", "Functional", "", "Concourse Functional", "Engineer", "Onsite",
     "Concourse Onsite Lead"),
    ("C360", "C360", "", "C360 Person", "Engineer", "Onsite", ""),
    ("Other", "Beta", "", "Other Person", "Engineer", "Offshore", ""),
], columns=["Portfolio", "Product", "Sub- Product", "Resource Name", "Role", "Location Normalized", "Lead"])
for column in ["Vendor", "Qentelli Designation", "Qentelli ID", "Qentelli Mail ID", "Qentelli DOJ", "XID",
               "Reporting Manager"]:
    frame[column] = ""
frame["Is Consultant"] = False
with patch.object(team_structure, "load_data", return_value=frame):
    team_structure.render_team_structure("unused")
"""


def rendered_markup(app):
    return "\n".join(
        item.value
        for elements in (app.markdown, app.html)
        for item in elements
    )


class PortfolioBrowserTests(unittest.TestCase):
    def setUp(self):
        self.app = AppTest.from_string(APP_SCRIPT).run()
        self.assertFalse(self.app.exception)

    def click(self, key):
        self.app.button(key=key).click().run()
        self.assertFalse(self.app.exception)

    def markdown_text(self):
        return rendered_markup(self.app)

    def test_products_expand_only_after_a_portfolio_is_selected(self):
        app = AppTest.from_string(APP_SCRIPT.replace('("CCC", "Alpha"', '("CCC", "RMT"')).run()
        self.assertFalse(app.exception)
        self.assertIn("**Portfolio**", rendered_markup(app))
        self.assertEqual(
            [app.button(key=f"team_sidebar_portfolio_{group}").label for group in PORTFOLIO_GROUPS],
            list(PORTFOLIO_GROUPS),
        )
        self.assertFalse(any(
            button.key.startswith("team_sidebar_product_")
            for button in app.button
        ))
        self.assertFalse(any(
            button.key.startswith("team_portfolio_")
            for button in app.button
        ))
        app.button(key="team_sidebar_portfolio_C&C").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(
            [button.label for button in app.button if button.key.startswith("team_sidebar_product_")],
            ["RMT", "Shared"],
        )
        self.assertTrue(all(
            app.button(key=f"team_sidebar_product_{product}").proto.type == "secondary"
            for product in ("RMT", "Shared")
        ))
        self.assertNotIn('<div class="selected-product-panel">', rendered_markup(app))
        app.button(key="team_sidebar_product_RMT").click().run()
        self.assertFalse(app.exception)
        self.assertIn('<div class="selected-product-panel">', rendered_markup(app))

    def test_product_team_xid_toggle_is_next_to_heading_and_not_leadership(self):
        script = APP_SCRIPT.replace(
            'frame["Is Consultant"] = False',
            '''frame["Is Consultant"] = False
frame["Lead"] = ""
frame.loc[0, "Lead"] = "Assigned Lead One"
frame.loc[1, "Lead"] = "Assigned Lead Two"
frame.loc[0, "Qentelli Mail ID"] = "jane.doe@qentelli.com"
frame.loc[0, "Role"] = "Lead Onsite"
frame.loc[0, "XID"] = "x123456"
frame.loc[1, "Qentelli Mail ID"] = "john.smith@qentelli.com"
frame.loc[1, "Vendor"] = "Rebadge"
frame.loc[2, "XID"] = "x789123"
governance = frame.iloc[0].copy()
governance["Resource Name"] = "Original Manager"
governance["Qentelli Mail ID"] = "first.manager@qentelli.com"
governance["Reporting Manager"] = "Siva Rao Kompella S V"
governance["Role"] = "Governance"
governance["XID"] = "x555555"
frame = pd.concat([frame, pd.DataFrame([governance])], ignore_index=True)
''',
        )
        app = AppTest.from_string(script).run()
        self.assertFalse(app.exception)
        app.button(key="team_sidebar_portfolio_C&C").click().run()
        app.button(key="team_sidebar_product_Alpha").click().run()
        self.assertFalse(app.exception)
        toggle = app.toggle(key="team_show_xid")
        self.assertEqual(toggle.label, "Show XID")
        self.assertTrue(toggle.value)
        markup = rendered_markup(app)
        self.assertIn('Jane Doe <span class="team-xid">(x123456)</span>', markup)
        self.assertIn("First Manager", markup)
        self.assertIn("Siva Rao Kompella S V", markup)
        self.assertNotIn("(x555555)", markup)
        self.assertNotIn("Siva Rao Kompella S V (NA)", markup)
        toggle.set_value(False).run()
        self.assertFalse(app.exception)
        markup = rendered_markup(app)
        self.assertNotIn("(x123456)", markup)
        app.button(key="team_sidebar_product_Shared").click().run()
        markup = rendered_markup(app)
        self.assertNotIn("(NA)", markup)
        app.toggle(key="team_show_xid").set_value(True).run()
        markup = rendered_markup(app)
        self.assertIn('John Smith <span class="team-xid">(NA)</span> - Rebadge', markup)
        app.button(key="team_sidebar_portfolio_Concourse").click().run()
        app.button(key="team_sidebar_product_Automation").click().run()
        app.button(key="team_sidebar_sub_product_Automation_ACA Automation").click().run()
        self.assertIn('Concourse Shared <span class="team-xid">(x789123)</span>', rendered_markup(app))

    def test_summary_portfolio_and_leadership_render_without_removed_header_items(self):
        expected_totals = {
            "C&C": "2",
            "Concourse": "5",
            "C360 and Other Products": "2",
        }
        for group in PORTFOLIO_GROUPS:
            with self.subTest(group=group):
                self.click(f"team_sidebar_portfolio_{group}")
                markup = self.markdown_text()
                self.assertIn("team-topbar", markup)
                self.assertTrue(self.app.metric)
                self.assertEqual(self.app.metric[0].value, expected_totals[group])
                self.assertEqual(self.app.button(key="team_header_home").label, "Home")
                self.assertFalse(any(button.key == "team_sidebar_home" for button in self.app.button))
                self.assertFalse(any(
                    button.key.startswith("team_portfolio_")
                    for button in self.app.button
                ))
                expected_heading = (
                    "C&amp;C Leadership" if group == "C&C" else f"{group} Leadership"
                )
                self.assertIn(
                    f"<div class='governance-heading'>{expected_heading}</div>",
                    markup,
                )
                self.assertNotIn("product-rail-title", markup)
                self.assertNotIn('<div class="selected-product-panel">', markup)
                self.assertNotIn("Workforce Overview", markup)
                self.assertNotIn("Last updated", markup)
                self.assertNotIn("team-sidebar-art", markup)
                self.assertTrue(any(
                    button.key == f"team_sidebar_portfolio_{group}"
                    for button in self.app.button
                ))

    def test_summary_tiles_return_to_overall_when_portfolio_is_collapsed(self):
        self.assertEqual([metric.value for metric in self.app.metric], ["9", "4", "5", "0", "2", "2", "0"])
        self.click("team_sidebar_portfolio_C&C")
        self.assertEqual([metric.value for metric in self.app.metric], ["2", "1", "1", "0", "1", "1", "0"])
        self.click("team_sidebar_portfolio_C&C")
        self.assertEqual([metric.value for metric in self.app.metric], ["9", "4", "5", "0", "2", "2", "0"])

    def test_team_cards_leads_and_consultant_badge(self):
        script = APP_SCRIPT.replace(
            'frame["Is Consultant"] = False',
            '''frame["Is Consultant"] = False
frame["Lead"] = ""
frame.loc[0, "Lead"] = "Assigned Lead One"
frame.loc[1, "Lead"] = "Assigned Lead Two"
frame.loc[0, "Qentelli Mail ID"] = "jane.doe@qentelli.com"
frame.loc[0, "Role"] = "Lead Onsite"
frame.loc[0, "Is Consultant"] = True
frame.loc[0, "Qentelli ID"] = "LEAD-123"
frame.loc[0, "Qentelli DOJ"] = "01 Jan 2020"
frame.loc[1, "Qentelli Mail ID"] = "john.smith@qentelli.com"
frame.loc[1, "Vendor"] = "Rebadge"
frame.loc[1, "Is Consultant"] = True
frame.loc[1, "Qentelli ID"] = "MEMBER-123"
''',
        )
        app = AppTest.from_string(script).run()
        self.assertFalse(app.exception)
        app.button(key="team_sidebar_portfolio_C&C").click().run()
        app.button(key="team_sidebar_product_Alpha").click().run()
        self.assertFalse(app.exception)
        markup = rendered_markup(app)
        self.assertIn("Jane Doe", markup)
        self.assertIn("<div class='team-roster-heading'>Lead</div>", markup)
        self.assertIn("team-roster-heading onsite-heading'>OnSite Team", markup)
        self.assertIn("team-roster-heading offshore-heading'>OffShore Team", markup)
        self.assertIn("<div class='team-roster-lead'>Assigned Lead One</div>", markup)
        lead_index = markup.index("<div class='team-roster-lead'>Assigned Lead One</div>")
        self.assertLess(markup.index("Jane Doe", lead_index), markup.index("No Offshore resources.", lead_index))
        self.assertNotIn("CCC Person", markup)
        self.assertIn("<span class='consultant-tag'>Q Consultant</span>", markup)
        self.assertNotIn("LEAD-123", markup)
        self.assertNotIn("jane.doe@qentelli.com", markup)
        self.assertNotIn("01 Jan 2020", markup)
        app.button(key="team_sidebar_product_Shared").click().run()
        markup = rendered_markup(app)
        self.assertIn('John Smith <span class="team-xid">(NA)</span> - Rebadge', markup)
        self.assertIn("<div class='team-roster-lead'>Assigned Lead Two</div>", markup)
        lead_index = markup.index("<div class='team-roster-lead'>Assigned Lead Two</div>")
        self.assertLess(markup.index("No Onsite resources.", lead_index), markup.index("John Smith", lead_index))
        self.assertNotIn("CCC Shared", markup)
        self.assertIn("<span class='consultant-tag'>Q Consultant</span>", markup)
        self.assertNotIn("MEMBER-123", markup)
        self.assertNotIn("john.smith@qentelli.com", markup)

    def test_sidebar_product_click_opens_details_without_duplicate_rail(self):
        self.assertFalse(any(
            button.key.startswith("team_sidebar_product_")
            for button in self.app.button
        ))
        self.assertNotIn('<div class="selected-product-panel">', self.markdown_text())
        self.click("team_sidebar_portfolio_C&C")
        self.click("team_sidebar_product_Alpha")
        markup = self.markdown_text()
        self.assertIn('<div class="selected-product-panel">', markup)
        self.assertIn("CCC Person", markup)
        self.assertLess(
            markup.index("<div class='governance-heading'>C&amp;C Leadership</div>"),
            markup.index('<div class="selected-product-panel">'),
        )

    def test_portfolio_navigation_and_scoped_product_details(self):
        self.assertEqual(
            [self.app.button(key=f"team_sidebar_portfolio_{group}").label for group in PORTFOLIO_GROUPS],
            list(PORTFOLIO_GROUPS),
        )
        self.assertFalse(any(
            button.key.startswith("team_portfolio_")
            for button in self.app.button
        ))
        self.assertFalse(any(
            button.key.startswith("team_sidebar_product_")
            for button in self.app.button
        ))
        self.assertTrue(any("Select a portfolio on the left" in item.value for item in self.app.info))
        self.assertEqual(self.app.metric[0].value, "9")
        self.assertIn(
            "<div class='governance-heading'>Leadership</div>",
            self.markdown_text(),
        )
        self.assertNotIn("CCC Person", self.markdown_text())
        self.assertNotIn('<div class="selected-product-panel">', self.markdown_text())
        self.click("team_sidebar_portfolio_C&C")
        self.assertEqual(self.app.button(key="team_sidebar_portfolio_C&C").proto.type, "primary")
        self.assertEqual(self.app.button(key="team_sidebar_portfolio_Concourse").proto.type, "secondary")
        self.assertEqual(
            [button.label for button in self.app.button if button.key.startswith("team_sidebar_product_")],
            ["Alpha", "Shared"],
        )
        self.assertEqual([metric.value for metric in self.app.metric], ["2", "1", "1", "0", "1", "1", "0"])
        self.assertTrue(all(
            self.app.button(key=f"team_sidebar_product_{product}").proto.type == "secondary"
            for product in ("Alpha", "Shared")
        ))
        self.click("team_sidebar_product_Shared")
        self.assertIn("CCC Shared", self.markdown_text())
        self.assertNotIn("Concourse Shared", self.markdown_text())

        self.click("team_sidebar_portfolio_Concourse")
        self.assertNotIn('<div class="selected-product-panel">', self.markdown_text())
        self.assertEqual(self.app.button(key="team_sidebar_portfolio_Concourse").proto.type, "primary")
        self.assertEqual(self.app.button(key="team_sidebar_portfolio_C&C").proto.type, "secondary")
        self.assertEqual(
            [button.label for button in self.app.button if button.key.startswith("team_sidebar_product_")],
            ["Automation", "Functional"],
        )
        self.assertFalse(any(
            button.key.startswith("team_sidebar_sub_product_")
            for button in self.app.button
        ))
        self.assertNotIn("Concourse Shared", self.markdown_text())
        self.assertEqual([metric.value for metric in self.app.metric], ["5", "2", "3", "0", "1", "1", "0"])
        self.click("team_sidebar_product_Automation")
        sub_product_buttons = [
            button.label
            for button in self.app.button
            if button.key.startswith("team_sidebar_sub_product_")
        ]
        self.assertEqual(
            sub_product_buttons,
            ["ACA Automation", "ARD Automation", "CM Automation", "Fourth Automation"],
        )
        self.assertNotIn("Concourse Shared", self.markdown_text())
        self.assertNotIn('<div class="selected-product-panel">', self.markdown_text())
        self.click("team_sidebar_sub_product_Automation_ACA Automation")
        markup = self.markdown_text()
        self.assertIn("Automation / ACA Automation", markup)
        self.assertIn("Concourse Shared", markup)
        self.assertNotIn("CCC Shared", markup)
        self.assertLess(
            markup.index("<div class='governance-heading'>Concourse Leadership</div>"),
            markup.index('<div class="selected-product-panel">'),
        )
        self.click("team_sidebar_product_Functional")
        markup = self.markdown_text()
        self.assertIn("Functional", markup)
        self.assertIn("Concourse Functional", markup)
        self.assertNotIn("Concourse Automation CM", markup)

        self.click("team_sidebar_portfolio_C360 and Other Products")
        self.assertEqual(self.app.button(key="team_sidebar_portfolio_C360 and Other Products").proto.type, "primary")
        self.assertEqual(
            [button.label for button in self.app.button if button.key.startswith("team_sidebar_product_")],
            ["Beta", "C360"],
        )
        self.click("team_sidebar_product_C360")
        self.assertIn("C360 Person", self.markdown_text())
        self.assertNotIn("Other Person", self.markdown_text())
        self.assertEqual(self.app.metric[0].value, "2")
        self.assertIn(
            "<div class='governance-heading'>C360 and Other Products Leadership</div>",
            self.markdown_text(),
        )

        self.click("team_sidebar_portfolio_C&C")
        self.assertNotIn("CCC Person", self.markdown_text())
        self.click("team_sidebar_product_Alpha")
        self.assertIn("CCC Person", self.markdown_text())
        self.assertNotIn("C360 Person", self.markdown_text())
        self.click("team_sidebar_portfolio_C&C")
        self.assertFalse(any(
            button.key.startswith("team_sidebar_product_")
            for button in self.app.button
        ))
        self.assertEqual([metric.value for metric in self.app.metric], ["9", "4", "5", "0", "2", "2", "0"])
        self.assertNotIn('<div class="selected-product-panel">', self.markdown_text())

    def test_empty_group_shows_message(self):
        app = AppTest.from_string(
            APP_SCRIPT.replace('("Concourse", "Automation"', '("Other", "Automation"')
            .replace('("Concourse", "Functional"', '("Other", "Functional"')
        ).run()
        app.button(key="team_sidebar_portfolio_Concourse").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("No product teams found for Concourse" in item.value for item in app.info))


if __name__ == "__main__":
    unittest.main()
