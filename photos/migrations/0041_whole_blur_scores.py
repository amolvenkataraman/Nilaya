"""Blur scores are whole numbers (AI/quality.py): round the ones stored with decimals."""

from django.db import migrations

BATCH = 2000


def whole(apps, schema_editor):
    Photo = apps.get_model("photos", "Photo")
    rows = []
    for photo in Photo.objects.filter(ai_index_info__has_key="blur_score").only("id", "ai_index_info").iterator(BATCH):
        score = photo.ai_index_info.get("blur_score")
        if isinstance(score, float):
            photo.ai_index_info["blur_score"] = round(score)
            rows.append(photo)
        if len(rows) == BATCH:
            Photo.objects.bulk_update(rows, ["ai_index_info"])
            rows = []
    Photo.objects.bulk_update(rows, ["ai_index_info"])


class Migration(migrations.Migration):

    dependencies = [
        ("photos", "0040_person_cover_chosen"),
    ]

    operations = [
        migrations.RunPython(whole, migrations.RunPython.noop),
    ]
