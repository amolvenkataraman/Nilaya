"""Screenshots: a section of Photos (/photos/screenshots) with libraries, pages and API of its own. They are Photo
rows in screenshot libraries (Album.kind), so ingest, thumbnails, signed URLs, hiding and deleting work unchanged,
but they never show where photos do: Photo.objects returns photos only (photos/models.py), and the code here
reaches screenshots through the Screenshot proxy.

- models: Screenshot, what's known about one (ScreenshotInfo) and the review list (ScreenshotCandidate)
- detect: telling a screenshot from a photo, its device and app, and its date from the file name
- ingest: screenshot libraries' Ingest (one subfolder per device), routing from photo ingest, moving between kinds
- api: /api/v2/photos/screenshots/
- compress: lossless re-encoding with verify-before-replace
"""
