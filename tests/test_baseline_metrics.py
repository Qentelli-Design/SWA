import json
import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook
from streamlit.testing.v1 import AppTest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from baseline_metrics import load_baseline_data, load_baseline_products


class BaselineMetricsTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.ccc_path = Path(self.directory.name) / "ccc.xlsx"
        self.concourse_path = Path(self.directory.name) / "concourse.xlsx"
        self.write_ccc_workbook()
        self.write_concourse_workbook()

    def write_ccc_workbook(self):
        workbook = Workbook()
        monthly = workbook.active
        monthly.title = "SWA Vacations"
        monthly.append(["SWA Vacations Monthly QA Tracker"])
        monthly.append(["Category", "April", "Sep", "Pre Avg (April–Sep)"])
        monthly.append(["Functional Test cases execution", 10, 30, 20])
        sla = workbook.create_sheet("SLAs")
        sla.append(["QMO Service Level Agreements"])
        sla.append(["SLA Metric", "Target", "Measurement"])
        sla.append(["Test Execution Completion Rate", ">= 95%", "Per release"])
        kpis = workbook.create_sheet("KPIs")
        kpis.append(["Key Performance Indicators"])
        kpis.append(["KPI Name", "Target", "Measurement"])
        kpis.append(["Automation Coverage", ">= 80%", "Per release"])
        c360 = workbook.create_sheet("C360")
        c360.append(["C360 Monthly QA Tracker"])
        c360.append(["Category", "April", "May"])
        c360.append(["Test cases authoring", 4, 8])
        for product in ("MWP-RPA", "AGIS"):
            sheet = workbook.create_sheet(product)
            sheet.append([f"{product} Monthly QA Tracker"])
            sheet.append(["Category", "April", "May"])
            sheet.append(["Test cases authoring", 2, 5])
        hidden = workbook.create_sheet("Hidden")
        hidden.sheet_state = "hidden"
        empty = workbook.create_sheet("Empty")
        empty.sheet_state = "visible"
        workbook.save(self.ccc_path)

    def write_concourse_workbook(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Concourse"
        sheet.append(["Concourse Monthly QA Tracker"])
        sheet.append(["Catagory", "April", "May", "Pre Avg"])
        sheet.append(["Test cases authoring", 3, 5, 4])
        sheet.append(["Test cases execution", 8, 10, 9])
        sheet.append(["Defect validation", 2, 4, 3])
        workbook.save(self.concourse_path)

    def test_product_list_excludes_empty_and_hidden_sheets(self):
        self.assertEqual(
            load_baseline_products(str(self.ccc_path)),
            ("SWA Vacations", "SLAs", "KPIs", "C360", "MWP-RPA", "AGIS"),
        )

    def test_monthly_sheet_uses_month_columns_and_ignores_averages(self):
        frame = load_baseline_data(str(self.ccc_path), "SWA Vacations")
        self.assertEqual(list(frame.columns), ["Activity", "April", "Sep"])
        self.assertEqual(frame.to_dict("records"), [
            {"Activity": "Functional Test cases execution", "April": 10, "Sep": 30},
        ])

    def test_sla_sheet_is_loaded_as_a_baseline_table(self):
        frame = load_baseline_data(str(self.ccc_path), "SLAs")
        self.assertEqual(list(frame.columns), ["SLA Metric", "Target", "Measurement"])
        self.assertEqual(frame.loc[0, "SLA Metric"], "Test Execution Completion Rate")

    def test_page_renders_both_portfolio_workbook_formats(self):
        app = AppTest.from_string(
            f"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "src"))
from baseline_metrics import render_baseline_metrics
render_baseline_metrics({str(self.ccc_path)!r}, {str(self.concourse_path)!r})
"""
        ).run()
        self.assertFalse(app.exception)
        self.assertNotIn(
            "BASELINE METRICS",
            "\n".join(element.value for element in app.markdown),
        )
        self.assertIn(
            "Select a portfolio to view its products",
            "\n".join(element.value for element in app.markdown),
        )
        self.assertEqual(
            [
                app.button(key=f"baseline-portfolio-{name}").label
                for name in ("CCC", "C360 and Other Products", "Concourse")
            ],
            ["CCC", "C360 and Other Products", "Concourse"],
        )
        self.assertFalse(any(
            button.key.startswith("baseline-select-")
            for button in app.button
        ))

        app.button(key="baseline-portfolio-CCC").click().run()
        self.assertFalse(app.exception)
        markup = "\n".join(element.value for element in app.markdown)
        self.assertNotIn("BASELINE METRICS", markup)
        self.assertIn("Select a product for details", markup)
        self.assertEqual(
            [button.label for button in app.button if button.key.startswith("baseline-select-")],
            ["SLAs", "KPIs", "SWA Vacations"],
        )
        app.button(key="baseline-select-SLAs").click().run()
        self.assertFalse(app.exception)
        markup = "\n".join(element.value for element in app.markdown)
        self.assertIn("SLAS — CCC BASELINE METRICS", markup)
        self.assertNotIn("Baseline metrics", markup)
        self.assertEqual(app.dataframe[0].value.loc[0, "SLA Metric"], "Test Execution Completion Rate")

        app.button(key="baseline-portfolio-Concourse").click().run()
        self.assertFalse(app.exception)
        markup = "\n".join(element.value for element in app.markdown)
        self.assertIn("CONCOURSE — CONCOURSE BASELINE METRICS", markup)
        self.assertIn("Activity Trends", markup)
        self.assertNotIn("Select a product for details", markup)
        self.assertFalse(any(
            button.key.startswith("baseline-select-")
            or button.key == "baseline-all-products"
            for button in app.button
        ))
        self.assertEqual(len(app.get("plotly_chart")), 3)
        self.assertTrue(all(
            json.loads(chart.proto.spec)["layout"]["height"] == 200
            for chart in app.get("plotly_chart")
        ))
        app.button(key="baseline-portfolio-Concourse").click().run()
        self.assertFalse(app.exception)
        markup = "\n".join(element.value for element in app.markdown)
        self.assertIn("Select a portfolio to view its products", markup)
        self.assertNotIn("Activity Trends", markup)
        self.assertFalse(app.get("plotly_chart"))
        app.button(key="baseline-portfolio-Concourse").click().run()
        self.assertFalse(app.exception)
        self.assertIn("Activity Trends", "\n".join(element.value for element in app.markdown))

    def test_c360_and_other_products_portfolio_shows_its_worksheets(self):
        app = AppTest.from_string(
            f"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / "src"))
from baseline_metrics import render_baseline_metrics
render_baseline_metrics({str(self.ccc_path)!r}, {str(self.concourse_path)!r})
"""
        ).run()
        self.assertFalse(app.exception)
        self.assertFalse(any(
            button.key.startswith("baseline-select-")
            for button in app.button
        ))

        app.button(key="baseline-portfolio-C360 and Other Products").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(
            [button.label for button in app.button if button.key.startswith("baseline-select-")],
            ["C360", "MWP-RPA", "AGIS"],
        )

        for product in ("C360", "MWP-RPA", "AGIS"):
            app.button(key=f"baseline-select-{product}").click().run()
            self.assertFalse(app.exception)
            markup = "\n".join(element.value for element in app.markdown)
            self.assertIn(
                f"{product} — C360 AND OTHER PRODUCTS BASELINE METRICS",
                markup,
            )
            self.assertIn("Activity Trends", markup)
            self.assertEqual(len(app.get("plotly_chart")), 1)
            app.button(key="baseline-all-products").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(
                [button.label for button in app.button if button.key.startswith("baseline-select-")],
                ["C360", "MWP-RPA", "AGIS"],
            )

        app.button(key="baseline-portfolio-C360 and Other Products").click().run()
        self.assertFalse(app.exception)
        markup = "\n".join(element.value for element in app.markdown)
        self.assertIn("Select a portfolio to view its products", markup)
        self.assertNotIn("Activity Trends", markup)
        self.assertFalse(app.get("plotly_chart"))


if __name__ == "__main__":
    unittest.main()
