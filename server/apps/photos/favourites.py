"""Favourites: the photos each person gave a heart. Theirs alone: two people sharing a library each have their own,
and a shared album or public link never shows anyone's."""

from ninja import Field, Router

from .api_common import IdsIn, seen
from .models import Favourite

router = Router()  # tags come from photos.api.router


class FavouriteIn(IdsIn):
    favourite: bool = Field(True, description="false takes the heart off")


@router.post("/favourite", summary="Add photos you can see to your favourites, or take them out")
def favourite(request, payload: FavouriteIn):
    mine = Favourite.objects.filter(user=request.user)
    if not payload.favourite:
        return {"changed": mine.filter(photo_id__in=payload.ids).delete()[0]}
    new = seen(request).filter(id__in=payload.ids).exclude(id__in=mine.values("photo_id")).values_list("id", flat=True)
    return {"changed": len(Favourite.objects.bulk_create([Favourite(user=request.user, photo_id=i) for i in new],
                                                         ignore_conflicts=True))}
