"""Regression guards for the matrix settings dashboard wiring."""
import unittest

from universal_led.configurator import HTML, make_handler


class MatrixDashboardWiringTests(unittest.TestCase):
    def test_matrix_page_has_separate_save_and_apply(self):
        self.assertIn('data-page="matrix-settings"', HTML)
        self.assertIn('onclick="saveMatrixSettings()"', HTML)
        self.assertIn('onclick="applyMatrixSettings()"', HTML)

    def test_matrix_page_reports_service_status(self):
        self.assertIn('id="matrix-service-state"', HTML)
        self.assertIn("'/api/matrix-status'", HTML)

    def test_automatic_dimming_uses_weather_zip_no_coordinate_entry(self):
        for value in ('Automatic Dimming','value="fixed">Fixed times',
                      'value="solar">Sunset to sunrise','saved Weather ZIP code',
                      'id="matrix-night-brightness"','id="matrix-dim-test-time"',
                      'Preview Brightness','/api/matrix-dimming-preview'):
            self.assertIn(value, HTML)
        self.assertNotIn('id="matrix-dim-lat"', HTML)
        self.assertNotIn('id="matrix-dim-lon"', HTML)

    def test_apply_requires_explicit_confirmation(self):
        self.assertIn("JSON.stringify({confirm:true})", HTML)
        self.assertIn("if(!confirm(", HTML)


if __name__ == "__main__":
    unittest.main()
