"""Places' groups as a person sees them, and what Places offers other apps (services.get("places"): None while
Places is off), registered in app.py."""

from django.db.models import Q

from .models import Group, Place


def visible_groups(user):
    """The groups whose places the user can see: their own and the public ones."""
    return Group.objects.filter(Q(owner=user) | Q(public=True))


class PlacesService:
    def brief(self, ids):
        """{id: {"name", "latitude", "longitude"}} of the places among `ids`, in one query (whoever's they are: a
        place set on a shared event shows to everyone who sees the event). Ids of places that are gone are left out."""
        return {p.id: {"name": p.name, "latitude": float(p.latitude), "longitude": float(p.longitude)}
                for p in Place.objects.filter(id__in=ids).only("id", "name", "latitude", "longitude")}

    def visible(self, user, place_id):
        """Whether the user can see the place (it's in one of visible_groups)."""
        return Place.objects.filter(id=place_id, group__in=visible_groups(user)).exists()
