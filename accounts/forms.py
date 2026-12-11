from django import forms
from django.contrib.auth.password_validation import validate_password
from students.models import AcademicYear, Department, FacultyMentor, StudentProfile
from .models import User


class StudentRegistrationForm(forms.Form):
    full_name = forms.CharField(
        max_length=150,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enter your full name'}),
    )
    enrollment_number = forms.CharField(
        max_length=50,
        label='Student ID / Enrollment Number',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. STU2026CSE001'}),
    )
    email = forms.EmailField(
        label='College Email',
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'student@university.edu'}),
    )
    mobile_number = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': '10-digit mobile number'}),
    )
    academic_year = forms.ModelChoiceField(
        queryset=AcademicYear.objects.filter(is_active=True),
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    semester = forms.IntegerField(
        min_value=1,
        max_value=8,
        widget=forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 8}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True),
        label='Branch / Department',
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    section = forms.CharField(
        max_length=20,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. A'}),
    )
    batch = forms.CharField(
        max_length=30,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. 2024-2028'}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Create a strong password'}),
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Confirm your password'}),
    )

    def clean_enrollment_number(self):
        enr = self.cleaned_data['enrollment_number'].strip().upper()
        if StudentProfile.objects.filter(enrollment_number__iexact=enr).exists() or User.objects.filter(username__iexact=enr).exists():
            raise forms.ValidationError('A student with this Enrollment Number / Student ID already exists.')
        return enr

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this college email address is already registered.')
        return email

    def clean_section(self):
        return self.cleaned_data['section'].strip().upper()

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get('password')
        confirm = cleaned.get('confirm_password')
        if password and confirm and password != confirm:
            self.add_error('confirm_password', 'Passwords do not match.')
        if password:
            validate_password(password)
        return cleaned


class StudentLoginForm(forms.Form):
    identifier = forms.CharField(
        label='Enrollment Number or College Email',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Enrollment ID or College Email'}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Enter your password'}),
    )


class FacultyLoginForm(forms.Form):
    username = forms.CharField(
        label='Faculty Username or Email',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Faculty username or email'}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Enter faculty password'}),
    )


class AdminLoginForm(forms.Form):
    username = forms.CharField(
        label='Admin Username or Email',
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Admin username or email'}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Enter admin password'}),
    )


class AdminCreateFacultyForm(forms.Form):
    """Form restricted strictly to Admin for creating Faculty accounts."""

    full_name = forms.CharField(
        max_length=120,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Dr. Ananya Verma'}),
    )
    username = forms.CharField(
        max_length=80,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. faculty_ananya'}),
    )
    email = forms.EmailField(
        widget=forms.EmailInput(attrs={'class': 'form-control', 'placeholder': 'faculty@university.edu'}),
    )
    phone = forms.CharField(
        max_length=20,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'Contact number'}),
    )
    department = forms.ModelChoiceField(
        queryset=Department.objects.filter(is_active=True),
        required=False,
        widget=forms.Select(attrs={'class': 'form-select'}),
    )
    designation = forms.CharField(
        max_length=120,
        initial='Assistant Professor',
        widget=forms.TextInput(attrs={'class': 'form-control'}),
    )
    specialization = forms.CharField(
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': 'e.g. Machine Learning, Cloud Computing'}),
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Initial password (min 8 chars)'}),
    )
    confirm_password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': 'Confirm initial password'}),
    )

    def clean_username(self):
        uname = self.cleaned_data['username'].strip().lower()
        if User.objects.filter(username__iexact=uname).exists():
            raise forms.ValidationError('This username is already in use.')
        return uname

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('A user account with this email already exists.')
        if FacultyMentor.objects.filter(email__iexact=email, user__isnull=False).exists():
            raise forms.ValidationError('A faculty account with this email already exists.')
        return email

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get('password')
        confirm = cleaned.get('confirm_password')
        if password and confirm and password != confirm:
            self.add_error('confirm_password', 'Passwords do not match.')
        if password:
            validate_password(password)
        return cleaned


class StudentProfileEditForm(forms.ModelForm):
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
