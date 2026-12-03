import unittest
import cv2
import numpy as np
from engine.app.imaging import preprocess_image

class ImagingTests(unittest.TestCase):
    def test_preprocess_png(self):
        image = np.full((90, 140, 3), 255, dtype=np.uint8)
        cv2.putText(image, "TEST", (8, 55), cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 0, 0), 2)
        ok, data = cv2.imencode(".png", image)
        self.assertTrue(ok)
        output, meta = preprocess_image(data.tobytes())
        self.assertEqual(meta, {"width": 140, "height": 90})
        decoded = cv2.imdecode(np.frombuffer(output, np.uint8), cv2.IMREAD_GRAYSCALE)
        self.assertEqual(decoded.shape, (90, 140))

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            preprocess_image(b"not an image")

if __name__ == "__main__":
    unittest.main()
