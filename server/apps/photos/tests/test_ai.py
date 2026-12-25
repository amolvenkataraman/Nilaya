"""AI indexing (photos/AI/, photos/tasks.ai_index_photos): each step on its own, object detection optional."""

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from io import StringIO
from unittest import mock

import numpy as np
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from PIL import Image

from nilaya.users.models import User

from apps.photos.AI import dfine, objects, pipeline
from apps.photos.models import Library, Photo
from apps.photos.tasks import ai_index_photos, index_files


class FakeDetector:
    """Stands in for the ONNX session: returns fixed (label, score, box) detections."""

    name = "dfine_n_coco"

    def __init__(self, found):
        self.found = found
        self.images = []

    def detect(self, image, threshold=0.5):
        self.images.append(image.size)
        return [d for d in self.found if d[1] >= threshold]


class AiIndexTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.dir = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, cls.dir)
        user = User.objects.create_user("ai", password="pw")
        album = Library.objects.create(name="Phone", owner=user, path=cls.dir + "/", faces=False)  # objects here
        noise = (np.random.default_rng(1).random((120, 160, 3)) * 255).astype(np.uint8)
        Image.fromarray(noise).save(f"{cls.dir}/a.jpg")
        cls.photo = Photo.objects.create(owner=user, library=album, filepath="a.jpg")

    def index(self):
        index_files([str(self.photo.id)])
        ai_index_photos([str(self.photo.id)])
        self.photo.refresh_from_db()
        return self.photo.ai_index_info or {}

    def test_without_onnxruntime_objects_are_skipped_and_duplicates_and_quality_still_run(self):
        with mock.patch.dict(sys.modules, {"onnxruntime": None}), \
                self.assertLogs("apps.photos.AI.objects", "WARNING") as logs:
            info = self.index()
        self.assertEqual(len(logs.output), 1)
        self.assertIn("onnxruntime isn't installed", logs.output[0])
        self.assertNotIn("objects", info)
        self.assertIsNotNone(info.get("blur_score"))
        self.assertEqual(len(self.photo.md5_hash or ""), 32)

    def test_without_the_model_file_objects_are_skipped(self):
        with override_settings(PHOTOS_OBJECTS_MODEL=f"{self.dir}/missing.onnx"), \
                mock.patch.dict(sys.modules, {"onnxruntime": mock.MagicMock()}), \
                self.assertLogs("apps.photos.AI.objects", "WARNING") as logs:
            info = self.index()
        self.assertIn("no model file", logs.output[0])
        self.assertNotIn("objects", info)
        self.assertIn("blur_score", info)

    @override_settings(PHOTOS_OBJECTS_MODEL="")
    def test_a_blank_model_setting_switches_object_detection_off(self):
        self.assertIsNone(objects.load_detector())
        pipeline.run([self.photo], ["objects"])
        self.photo.refresh_from_db()
        self.assertNotIn("objects", self.photo.ai_index_info or {})

    def test_a_failing_step_is_logged_and_the_others_still_run(self):
        with mock.patch.object(objects, "start", side_effect=RuntimeError("model exploded")), \
                self.assertLogs("apps.photos.AI.pipeline", "ERROR") as logs:
            info = self.index()
        self.assertIn("objects step failed", logs.output[0])
        self.assertIn("model exploded", logs.output[0])
        self.assertIn("blur_score", info)
        self.assertTrue(self.photo.md5_hash)

        from apps.photos.AI import duplicates
        Photo.objects.filter(id=self.photo.id).update(ai_index_info=None, md5_hash=None)
        detector = FakeDetector([(0, 0.9, (0, 0, 10, 10))])
        with mock.patch.object(duplicates, "run", side_effect=OSError("disk gone")), \
                mock.patch.object(objects, "load_detector", return_value=detector), \
                self.assertLogs("apps.photos.tasks", "ERROR"):
            info = self.index()
        self.assertFalse(self.photo.md5_hash)
        self.assertIn("blur_score", info)
        self.assertEqual(info["objects"], [0])

    def test_objects_are_stored_with_the_ids_in_objects_json(self):
        # COCO label 0 = person (id 0), 79 = toothbrush (id 226); a label the table doesn't have and one below the
        # threshold are dropped
        detector = FakeDetector([(0, 0.9, (0, 0, 5, 5)), (0, 0.8, (5, 5, 9, 9)), (79, 0.5, (0, 0, 2, 2)),
                                 (80, 0.99, (0, 0, 1, 1)), (16, objects.CONFIDENCE_THRESHOLD - 0.01, (0, 0, 1, 1))])
        with mock.patch.object(objects, "load_detector", return_value=detector):
            pipeline.run([self.photo], ["objects"])
        self.photo.refresh_from_db()
        self.assertEqual(self.photo.ai_index_info["objects"], [0, 226])
        self.assertEqual(self.photo.ai_index_info["objects_model"], "dfine_n_coco")
        self.assertEqual(detector.images, [(160, 120)])
        self.assertEqual({objects.NAME_TO_ID_MAPPING[n] for n in ("person", "toothbrush")}, {0, 226})

    def test_a_model_with_other_labels_is_not_used(self):
        class OtherDetector:  # say the Objects365 file: 366 classes, not objects.json's 80
            num_classes = 366

            def __init__(self, path, threads=1):
                pass

        with tempfile.NamedTemporaryFile(suffix=".onnx") as f, override_settings(PHOTOS_OBJECTS_MODEL=f.name), \
                mock.patch.dict(sys.modules, {"onnxruntime": mock.MagicMock()}), \
                mock.patch.object(dfine, "Detector", OtherDetector), \
                self.assertLogs("apps.photos.AI.objects", "WARNING") as logs:
            self.assertIsNone(objects.load_detector())
        self.assertIn("366 classes", logs.output[0])


