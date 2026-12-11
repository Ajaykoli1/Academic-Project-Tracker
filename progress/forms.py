from django import forms
from django.utils import timezone
from .models import ProgressUpdate


class ProgressUpdateForm(forms.ModelForm):
    class Meta:
        model = ProgressUpdate
        fields = [
            'phase',
            'update_date',
            'progress_percentage',
            'work_completed',
            'work_in_progress',
            'challenges_faced',
            'next_week_plan',
            'github_commit_url',
            'screenshot',
            'supporting_document',
        ]
        widgets = {
            'phase': forms.Select(attrs={'class': 'form-select'}),
            'update_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'progress_percentage': forms.NumberInput(
                attrs={'class': 'form-control', 'min': '0', 'max': '100', 'step': '0.5'}
            ),
            'work_completed': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'work_in_progress': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'challenges_faced': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'next_week_plan': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'github_commit_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://github.com/.../commit/...'}),
            'screenshot': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'supporting_document': forms.FileInput(attrs={'class': 'form-control'}),
        }

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get('update_date'):
            self.initial['update_date'] = timezone.localdate()
        if project:
            self.fields['phase'].queryset = project.phases.order_by('phase_number')
            current = project.current_phase
            if current and not self.initial.get('phase'):
                self.initial['phase'] = current
