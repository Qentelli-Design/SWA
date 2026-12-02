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
        workbook.save(self.concourse_path)

    def test_product_list_excludes_empty_and_hidden_sheets(self):
        self.assertEqual(load_baseline_products(str(self.ccc_path)), ("SWA Vacations", "SLAs"))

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
        app.button(key="baseline-select-SLAs").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.dataframe[0].value.loc[0, "SLA Metric"], "Test Execution Completion Rate")

        app.selectbox[0].select("Concourse").run()
        self.assertFalse(app.exception)
        app.button(key="baseline-select-Concourse").click().run()
        self.assertFalse(app.exception)
        self.assertIn(
            "Activity Trends",
            "\n".join(element.value for element in app.markdown),
        )


if __name__ == "__main__":
    unittest.main()