def _real_model():
    """The model file to run for real (PHOTOS_TEST_OBJECTS_MODEL, else PHOTOS_OBJECTS_MODEL), if it and
    onnxruntime are there; the integration test below is skipped otherwise."""
    import importlib.util

    from django.conf import settings
    path = os.environ.get("PHOTOS_TEST_OBJECTS_MODEL") or getattr(settings, "PHOTOS_OBJECTS_MODEL", "")
    if path and os.path.isfile(path) and importlib.util.find_spec("onnxruntime"):
        return path
    return None


class RealModelTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = _real_model()
        if not cls.model:  # before TestCase opens its class transaction: skipping after it would leave it open
            raise unittest.SkipTest("onnxruntime or the object model isn't installed")
        super().setUpClass()

    def test_the_real_model_tags_a_heif_photo(self):
        from apps.photos import imaging
        imaging.register()
        with tempfile.TemporaryDirectory() as d, override_settings(PHOTOS_OBJECTS_MODEL=self.model):
            shutil.copy(os.path.join(os.path.dirname(__file__), "testdata", "IMG_0001.HEIC"), d)
            user = User.objects.create_user("real", password="pw")
            album = Library.objects.create(name="Phone", owner=user, path=d + "/")
            photo = Photo.objects.create(owner=user, library=album, filepath="IMG_0001.HEIC")
            pipeline.run([photo], ["objects"])
            photo.refresh_from_db()
        self.assertIsInstance(photo.ai_index_info["objects"], list)  # a two-colour test card: likely nothing
        self.assertEqual(photo.ai_index_info["objects_model"], os.path.splitext(os.path.basename(self.model))[0])


