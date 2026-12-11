from django import forms
from .models import AcademicYear, Department, FacultyMentor, StudentProfile


class FacultyMentorForm(forms.ModelForm):
    class Meta:
        model = FacultyMentor
        fields = ['name', 'email', 'phone', 'department', 'designation', 'specialization', 'is_active']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'phone': forms.TextInput(attrs={'class': 'form-control'}),
            'department': forms.Select(attrs={'class': 'form-select'}),
            'designation': forms.TextInput(attrs={'class': 'form-control'}),
            'specialization': forms.TextInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }


class BulkStudentImportForm(forms.Form):
    excel_file = forms.FileField(
        label='Upload Excel File (.xlsx)',
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': '.xlsx'}),
    )
    auto_approve = forms.BooleanField(
        required=False,
        initial=True,
        label='Automatically approve imported student accounts',
        widget=forms.CheckboxInput(attrs={'class': 'form-check-input'}),
    )

    def clean_excel_file(self):
        f = self.cleaned_data['excel_file']
        if not f.name.lower().endswith('.xlsx'):
            raise forms.ValidationError('Please upload a valid .xlsx Excel file.')
        if f.size > 10 * 1024 * 1024:
            raise forms.ValidationError('File size must be under 10 MB.')
        return f


class StudentProfileUpdateForm(forms.ModelForm):
    profile_picture = forms.ImageField(
        required=False,
        widget=forms.FileInput(attrs={'class': 'form-control', 'accept': 'image/*'}),
    )

    class Meta:
        model = StudentProfile
        fields = ['mobile_number', 'github_url', 'linkedin_url', 'bio']
        widgets = {
            'mobile_number': forms.TextInput(attrs={'class': 'form-control'}),
            'github_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://github.com/username'}),
            'linkedin_url': forms.URLInput(attrs={'class': 'form-control', 'placeholder': 'https://linkedin.com/in/username'}),
            'bio': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
