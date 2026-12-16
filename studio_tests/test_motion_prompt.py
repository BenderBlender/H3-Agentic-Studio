"""Exercise both Studio AI routes without sending images or text outside the test."""
import unittest
from unittest.mock import patch

import studio.app as studio


class MotionPromptTest(unittest.TestCase):
    def test_motion_scope(self):
        config = dict(llm_api_base="http://localhost:9999", llm_api_key="test", llm_model="test")
        with (
            patch.object(studio, "load_config", return_value=config),
            patch.object(studio, "_ensure_upload_path"),
            patch.object(studio, "_image_to_data_uri", return_value="data:image/png;base64,AA=="),
            patch.object(studio, "_post_chat_completion") as post,
        ):
            post.return_value.ok = True
            post.return_value.status_code = 200
            post.return_value.json.return_value = {"choices": [{"message": {"content": "sample"}}]}
            for call, request, fields in (
                (studio.api_ai_write_prompt, studio.AiWritePromptReq, dict(images=["test.png"])),
                (studio.api_polish_prompt, studio.PolishPromptReq, dict(raw_text="test")),
            ):
                for mode, refs, flags, expected in (
                    ("video_multiref", ["<Video 1>"], {}, False),
                    ("video_multiref", ["<Video 1>"], dict(motion_only_video=False), False),
                    ("video_multiref", ["<Audio 1>", "<Video 2>"], dict(motion_only_video=True), False),
                    ("video_standard", ["<Video 1>"], dict(motion_only_video=True), False),
                    ("video_multiref", ["<Video 1>", "<Video 2>"], dict(motion_only_video=True), True),
                ):
                    with self.subTest(call=call.__name__, mode=mode, refs=refs, flags=flags):
                        result = call(request(mode=mode, other_refs=refs, **fields, **flags))
                        self.assertEqual(result["prompt"], "sample")
                        system = post.call_args.kwargs["payload"]["messages"][0]["content"]
                        self.assertEqual("<Video 1> a motion-only role" in system, expected)
                        self.assertNotIn("<Video 2> a motion-only role", system)
                        if expected:
                            self.assertIn("pictures control appearance", system)
                            self.assertIn("retention_analysis", system)
                            self.assertIn("picture-based <Subject N> entries first", system)
                            self.assertIn("mark <Video 1> as weak_reference", system)
                            self.assertIn("[reference generation]", system)
                            self.assertIn("[Shot 1]", system)
