from django import forms
from .models import Project, ProjectCategory, ProjectDocument, ProjectShowcase


class ProjectRegistrationForm(forms.ModelForm):
    reference_document = forms.FileField(
        required=False,
        label='Reference Document (Optional)',
        widget=forms.FileInput(attrs={'class': 'form-control'}),
    )
    team_member_enrollments = forms.CharField(
        required=False,
        label='Team Member Enrollment Numbers (comma-separated, if Team Project)',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. STU2026CSE002, STU2026CSE003'}),
    )

    class Meta:
        model = Project
        fields = [
            'title',
            'category',
            'academic_year',
            'domain',
            'problem_statement',
            'description',
            'objectives',
            'proposed_solution',
            'technology_stack',
            'expected_outcome',
            'start_date',
            'expected_completion_date',
            'project_type',
            'team_member_details',
            'github_repo_url',
        ]
        widgets = {
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Clear, descriptive project title'}),
            'category': forms.Select(attrs={'class': 'form-select'}),
            'academic_year': forms.Select(attrs={'class': 'form-select'}),
            'domain': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Healthcare, EdTech, FinTech, Smart Campus'}),
            'problem_statement': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'objectives': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'proposed_solution': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'technology_stack': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Python, Django, PostgreSQL, Bootstrap 5, Chart.js'}),
            'expected_outcome': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'start_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'expected_completion_date': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'project_type': forms.Select(attrs={'class': 'form-select'}),
            'team_member_details': forms.Textarea(attrs={'class': 'form-control', 'rows': 2, 'placeholder': 'Names, roles, and responsibilities if Team Project'}),
            'github_repo_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://github.com/org/repo'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = ProjectCategory.objects.filter(is_active=True).select_related('academic_year')

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get('start_date')
        end = cleaned.get('expected_completion_date')
        if start and end and end <= start:
            self.add_error('expected_completion_date', 'Expected completion date must be after the start date.')
        return cleaned


class ProjectDocumentForm(forms.ModelForm):
    class Meta:
        model = ProjectDocument
        fields = ['document_type', 'phase', 'title', 'file', 'description']
        widgets = {
            'document_type': forms.Select(attrs={'class': 'form-select'}),
            'phase': forms.Select(attrs={'class': 'form-select'}),
            'title': forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Document title'}),
            'file': forms.FileInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
        }

    def __init__(self, *args, project=None, **kwargs):
        super().__init__(*args, **kwargs)
        if project:
            self.fields['phase'].queryset = project.phases.order_by('phase_number')
            self.fields['phase'].required = False


class ProjectCategoryForm(forms.ModelForm):
    class Meta:
        model = ProjectCategory
        fields = ['academic_year', 'name', 'description', 'is_active']
        widgets = {
            'academic_year': forms.Select(attrs={'class': 'form-select'}),
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 2}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class ProjectGitHubForm(forms.Form):
    github_repo_url = forms.URLField(
        required=False,
        widget=forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://github.com/username/repository'}),
    )
    github_last_commit_note = forms.CharField(
        required=False,
        max_length=255,
        label='Latest Commit / Activity Note',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Implemented user auth & phase tracker'}),
    )
    fetch_from_github = forms.BooleanField(
        required=False,
        initial=False,
        label='Attempt to fetch latest public commit timestamp from GitHub API',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )


class ProjectShowcaseForm(forms.ModelForm):
    class Meta:
        model = ProjectShowcase
        fields = ['tagline', 'highlight_summary', 'featured_image', 'demo_link', 'is_featured']
        widgets = {
            'tagline': forms.TextInput(attrs={'class': 'form-control'}),
            'highlight_summary': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'featured_image': forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
            'demo_link': forms.URLInput(attrs={'class': 'form-control'}),
            'is_featured': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
