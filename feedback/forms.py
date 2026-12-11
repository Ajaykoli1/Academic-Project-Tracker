from django import forms
from .models import Feedback, FeedbackReply


class FeedbackCreateForm(forms.ModelForm):
    class Meta:
        model = Feedback
        fields = ['category', 'priority', 'response_deadline', 'description', 'improvement_suggestions']
        widgets = {
            'category': forms.Select(attrs={'class': 'form-select'}),
            'priority': forms.Select(attrs={'class': 'form-select'}),
            'response_deadline': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Detailed review feedback...'}),
            'improvement_suggestions': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Concrete action items for improvement...'}),
        }


class FeedbackReplyForm(forms.ModelForm):
    class Meta:
        model = FeedbackReply
        fields = ['message', 'action_taken', 'revised_work_file']
        widgets = {
            'message': forms.Textarea(attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Write your reply, clarification question, or summary of revisions...'}),
            'action_taken': forms.Select(attrs={'class': 'form-select'}),
            'revised_work_file': forms.FileInput(attrs={'class': 'form-control'}),
        }
