from django.contrib import admin
from .models import Feedback, FeedbackReply

admin.site.register(Feedback)
admin.site.register(FeedbackReply)
