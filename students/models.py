from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class AcademicYear(models.Model):
    """Represents the 4 academic years of the One Student, One Project initiative."""

    name = models.CharField(max_length=50, unique=True)
    year_number = models.PositiveSmallIntegerField(
        unique=True,
        validators=[MinValueValidator(1), MaxValueValidator(4)],
    )
    code = models.CharField(max_length=10, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['year_number']

    def __str__(self):
        return self.name


class Department(models.Model):
    """Academic department / branch."""

    name = models.CharField(max_length=120, unique=True)
    code = models.CharField(max_length=20, unique=True, db_index=True)
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.code} - {self.name}'


class Section(models.Model):
    """Class section within an academic year and department."""

    name = models.CharField(max_length=20)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.CASCADE, related_name='sections')
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name='sections')

    class Meta:
        ordering = ['academic_year__year_number', 'department__code', 'name']
        unique_together = ('name', 'academic_year', 'department')

    def __str__(self):
        return f'{self.department.code} - {self.academic_year.code} - Sec {self.name}'


class FacultyMentor(models.Model):
    """Faculty mentor account linked to a Faculty User and assigned to guide students/projects."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='faculty_profile',
    )
    name = models.CharField(max_length=120, db_index=True)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='mentors',
    )
    designation = models.CharField(max_length=120, default='Assistant Professor')
    specialization = models.CharField(max_length=200, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.name} ({self.department.code if self.department else "General"})'


class StudentProfile(models.Model):
    """Comprehensive student profile linked to User account."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='student_profile',
    )
    enrollment_number = models.CharField(max_length=50, unique=True, db_index=True)
    full_name = models.CharField(max_length=150, db_index=True)
    mobile_number = models.CharField(max_length=20)
    academic_year = models.ForeignKey(AcademicYear, on_delete=models.PROTECT, related_name='students')
    semester = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(8)],
        db_index=True,
    )
    department = models.ForeignKey(Department, on_delete=models.PROTECT, related_name='students')
    section = models.ForeignKey(
        Section,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='students',
    )
    section_label = models.CharField(max_length=20, blank=True, db_index=True)
    batch = models.CharField(max_length=30, db_index=True)
    assigned_mentor = models.ForeignKey(
        FacultyMentor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='mentees',
    )
    allow_multiple_projects = models.BooleanField(default=False)
    github_url = models.URLField(blank=True)
    linkedin_url = models.URLField(blank=True)
    bio = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['enrollment_number']
        indexes = [
            models.Index(fields=['academic_year', 'department', 'section_label']),
        ]

    @property
    def display_section(self):
        if self.section:
            return self.section.name
        return self.section_label or '-'

    @property
    def approval_status(self):
        return self.user.approval_status

    def __str__(self):
        return f'{self.full_name} ({self.enrollment_number})'
