"""Sports settings unsaved-change feedback regression coverage."""
import unittest
from universal_led import configurator


class SportsSaveFeedbackTests(unittest.TestCase):
    def test_sport_form_edits_compare_with_saved_snapshot(self):
        html = configurator.HTML
        self.assertIn("event.target.closest('#sports-configure, #sports-rotation')", html)
        self.assertIn("function sportsFormSnapshot()", html)
        self.assertIn("#sports-configure textarea, #maximum-content-wait", html)
        self.assertIn("!['english-team-search','sport-picker'].includes(el.id)", html)
        self.assertIn("sportsFormSnapshot()!==savedSportsForm", html)
        self.assertIn("sportsSettingsDirty=savedSportsForm!==null", html)
        self.assertIn("sportsSettingsDirty?'Unsaved sport settings changes':''", html)
        self.assertIn("addEventListener('input',markSportsSettingsDirty)", html)
        self.assertIn("addEventListener('change',markSportsSettingsDirty)", html)

    def test_confirmed_navigation_discards_sports_edits(self):
        html = configurator.HTML
        self.assertIn(
            "if(name!=='sports'&&sportsSettingsDirty){"
            "if(!confirm('You have unsaved sport settings changes. "
            "Leave this page without saving?'))return;"
            "resetSportsSettingsDirty();loadSettings();}",
            html,
        )

    def test_successful_save_refreshes_saved_snapshot(self):
        html = configurator.HTML
        self.assertIn("function resetSportsSettingsDirty()", html)
        self.assertIn("savedSportsForm=sportsFormSnapshot();", html)
        self.assertIn("sportsSettingsDirty=false;", html)
        self.assertIn("resetSportsSettingsDirty();", html)
        self.assertIn("if(!response.ok)throw Error('Server rejected sport settings", html)
        self.assertLess(
            html.index("if(!response.ok)throw Error('Server rejected sport settings"),
            html.index("  resetSportsSettingsDirty();\n  status.textContent='Sport settings saved.'"),
        )


if __name__ == '__main__':
    unittest.main()
