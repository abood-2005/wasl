"""backend/photos.py: uploads are opened only as PNG or JPEG, shrunk, and cleaned."""

import io
import unittest

from PIL import Image

from backend.photos import MAX_SIDE, prepare_photo


def encoded(image: Image.Image, image_format: str, **options) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=image_format, **options)
    return buffer.getvalue()


class PreparePhotoTests(unittest.TestCase):
    def test_a_jpeg_is_turned_upright_shrunk_and_cleaned(self):
        exif = Image.Exif()
        exif[0x0112] = 6  # "rotate 90 degrees", as phones store it
        data = encoded(Image.new("RGB", (2400, 1200), "red"), "JPEG", exif=exif)
        out, content_type = prepare_photo(data, keep_transparency=False)
        self.assertEqual(content_type, "image/jpeg")
        with Image.open(io.BytesIO(out)) as result:
            self.assertEqual(result.size, (MAX_SIDE // 2, MAX_SIDE))
            self.assertFalse(result.getexif())  # the hidden data (GPS…) is gone

    def test_a_transparent_png_stays_a_png_when_asked(self):
        data = encoded(Image.new("RGBA", (300, 300), (0, 0, 0, 0)), "PNG")
        self.assertEqual(prepare_photo(data, keep_transparency=True)[1], "image/png")
        self.assertEqual(prepare_photo(data, keep_transparency=False)[1], "image/jpeg")

    def test_other_formats_are_refused_even_behind_a_png_header(self):
        gif = encoded(Image.new("RGB", (10, 10)), "GIF")
        for data in (gif, b"\x89PNG\r\n\x1a\n" + gif, b"\xff\xd8\xff" + b"x" * 100):
            with self.assertRaises(ValueError):
                prepare_photo(data, keep_transparency=False)

    def test_a_cut_off_photo_is_refused(self):
        data = encoded(Image.new("RGB", (300, 300), "blue"), "JPEG")[:200]
        with self.assertRaises(ValueError):
            prepare_photo(data, keep_transparency=False)

    def test_a_huge_image_is_refused(self):
        data = encoded(Image.new("L", (7000, 7000)), "PNG")
        with self.assertRaises(ValueError):
            prepare_photo(data, keep_transparency=False)


if __name__ == "__main__":
    unittest.main()
