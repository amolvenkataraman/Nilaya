"""
management command: python manage.py index_photos

Runs the AI indexing pipeline on photos. All features are resumable —
already-indexed photos are skipped unless --force is passed.

Features
--------
  duplicates   MD5 hash. Lightweight, fast. Works on
               all media types. Enables duplicate detection.

  quality      Laplacian-variance blur score. Images only (skips video). Fast.
               Score guide: < 30 = blurry, 30–80 = soft, > 80 = acceptable.

  objects      Object detection (D-FINE on ONNX Runtime, CPU, one thread: PHOTOS_AI_THREADS).
               Slow: ~0.5 s/photo on one laptop core, more on a Pi. Images + video.
               Needs the optional AI install (requirements-ai.txt) and the model file
               (manage.py fetch_object_model); without them it's skipped with one line.

  faces        Faces (YuNet + AuraFace on ONNX Runtime), in the photos and videos of libraries with
               face scanning on (Photos › People); then each account's faces are grouped into people.
               ~0.1 s/photo, plus ~0.3 s per face. Shares one decode per photo (and the sampled
               frames of a video) with objects.
               Needs the AI install and `manage.py fetch_object_model --faces`.
               --force looks again at photos already done (a face found where one was keeps
               who it is; the rest are replaced).

Usage examples
--------------
  python manage.py index_photos                        # all features
  python manage.py index_photos --feature=objects      # objects only
  python manage.py index_photos --feature=faces --force
  python manage.py index_photos --feature=duplicates --sleep=0
  python manage.py index_photos --feature=quality --force
  python manage.py index_photos --feature=all --sleep=0.05

Run in a tmux session for long batches so SSH disconnects don't interrupt:
  tmux new -s index
  python manage.py index_photos --feature=all
"""

from django.core.management.base import BaseCommand

from apps.photos.models import Photo


class Command(BaseCommand):
    help = "Run AI indexing pipeline (duplicates, quality, objects, faces) on photos."

    def add_arguments(self, parser):
        parser.add_argument(
            "--feature",
            default="all",
            choices=["all", "duplicates", "quality", "objects", "faces"],
            help=(
                "Which indexer to run (default: all).\n"
                "  duplicates  MD5 for duplicate detection (fast)\n"
                "  quality     Laplacian blur score — images only (fast)\n"
                "  objects     object detection (optional AI install) — slow\n"
                "  faces       faces, in libraries with face scanning on (optional AI install) — slow"
            ),
        )
        parser.add_argument(
            "--sleep",
            type=float,
            default=0.1,
            help="Seconds to sleep between photos to cap CPU/GPU usage (default: 0.1). Set 0 for full speed.",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            default=False,
            help="Re-index photos that have already been indexed.",
        )

    def handle(self, *args, **options):
        feat  = options["feature"]
        sleep = options["sleep"]
        force = options["force"]

        # ------------------------------------------------------------------
        # duplicates — MD5 hash
        # ------------------------------------------------------------------
        if feat in ("all", "duplicates"):
            from apps.photos.AI import duplicates

            qs = Photo.objects.all() if force else Photo.objects.filter(md5_hash__isnull=True)
            count = qs.count()
            self.stdout.write(f"Indexing duplicates (MD5) for {count} photo(s)...")
            duplicates.run(qs.iterator(chunk_size=500), force_reindex=force, delay=sleep)
            self.stdout.write(self.style.SUCCESS("  ✓ Duplicates done."))

        # ------------------------------------------------------------------
        # quality — Laplacian blur score
        # ------------------------------------------------------------------
        if feat in ("all", "quality"):
            from apps.photos.AI import quality

            if force:
                qs = Photo.objects.filter(video=False)
            else:
                qs = Photo.objects.filter(video=False).exclude(
                    ai_index_info__has_key="blur_score"
                )

            count = qs.count()
            self.stdout.write(f"Indexing blur scores for {count} photo(s)...")
            quality.run(qs.iterator(chunk_size=500), force_reindex=force, delay=sleep)
            self.stdout.write(self.style.SUCCESS("  ✓ Quality done."))

        # ------------------------------------------------------------------
        # objects and faces — the models (most compute-intensive, run last),
        # sharing one decode per photo (photos/AI/pipeline.py)
        # ------------------------------------------------------------------
        steps = [f for f in ("objects", "faces") if feat in ("all", f)]
        if steps:
            from django.db.models import Q

            from apps.photos.AI import faces, pipeline

            qs = Photo.objects.all()
            if not force:
                todo = Q()
                if "objects" in steps:
                    todo |= Q(ai_index_info__objects__isnull=True)
                if "faces" in steps:
                    todo |= faces.not_done()
                qs = qs.filter(todo)
            photos = list(qs.select_related("library").iterator(chunk_size=200))
            self.stdout.write(f"Running {' and '.join(steps)} on up to {len(photos)} photo(s)...\n"
                              f"  (slow on CPU: ~0.5 s/photo per core)")
            failed = pipeline.run(photos, steps, force=force, delay=sleep)
            for step in steps:
                if step in failed:
                    self.stdout.write(self.style.WARNING(f"  ! {step.capitalize()}: some photos failed (see the log)."))
                else:
                    self.stdout.write(self.style.SUCCESS(f"  ✓ {step.capitalize()} done."))

        self.stdout.write(self.style.SUCCESS("\nAll done."))
