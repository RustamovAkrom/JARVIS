import unittest

from providers import tts_elevenlabs


class ElevenLabsDefaultVoiceTests(unittest.TestCase):
    def test_default_voice_is_used_when_none_is_configured(self):
        tts = tts_elevenlabs.ElevenLabsTTS({"api_key": "k"})
        self.assertEqual(tts.voice_id, tts_elevenlabs.DEFAULT_VOICE)
        self.assertEqual(tts_elevenlabs.DEFAULT_VOICE, "x8syuETaTA9JYwAbE2JM")

    def test_configured_voice_overrides_the_default(self):
        tts = tts_elevenlabs.ElevenLabsTTS({"api_key": "k", "voice_id": "abc"})
        self.assertEqual(tts.voice_id, "abc")

    def test_voice_field_offers_the_default(self):
        field = next(
            f for f in tts_elevenlabs.PROVIDER["needs"] if f.key == "voice_id"
        )
        self.assertEqual(field.default, tts_elevenlabs.DEFAULT_VOICE)


if __name__ == "__main__":
    unittest.main()
