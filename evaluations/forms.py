from django import forms
from .models import ProjectEvaluation


class ProjectEvaluationForm(forms.ModelForm):
    change_note = forms.CharField(
        required=False,
        label='Audit Reason / Evaluation Update Note',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Optional note recorded in evaluation audit history'}),
    )

    class Meta:
        model = ProjectEvaluation
        fields = [
            'problem_identification',
            'creativity_innovation',
            'technical_implementation',
            'functionality_demo',
            'documentation_github',
            'presentation',
            'individual_understanding',
            'remarks',
            'is_published',
        ]
        widgets = {
            'problem_identification': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': 10, 'step': '0.5'}),
            'creativity_innovation': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': 15, 'step': '0.5'}),
            'technical_implementation': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': 25, 'step': '0.5'}),
            'functionality_demo': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': 20, 'step': '0.5'}),
            'documentation_github': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': 10, 'step': '0.5'}),
            'presentation': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': 10, 'step': '0.5'}),
            'individual_understanding': forms.NumberInput(attrs={'class': 'form-control', 'min': 0, 'max': 10, 'step': '0.5'}),
            'remarks': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'is_published': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
