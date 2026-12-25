import unittest

from rahl.agent.android_tools import AndroidAutomation


class TestForegroundDetection(unittest.TestCase):

    def setUp(self):
        self.android = AndroidAutomation()

    def parse(self, output):
        self.android._shell = lambda *args, **kwargs: output
        return self.android.foreground_application()

    def test_android_15_top_resumed_activity(self):
        output = (
            "topResumedActivity=ActivityRecord{7cba6e8 "
            "u0 net.apex_designs.pb3/.PaybackActivity t7019}\n"
            "ResumedActivity: ActivityRecord{7cba6e8 "
            "u0 net.apex_designs.pb3/.PaybackActivity t7019}"
        )

        result = self.parse(output)

        self.assertTrue(result["identified"])
        self.assertEqual(result["package"], "net.apex_designs.pb3")

    def test_legacy_m_resumed_activity(self):
        output = (
            "mResumedActivity: ActivityRecord{123abc "
            "u0 com.whatsapp/.Main t123}"
        )

        result = self.parse(output)

        self.assertTrue(result["identified"])
        self.assertEqual(result["package"], "com.whatsapp")

    def test_resumed_activity_fallback(self):
        output = (
            "ResumedActivity: ActivityRecord{123abc "
            "u0 com.example.game/.MainActivity t123}"
        )

        result = self.parse(output)

        self.assertTrue(result["identified"])
        self.assertEqual(result["package"], "com.example.game")

    def test_unknown_activity_fails_closed(self):
        result = self.parse("No resumed activity information available.")

        self.assertFalse(result["identified"])
        self.assertIsNone(result["package"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
