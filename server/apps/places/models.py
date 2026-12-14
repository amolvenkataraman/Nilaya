from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from nilaya.sdk.models import uuid_pk
from nilaya.users.models import User


class Group(models.Model):
    id = uuid_pk()
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='place_groups')
    public = models.BooleanField(default=False)
    archived = models.BooleanField(default=False)  # owner: hide everywhere (like a disabled calendar)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


class GroupPreference(models.Model):
    """Per person: whether a group's places are shown on their map. Hidden by default, so a map with
    thousands of places only loads the groups someone turned on (like calendar visibility)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='place_group_prefs')
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='preferences')
    visible = models.BooleanField(default=False)

    class Meta:
        unique_together = [('user', 'group')]


class Place(models.Model):
    id = uuid_pk()
    CATEGORY_CHOICES = [
        ('house', 'House'),
        ('business', 'Business'),

        ('school', 'School'),
        ('university', 'University'),

        ('restaurant', 'Restaurant'),
        ('shop', 'Shop'),
        ('mall', 'Shopping Mall'),

        ('parking', 'Parking'),
        ('religious', 'Religious'),
        ('hospital', 'Hospital'),
        ('transit', 'Transit'),

        ('park', 'Park'),
        ('nature', 'Nature'),

        ('other', 'Other'),
    ]

    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    latitude = models.DecimalField(
        max_digits=9, 
        decimal_places=6,
        validators=[
            MinValueValidator(-90),
            MaxValueValidator(90)
        ]
    )
    longitude = models.DecimalField(
        max_digits=9, 
        decimal_places=6,
        validators=[
            MinValueValidator(-180),
            MaxValueValidator(180)
        ]
    )
    altitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='other')
    address = models.TextField(blank=True, default='')
    group = models.ForeignKey(Group, on_delete=models.CASCADE, related_name='places')
    rating = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(5)],
        null=True,
        blank=True
    )
    notes = models.TextField(blank=True)

    STATUS_CHOICES = [
        ('saved', 'Saved'),
        ('want_to_go', 'Want to go'),
        ('visited', 'Visited'),
    ]
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default='saved')
    visited_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name

    class Meta:
        ordering = ['name']
        indexes = [
            models.Index(fields=['latitude', 'longitude']),
            models.Index(fields=['category']),
        ]
