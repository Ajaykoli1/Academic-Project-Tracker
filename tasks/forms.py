from django import forms
from django.utils import timezone
from .models import Milestone, Task


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ['title', 'description', 'start_date', 'due_date', 'priority']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Task title'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'due_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'priority': forms.Select(attrs={'class': 'form-select'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get('start_date'):
            self.initial['start_date'] = timezone.localdate()


class TaskCompletionForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ['status', 'evidence_notes', 'evidence_file']
        widgets = {
            'status': forms.Select(attrs={'class': 'form-select'}),
            'evidence_notes': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Describe completion evidence or link...'}),
            'evidence_file': forms.FileInput(attrs={'class': 'form-control'}),
        }


class MilestoneForm(forms.ModelForm):
    class Meta:
        model = Milestone
        fields = ['title', 'description', 'target_date', 'is_mandatory']
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Proposal submission, Prototype completion'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'target_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'is_mandatory': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
