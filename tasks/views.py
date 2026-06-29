from django.shortcuts import render, get_object_or_404, redirect
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.urls import reverse
from users.models import Notification
from .models import Task, Comment, Attachment, ActivityLog, TaskDependency
from .forms import TaskForm, CommentForm, AttachmentForm, TaskDependencyForm
from projects.models import Project

from django.db.models import Q

@login_required
def task_list(request):
    tasks = Task.objects.filter(assignee=request.user).order_by('due_date')
    
    q = request.GET.get('q')
    status = request.GET.get('status')
    priority = request.GET.get('priority')
    
    if q:
        tasks = tasks.filter(Q(title__icontains=q) | Q(description__icontains=q))
    if status:
        tasks = tasks.filter(status=status)
    if priority:
        tasks = tasks.filter(priority=priority)
        
    return render(request, 'tasks/task_list.html', {'tasks': tasks})

@login_required
def task_detail(request, pk):
    task = get_object_or_404(Task, pk=pk)
    
    # Permission check
    if not (request.user.is_admin or request.user.is_manager or task.project.members.filter(user=request.user).exists()):
        messages.error(request, "You don't have access to this task.")
        return redirect('projects:project_list')

    if request.method == 'POST':
        if 'comment_submit' in request.POST:
            comment_form = CommentForm(request.POST)
            if comment_form.is_valid():
                comment = comment_form.save(commit=False)
                comment.task = task
                comment.author = request.user
                comment.save()
                
                ActivityLog.objects.create(
                    project=task.project, task=task, user=request.user,
                    action='COMMENTED', description=f"Added a comment: {comment.content[:30]}..."
                )
                
                # Notify assignee and reporter
                users_to_notify = set()
                if task.assignee and task.assignee != request.user:
                    users_to_notify.add(task.assignee)
                if task.reporter and task.reporter != request.user:
                    users_to_notify.add(task.reporter)
                
                for u in users_to_notify:
                    Notification.objects.create(
                        user=u,
                        message=f"{request.user.get_full_name() or request.user.username} commented on task '{task.title}'",
                        link=reverse('tasks:task_detail', args=[task.pk])
                    )
                
                messages.success(request, 'Comment added.')
                return redirect('tasks:task_detail', pk=task.pk)
        
        elif 'attachment_submit' in request.POST:
            attachment_form = AttachmentForm(request.POST, request.FILES)
            if attachment_form.is_valid():
                attachment = attachment_form.save(commit=False)
                attachment.task = task
                attachment.uploaded_by = request.user
                attachment.save()
                
                ActivityLog.objects.create(
                    project=task.project, task=task, user=request.user,
                    action='ATTACHED', description=f"Attached file: {attachment.filename}"
                )
                messages.success(request, 'File attached.')
                return redirect('tasks:task_detail', pk=task.pk)
                
        elif 'dependency_submit' in request.POST:
            dependency_form = TaskDependencyForm(request.POST, task=task)
            if dependency_form.is_valid():
                dependency = dependency_form.save(commit=False)
                dependency.task = task
                try:
                    dependency.save()
                    ActivityLog.objects.create(
                        project=task.project, task=task, user=request.user,
                        action='UPDATED', description=f"Added dependency on task: {dependency.depends_on.title}"
                    )
                    messages.success(request, 'Dependency added.')
                except Exception as e:
                    messages.error(request, 'Error adding dependency. Task might already depend on it.')
                return redirect('tasks:task_detail', pk=task.pk)
    else:
        comment_form = CommentForm()
        attachment_form = AttachmentForm()
        dependency_form = TaskDependencyForm(task=task)

    return render(request, 'tasks/task_detail.html', {
        'task': task,
        'comment_form': comment_form,
        'attachment_form': attachment_form,
        'dependency_form': dependency_form
    })


@login_required
def remove_dependency(request, dependency_id):
    dependency = get_object_or_404(TaskDependency, pk=dependency_id)
    task = dependency.task
    
    if not (request.user.is_admin or request.user.is_manager or task.project.members.filter(user=request.user).exists()):
        messages.error(request, "You don't have access to modify this task.")
        return redirect('projects:project_list')
        
    if request.method == 'POST':
        dependency.delete()
        ActivityLog.objects.create(
            project=task.project, task=task, user=request.user,
            action='UPDATED', description=f"Removed dependency on task: {dependency.depends_on.title}"
        )
        messages.success(request, 'Dependency removed.')
        
    return redirect('tasks:task_detail', pk=task.pk)

@login_required
def task_create(request):
    project_id = request.GET.get('project')
    project = None
    if project_id:
        project = get_object_or_404(Project, pk=project_id)

    if request.method == 'POST':
        form = TaskForm(request.POST, user=request.user, project=project)
        if form.is_valid():
            task = form.save(commit=False)
            task.reporter = request.user
            task.save()
            ActivityLog.objects.create(
                project=task.project, task=task, user=request.user,
                action='CREATED', description=f"Task created: {task.title}"
            )
            
            if task.assignee and task.assignee != request.user:
                Notification.objects.create(
                    user=task.assignee,
                    message=f"You have been assigned to a new task: '{task.title}'",
                    link=reverse('tasks:task_detail', args=[task.pk])
                )
                from .tasks import send_task_assignment_email
                send_task_assignment_email.delay(task.pk)
                
            messages.success(request, 'Task created successfully!')
            return redirect('projects:project_detail', pk=task.project.pk)
    else:
        form = TaskForm(user=request.user, project=project)
    
    return render(request, 'tasks/task_form.html', {'form': form, 'action': 'Create'})