class DfineTests(TestCase):
    def test_preprocess_squashes_to_640_and_scales_to_0_1(self):
        x = dfine.preprocess(Image.new("RGB", (300, 100), (255, 0, 51)))
        self.assertEqual((x.shape, x.dtype), ((1, 3, 640, 640), np.float32))
        self.assertAlmostEqual(float(x[0, 0].mean()), 1.0)
        self.assertAlmostEqual(float(x[0, 2].mean()), 0.2, places=6)

    def test_postprocess_scores_labels_and_boxes(self):
        logits = np.full((300, 80), -10.0, dtype=np.float32)
        logits[3, 0] = 2.0      # person, sigmoid 0.88
        logits[9, 18] = -0.2    # sigmoid 0.45: below 0.5
        boxes = np.zeros((300, 4), dtype=np.float32)
        boxes[3] = (0.5, 0.25, 0.5, 0.5)  # centre x, y, width, height as fractions
        out = dfine.postprocess(logits, boxes, 200, 100, 0.5)
        self.assertEqual(len(out), 1)
        label, score, box = out[0]
        self.assertEqual(label, 0)
        self.assertAlmostEqual(score, 1 / (1 + np.exp(-2.0)))
        np.testing.assert_allclose(box, (50, 0, 150, 50))
        self.assertEqual([d[0] for d in dfine.postprocess(logits, boxes, 200, 100, 0.4)], [0, 18])

    def test_objects_json_every_label_has_its_own_id_and_names_and_search_words_name_them(self):
        ids = [objects.label_to_id(label) for label in range(80)]
        self.assertEqual(len(set(ids)), 80)
        self.assertEqual(set(objects.NAME_TO_ID_MAPPING.values()), set(ids))
        self.assertIsNone(objects.label_to_id(80))
        self.assertIsNone(objects.label_to_id(-1))
        names = set(objects.NAME_TO_ID_MAPPING)
        self.assertLessEqual(set(objects.OBJECT_SYNONYMS), names)
        self.assertLessEqual({n for group in objects.OBJECT_GROUPS.values() for n in group}, names)
        # names the earlier models' tags had: searches for them keep finding those photos
        self.assertEqual({n: objects.NAME_TO_ID_MAPPING[n] for n in ("person", "car", "dog", "cat", "cell_phone", "tv")},
                         {"person": 0, "car": 5, "dog": 92, "cat": 139, "cell_phone": 61, "tv": 37})
        self.assertRegex(objects.MODEL["url"], r"/resolve/[0-9a-f]{40}/")
        self.assertRegex(objects.MODEL["sha256"], r"^[0-9a-f]{64}$")

    def test_load_image_turns_photos_upright_and_decodes_jpegs_small(self):
        with tempfile.TemporaryDirectory() as d:
            im = Image.new("RGB", (4000, 3000))
            exif = im.getexif()
            exif[0x0112] = 6  # stored sideways: shown turned 90 degrees
            im.save(f"{d}/big.jpg", exif=exif)
            loaded = pipeline.decode(f"{d}/big.jpg", dfine.INPUT_SIZE)
            larger = pipeline.decode(f"{d}/big.jpg", 1024)  # what faces want: shared with objects
        self.assertEqual(loaded.mode, "RGB")
        self.assertEqual(loaded.size, (750, 1000))  # 1/4 scale, then turned upright
        self.assertEqual(larger.size, (1500, 2000))


class FetchObjectModelTests(TestCase):
    def test_offline_it_never_downloads_and_says_how_to_copy_the_file(self):
        with tempfile.TemporaryDirectory() as d, override_settings(PHOTOS_OBJECTS_MODEL=f"{d}/m.onnx", ONLINE_MODE=False), \
                mock.patch("requests.get") as get:
            with self.assertRaisesMessage(CommandError, "ONLINE_MODE is off"):
                call_command("fetch_object_model")
            get.assert_not_called()

    def test_check_verifies_the_pinned_sha256(self):
        with tempfile.TemporaryDirectory() as d, override_settings(PHOTOS_OBJECTS_MODEL=f"{d}/m.onnx"):
            with open(f"{d}/m.onnx", "wb") as f:
                f.write(b"not the model")
            with self.assertRaisesMessage(CommandError, "not the pinned file"):
                call_command("fetch_object_model", "--check")
            with mock.patch.dict(objects.MODEL, sha256=hashlib.sha256(b"not the model").hexdigest()):
                out = StringIO()
                call_command("fetch_object_model", "--check", stdout=out)
            self.assertIn("OK", out.getvalue())
