"""Screenshots: a section of Photos (/photos/screenshots) with libraries, pages and API of its own. They are Photo
rows in screenshot libraries (Album.kind), so ingest, thumbnails, signed URLs, hiding and deleting work unchanged,
but they never show where photos do: Photo.objects returns photos only (photos/models.py), and the code here
reaches screenshots through the Screenshot proxy.

- models: Screenshot and the review list (ScreenshotCandidate)
- detect: telling a screenshot from a photo, and its date and app from the file name (patterns: signals.json)
- ingest: screenshot libraries' Ingest, and routing from the photo libraries that send their screenshots to one
- moves: moving items between kinds, the review list, finding screenshots among photos
- api: /api/v3/photos/screenshots/
"""
