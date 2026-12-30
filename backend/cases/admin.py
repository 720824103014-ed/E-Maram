from django.contrib import admin
from .models import Application, Document, LandParcel, Tree, TreeBlock

admin.site.register(LandParcel)
admin.site.register(Application)
admin.site.register(Tree)
admin.site.register(TreeBlock)
admin.site.register(Document)