@login_required
def task_update(request, pk):
    task = get_object_or_404(Task, pk=pk)
    
    if request.method == 'POST':
        form = TaskForm(request.POST, instance=task, user=request.user)
        if form.is_valid():
            form.save()
            ActivityLog.objects.create(
                project=task.project, task=task, user=request.user,
                action='UPDATED', description=f"Task updated: {task.title}"
            )
            messages.success(request, 'Task updated successfully!')
            return redirect('projects:project_detail', pk=task.project.pk)
    else:
        form = TaskForm(instance=task, user=request.user)
    
    return render(request, 'tasks/task_form.html', {'form': form, 'action': 'Update'})

@login_required
def project_kanban(request, project_id):
    project = get_object_or_404(Project, pk=project_id)
    # Basic permission check
    if not (request.user.is_admin or request.user.is_manager or project.members.filter(user=request.user).exists()):
        messages.error(request, "You don't have access to this project's Kanban board.")
        return redirect('projects:project_list')

    tasks = project.tasks.all()
    # Group tasks by status
    kanban_data = {
        'TODO': tasks.filter(status='TODO'),
        'IN_PROGRESS': tasks.filter(status='IN_PROGRESS'),
        'REVIEW': tasks.filter(status='REVIEW'),
        'DONE': tasks.filter(status='DONE'),
        'BLOCKED': tasks.filter(status='BLOCKED'),
    }
    
    return render(request, 'tasks/kanban.html', {'project': project, 'kanban_data': kanban_data})

@login_required
def project_calendar(request, project_id):
    project = get_object_or_404(Project, pk=project_id)
    if not (request.user.is_admin or request.user.is_manager or project.members.filter(user=request.user).exists()):
        messages.error(request, "You don't have access to this project's Calendar.")
        return redirect('projects:project_list')

    # We can pass tasks as JSON to the template for FullCalendar
    tasks = project.tasks.all()
    events = []
    for task in tasks:
        if task.due_date:
            # We use start_date if available, else due_date for both
            start = task.start_date.isoformat() if task.start_date else task.due_date.isoformat()
            end = task.due_date.isoformat()
            
            # Map status to colors
            color_map = {
                'TODO': '#6c757d',
                'IN_PROGRESS': '#0d6efd',
                'REVIEW': '#fd7e14',
                'DONE': '#198754',
                'BLOCKED': '#dc3545'
            }
            
            events.append({
                'id': task.pk,
                'title': task.title,
                'start': start,
                'end': end,
                'url': f"/tasks/{task.pk}/edit/",  # or task detail URL if implemented
                'backgroundColor': color_map.get(task.status, '#0d6efd'),
                'borderColor': color_map.get(task.status, '#0d6efd'),
            })
            
    import json
    events_json = json.dumps(events)
    
    return render(request, 'tasks/calendar.html', {'project': project, 'events_json': events_json})

@login_required
def project_gantt(request, project_id):
    project = get_object_or_404(Project, pk=project_id)
    if not (request.user.is_admin or request.user.is_manager or project.members.filter(user=request.user).exists()):
        messages.error(request, "You don't have access to this project's Gantt Chart.")
        return redirect('projects:project_list')

    tasks = project.tasks.all()
    gantt_tasks = []
    
    # We need to format the data for frappe-gantt
    for task in tasks:
        if task.start_date and task.due_date:
            dependencies = task.depends_on_set.all()
            dep_str = ", ".join([str(d.depends_on.pk) for d in dependencies])
            
            # Map status to progress for gantt representation
            progress = 0
            if task.status == 'IN_PROGRESS':
                progress = 50
            elif task.status == 'REVIEW':
                progress = 90
            elif task.status == 'DONE':
                progress = 100
                
            gantt_tasks.append({
                'id': str(task.pk),
                'name': task.title,
                'start': task.start_date.isoformat(),
                'end': task.due_date.isoformat(),
                'progress': progress,
                'dependencies': dep_str,
                'custom_class': f"status-{task.status.lower()}"
            })
            
    import json
    gantt_tasks_json = json.dumps(gantt_tasks)
    
    return render(request, 'tasks/gantt.html', {'project': project, 'gantt_tasks_json': gantt_tasks_json})

@require_POST
@login_required
def update_task_status(request):
    import json
    try:
        data = json.loads(request.body)
        task_id = data.get('task_id')
        new_status = data.get('status')
        
        task = get_object_or_404(Task, pk=task_id)
        # Assuming user has permission if they can view the board
        task.status = new_status
        task.save()
        
        ActivityLog.objects.create(
            project=task.project, task=task, user=request.user,
            action='STATUS_CHANGED', description=f"Status changed to {new_status}"
        )
        
        users_to_notify = set()
        if task.assignee and task.assignee != request.user:
            users_to_notify.add(task.assignee)
        if task.reporter and task.reporter != request.user:
            users_to_notify.add(task.reporter)
            
        for u in users_to_notify:
            Notification.objects.create(
                user=u,
                message=f"Status of task '{task.title}' was changed to {new_status}",
                link=reverse('tasks:task_detail', args=[task.pk])
            )
        
        return JsonResponse({'success': True})
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)}, status=400)
