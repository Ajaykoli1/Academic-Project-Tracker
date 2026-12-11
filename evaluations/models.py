from decimal import Decimal
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class ProjectEvaluation(models.Model):
    """Structured 100-mark project evaluation rubric."""

    project = models.OneToOneField(
        'projects.Project',
        on_delete=models.CASCADE,
        related_name='evaluation',
    )
    evaluated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name='evaluations_done',
    )
    problem_identification = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('10.00'))],
        help_text='Max 10 marks',
    )
    creativity_innovation = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('15.00'))],
        help_text='Max 15 marks',
    )
    technical_implementation = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('25.00'))],
        help_text='Max 25 marks',
    )
    functionality_demo = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('20.00'))],
        help_text='Max 20 marks',
    )
    documentation_github = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('10.00'))],
        help_text='Max 10 marks',
    )
    presentation = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('10.00'))],
        help_text='Max 10 marks',
    )
    individual_understanding = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('10.00'))],
        help_text='Max 10 marks',
    )
    total_marks = models.DecimalField(
        max_digits=5,
        decimal_places=2,
        default=Decimal('0.00'),
        validators=[MinValueValidator(Decimal('0.00')), MaxValueValidator(Decimal('100.00'))],
    )
    remarks = models.TextField(blank=True)
    is_published = models.BooleanField(default=False, db_index=True)
    evaluated_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at']

    def compute_total(self):
        return (
            self.problem_identification
            + self.creativity_innovation
            + self.technical_implementation
            + self.functionality_demo
            + self.documentation_github
            + self.presentation
            + self.individual_understanding
        )

    def scores_dict(self):
        return {
            'problem_identification': float(self.problem_identification),
            'creativity_innovation': float(self.creativity_innovation),
            'technical_implementation': float(self.technical_implementation),
            'functionality_demo': float(self.functionality_demo),
            'documentation_github': float(self.documentation_github),
            'presentation': float(self.presentation),
            'individual_understanding': float(self.individual_understanding),
            'total_marks': float(self.total_marks),
        }

    def save(self, *args, **kwargs):
        self.total_marks = self.compute_total()
        super().save(*args, **kwargs)

    @property
    def grade(self):
        t = float(self.total_marks)
        if t >= 90:
            return 'O (Outstanding)'
        if t >= 80:
            return 'A+ (Excellent)'
        if t >= 70:
            return 'A (Very Good)'
        if t >= 60:
            return 'B+ (Good)'
        if t >= 50:
            return 'B (Satisfactory)'
        return 'C (Needs Improvement)'

    def __str__(self):
        return f'{self.project.project_id} - {self.total_marks}/100'


class EvaluationAudit(models.Model):
    """Audit trail whenever evaluation marks are created or updated."""

    evaluation = models.ForeignKey(
        ProjectEvaluation,
        on_delete=models.CASCADE,
        related_name='audit_history',
    )
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    previous_scores = models.JSONField(default=dict)
    new_scores = models.JSONField(default=dict)
    previous_total = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    new_total = models.DecimalField(max_digits=5, decimal_places=2)
    change_note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f'Evaluation Audit for {self.evaluation.project.project_id} ({self.new_total})'
