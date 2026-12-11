from django import forms
from projects.validators import validate_safe_document
from .models import PhaseSubmission


class PhaseSubmissionForm(forms.ModelForm):
    supporting_document = forms.FileField(
        required=False,
        validators=[validate_safe_document],
        label='Supporting Deliverable File (Optional)',
        widget=forms.FileInput(attrs={'class': 'form-control'}),
    )
    key_findings = forms.CharField(
        required=False,
        label='Phase-Specific Details (Research / Architecture / Test Results / Challenges)',
        widget=forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
    )

    class Meta:
        model = PhaseSubmission
        fields = ['summary', 'github_link', 'external_link']
        widgets = {
            'summary': forms.Textarea(
                attrs={'class': 'form-control', 'rows': 3, 'placeholder': 'Describe the deliverables completed for this phase...'}
            ),
            'github_link': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://github.com/...'}),
            'external_link': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'Live demo / Figma / Docs URL (optional)'}),
        }
