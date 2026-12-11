from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Q
from django.shortcuts import get_object_or_404, redirect, render

from accounts.decorators import admin_required
from audit.utils import log_audit
from notifications.models import notify_user
from projects.models import Project

from .forms import ProjectEvaluationForm
from .models import EvaluationAudit, ProjectEvaluation


@login_required
def evaluation_list_view(request):
    """Admin/Faculty evaluation scoreboard or Student's own published evaluation result."""
    if request.user.is_staff_reviewer:
        evals = ProjectEvaluation.objects.select_related(
            'project__student__academic_year',
            'project__student__department',
            'evaluated_by',
        ).order_by('-updated_at')
        avg_score = evals.aggregate(avg=Avg('total_marks'))['avg'] or 0
        unevaluated_projects = Project.objects.filter(
            evaluation__isnull=True
        ).exclude(status__in=[Project.STATUS_DRAFT, Project.STATUS_REJECTED]).select_related('student')
        return render(
            request,
            'evaluations/admin_evaluation_list.html',
            {
                'evaluations': evals,
                'avg_score': round(float(avg_score), 2),
                'unevaluated_projects': unevaluated_projects,
            },
        )

    student = request.user.student_profile
    evals = ProjectEvaluation.objects.filter(
        Q(project__student=student) | Q(project__team_members__student=student),
        is_published=True,
    ).distinct().select_related('project', 'evaluated_by')
    return render(request, 'evaluations/student_evaluation_list.html', {'evaluations': evals})


@admin_required
def evaluation_manage_view(request, project_id):
    """Section 17: Enter or update 100-mark project evaluation with immutable EvaluationAudit."""
    project = get_object_or_404(Project.objects.select_related('student__user'), project_id=project_id)
    existing = getattr(project, 'evaluation', None)
    prev_scores = existing.scores_dict() if existing else {}
    prev_total = existing.total_marks if existing else None

    form = ProjectEvaluationForm(request.POST or None, instance=existing)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            ev = form.save(commit=False)
            ev.project = project
            ev.evaluated_by = request.user
            ev.save()

            EvaluationAudit.objects.create(
                evaluation=ev,
                changed_by=request.user,
                previous_scores=prev_scores,
                new_scores=ev.scores_dict(),
                previous_total=prev_total,
                new_total=ev.total_marks,
                change_note=form.cleaned_data.get('change_note', '') or ('Updated evaluation' if existing else 'Initial evaluation'),
            )

        log_audit(
            request.user,
            'PROJECT_EVALUATED',
            f'Evaluated {project.project_id}: {ev.total_marks}/100 (Published={ev.is_published}).',
            'ProjectEvaluation',
            ev.id,
            request=request,
        )
        if ev.is_published:
            notify_user(
                project.student.user,
                title='Project Evaluation Published',
                message=f'Your project {project.project_id} has been evaluated ({ev.total_marks}/100 - {ev.grade}).',
                category='EVALUATION',
                link_url='/evaluations/',
                sender=request.user,
                send_email_copy=True,
            )
        messages.success(request, f'Evaluation saved for {project.project_id}: {ev.total_marks}/100.')
        return redirect(request.POST.get('next') or f'/students/admin/student/{project.student.id}/')

    audit_history = existing.audit_history.select_related('changed_by').order_by('-created_at') if existing else []
    return render(
        request,
        'evaluations/evaluation_form.html',
        {'project': project, 'form': form, 'existing': existing, 'audit_history': audit_history},
    )
