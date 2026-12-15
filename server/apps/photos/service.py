"""What Photos offers other apps (services.get("photos"): None while Photos is off), registered in app.py."""

from .api_common import library


class PhotosService:
    def library(self, user):
        """Every photo the user can see (a Photo queryset), hidden photos left out: for the places.photos
        integration's photo-derived features (apps/places/api_photos.py)."""
        return library(user)

    def taken(self, user, start, end):
        """How many of the photos the user can see were taken in [start, end) (aware datetimes)."""
        return library(user).filter(date_taken__gte=start, date_taken__lt=end).count()
