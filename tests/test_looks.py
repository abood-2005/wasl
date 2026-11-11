"""backend/looks.py's Voyage AI requests and settings, with a pretend Voyage: no key, no cost."""

import base64
import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from backend import looks

KEY = "pa-" + "Ab1_c2-D3" * 5


def answer(*vectors, pixels=1_000_000):
    body = {
        "object": "list",
        # Out of order on purpose: the answer is put back in the order of the photos.
        "data": [
            {"object": "embedding", "embedding": vector, "index": index}
            for index, vector in reversed(list(enumerate(vectors)))
        ],
        "model": looks.MODEL,
        "usage": {"text_tokens": 0, "image_pixels": pixels, "total_tokens": 1786},
    }
    return io.BytesIO(json.dumps(body).encode())


class SettingsTests(unittest.TestCase):
    def test_only_a_plain_key_counts(self):
        for value, expected in (
            (KEY, KEY),
            (f" {KEY}\n", KEY),
            (f"curl https://api.voyageai.com -H 'Authorization: Bearer {KEY}'", None),
            (f'"{KEY}"', None),
            ("", None),
        ):
            with (
                self.subTest(value=value[:15]),
                mock.patch.dict(os.environ, {"VOYAGE_API_KEY": value}),
            ):
                self.assertEqual(looks.voyage_key(), expected)
                self.assertEqual(looks.available(), expected is not None)

    def test_min_similarity(self):
        for value, expected in (("", 0.65), ("0.8", 0.8), ("2", 1.0), ("-1", 0.0), ("x", 0.65)):
            with (
                self.subTest(value=value),
                mock.patch.dict(os.environ, {"LOOKS_MIN_SIMILARITY": value}),
            ):
                self.assertEqual(looks.min_similarity(), expected)

    def test_vector_text_for_pgvector(self):
        self.assertEqual(looks.as_vector([0.5, -0.25, 1e-7]), "[0.500000,-0.250000,0.000000]")


class FingerprintTests(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, {"VOYAGE_API_KEY": KEY})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sends_the_photos_and_reads_the_answer_in_order(self):
        sent = []
        first, second = [0.1] * looks.DIMENSIONS, [0.2] * looks.DIMENSIONS

        def urlopen(request, timeout):
            sent.append((request, timeout))
            return answer(first, second)

        with mock.patch.object(looks.urllib.request, "urlopen", urlopen):
            vectors, pixels = looks.fingerprints(
                [(b"\xff\xd8\xffjpeg", "image/jpeg"), (b"\x89PNGpng", "image/png")]
            )

        self.assertEqual(vectors, [first, second])
        self.assertEqual(pixels, 1_000_000)
        request, timeout = sent[0]
        self.assertEqual(request.full_url, "https://api.voyageai.com/v1/multimodalembeddings")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {KEY}")
        self.assertEqual(timeout, looks.TIMEOUT_SECONDS)
        body = json.loads(request.data)
        self.assertEqual(body["model"], "voyage-multimodal-3.5")
        self.assertEqual(
            body["inputs"][0]["content"],
            [
                {
                    "type": "image_base64",
                    "image_base64": "data:image/jpeg;base64,"
                    + base64.b64encode(b"\xff\xd8\xffjpeg").decode(),
                }
            ],
        )
        self.assertTrue(
            body["inputs"][1]["content"][0]["image_base64"].startswith("data:image/png;")
        )

    def test_refusals_and_failures_never_show_the_key(self):
        cases = ((400, True), (413, True), (401, False), (429, False), (500, False))
        for code, refused in cases:
            error = urllib.error.HTTPError(
                looks.VOYAGE_URL, code, "no", {}, io.BytesIO(KEY.encode())
            )
            with (
                self.subTest(code=code),
                mock.patch.object(looks.urllib.request, "urlopen", side_effect=error),
            ):
                with self.assertRaises(looks.LooksError) as caught:
                    looks.fingerprints([(b"\xff\xd8\xff", "image/jpeg")])
                self.assertEqual(caught.exception.refused, refused)
                self.assertNotIn(KEY, str(caught.exception))

        with mock.patch.object(
            looks.urllib.request, "urlopen", side_effect=urllib.error.URLError("down")
        ):
            with self.assertRaises(looks.LooksError) as caught:
                looks.fingerprints([(b"\xff\xd8\xff", "image/jpeg")])
            self.assertFalse(caught.exception.refused)

    def test_an_unexpected_answer_is_a_failure(self):
        with mock.patch.object(looks.urllib.request, "urlopen", return_value=answer([0.1, 0.2])):
            with self.assertRaises(looks.LooksError):
                looks.fingerprints([(b"\xff\xd8\xff", "image/jpeg")])

    def test_no_key_no_request(self):
        with (
            mock.patch.dict(os.environ, {"VOYAGE_API_KEY": ""}),
            mock.patch.object(looks.urllib.request, "urlopen") as urlopen,
        ):
            with self.assertRaises(looks.LooksError):
                looks.fingerprints([(b"\xff\xd8\xff", "image/jpeg")])
            urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
