from django.contrib import admin
from .models import Flag, Inspection, Photo, Sapling, SaplingCheck

admin.site.register(Inspection)
admin.site.register(Photo)
admin.site.register(Flag)
admin.site.register(Sapling)
admin.site.register(SaplingCheck)
