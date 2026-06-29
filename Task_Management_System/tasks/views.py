import os
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Sum, Count
from projects.models import Project
from projects.views import get_user_project_role
from .models import Sprint, Task, TaskDependency, Comment, Attachment
from .forms import SprintForm, TaskForm, CommentForm, AttachmentForm, TaskDependencyForm
from notifications.helper import send_notification

@login_required(login_url='login')
def kanban_board(request, project_id):
    """View to display the interactive Kanban Board for a project"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)
    
    if not role:
        messages.error(request, "You do not have access to this project.")
        return redirect('project_list')

    # Optional filter by active sprint, or display all tasks
    active_sprint_id = request.GET.get('sprint_id')
    sprints = project.sprints.all()
    
    if active_sprint_id:
        tasks = project.tasks.filter(sprint_id=active_sprint_id)
        selected_sprint = get_object_or_404(Sprint, id=active_sprint_id)
    else:
        # Default to active sprint if available, else all tasks
        active_sprint = project.sprints.filter(is_active=True).first()
        if active_sprint:
            tasks = project.tasks.filter(sprint=active_sprint)
            selected_sprint = active_sprint
        else:
            tasks = project.tasks.all()
            selected_sprint = None

    todo_tasks = tasks.filter(status='To Do')
    in_progress_tasks = tasks.filter(status='In Progress')
    in_review_tasks = tasks.filter(status='In Review')
    done_tasks = tasks.filter(status='Done')

    context = {
        'project': project,
        'sprints': sprints,
        'selected_sprint': selected_sprint,
        'todo_tasks': todo_tasks,
        'in_progress_tasks': in_progress_tasks,
        'in_review_tasks': in_review_tasks,
        'done_tasks': done_tasks,
        'user_role': role,
        'is_manager': role in ['Administrator', 'Project Manager']
    }
    return render(request, 'tasks/kanban_board.html', context)


@login_required(login_url='login')
def task_detail(request, task_id):
    """Detailed workspace for a specific task (comments, attachments, dependencies, hours)"""
    task = get_object_or_404(Task, id=task_id)
    project = task.project
    role = get_user_project_role(request.user, project)

    if not role:
        messages.error(request, "You do not have access to this task.")
        return redirect('project_list')

    comments = task.comments.all()
    attachments = task.attachments.all()
    dependencies = task.dependencies.all()

    # Forms
    comment_form = CommentForm()
    attachment_form = AttachmentForm()
    dependency_form = TaskDependencyForm(task=task)

    if request.method == 'POST':
        action = request.POST.get('action')
        
        # Add Comment
        if action == 'add_comment':
            comment_form = CommentForm(request.POST)
            if comment_form.is_valid():
                comment = comment_form.save(commit=False)
                comment.task = task
                comment.author = request.user
                comment.save()
                
                # Notify assignee if it's someone else
                if task.assignee and task.assignee != request.user:
                    send_notification(
                        recipient=task.assignee,
                        message=f"{request.user.username} commented on task '{task.title}'",
                        sender=request.user,
                        url=f"/tasks/task/{task.id}/"
                    )
                messages.success(request, "Comment added.")
                return redirect('task_detail', task_id=task.id)

        # Upload Attachment
        elif action == 'upload_attachment':
            attachment_form = AttachmentForm(request.POST, request.FILES)
            if attachment_form.is_valid():
                attachment = attachment_form.save(commit=False)
                attachment.task = task
                attachment.uploaded_by = request.user
                attachment.filename = request.FILES['file'].name
                attachment.save()
                messages.success(request, "File attached successfully.")
                return redirect('task_detail', task_id=task.id)

    context = {
        'task': task,
        'project': project,
        'comments': comments,
        'attachments': attachments,
        'dependencies': dependencies,
        'comment_form': comment_form,
        'attachment_form': attachment_form,
        'dependency_form': dependency_form,
        'user_role': role,
        'is_manager': role in ['Administrator', 'Project Manager']
    }
    return render(request, 'tasks/task_detail.html', context)


@login_required(login_url='login')
def task_create(request, project_id):
    """Create a new task in the project (Managers/Admins only)"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)

    if role not in ['Administrator', 'Project Manager']:
        messages.error(request, "You do not have permission to create tasks.")
        return redirect('project_detail', project_id=project.id)

    if request.method == 'POST':
        form = TaskForm(request.POST, project=project)
        if form.is_valid():
            task = form.save(commit=False)
            task.project = project
            task.reporter = request.user
            task.save()

            # Notify assignee
            if task.assignee and task.assignee != request.user:
                send_notification(
                    recipient=task.assignee,
                    message=f"You have been assigned to task '{task.title}' in project '{project.name}'.",
                    sender=request.user,
                    url=f"/tasks/task/{task.id}/"
                )

            messages.success(request, f"Task '{task.title}' created.")
            return redirect('kanban_board', project_id=project.id)
    else:
        # Pre-select sprint if passed in query string
        sprint_id = request.GET.get('sprint_id')
        initial_data = {}
        if sprint_id:
            initial_data['sprint'] = sprint_id
        form = TaskForm(project=project, initial=initial_data)

    return render(request, 'tasks/task_form.html', {'form': form, 'project': project, 'title': 'Create Task'})


@login_required(login_url='login')
def task_edit(request, task_id):
    """Edit task details"""
    task = get_object_or_404(Task, id=task_id)
    project = task.project
    role = get_user_project_role(request.user, project)

    # Team members can edit task assignments/status, but we restrict full edit if necessary
    # For a simple system, we allow editing if they are member of the project
    if not role:
        messages.error(request, "You do not have access to this task.")
        return redirect('project_list')

    # Store old assignee to check if changed
    old_assignee = task.assignee

    if request.method == 'POST':
        form = TaskForm(request.POST, instance=task, project=project)
        if form.is_valid():
            updated_task = form.save()

            # Notify new assignee if changed
            if updated_task.assignee and updated_task.assignee != old_assignee and updated_task.assignee != request.user:
                send_notification(
                    recipient=updated_task.assignee,
                    message=f"You have been assigned to task '{updated_task.title}'.",
                    sender=request.user,
                    url=f"/tasks/task/{updated_task.id}/"
                )

            messages.success(request, "Task details updated.")
            return redirect('task_detail', task_id=task.id)
    else:
        form = TaskForm(instance=task, project=project)

    return render(request, 'tasks/task_form.html', {'form': form, 'project': project, 'task': task, 'title': 'Edit Task'})


@login_required(login_url='login')
def task_delete(request, task_id):
    """Delete a task (Managers/Admins only)"""
    task = get_object_or_404(Task, id=task_id)
    project = task.project
    role = get_user_project_role(request.user, project)

    if role not in ['Administrator', 'Project Manager']:
        messages.error(request, "You do not have permission to delete tasks.")
        return redirect('task_detail', task_id=task.id)

    if request.method == 'POST':
        title = task.title
        task.delete()
        messages.success(request, f"Task '{title}' deleted.")
        return redirect('kanban_board', project_id=project.id)

    return render(request, 'tasks/task_delete_confirm.html', {'task': task})


@login_required(login_url='login')
def update_task_status(request, task_id):
    """Endpoint to trigger quick status updates from Kanban board or detail pane"""
    task = get_object_or_404(Task, id=task_id)
    project = task.project
    role = get_user_project_role(request.user, project)

    if not role:
        messages.error(request, "Unauthorized access.")
        return redirect('project_list')

    if request.method == 'POST':
        new_status = request.POST.get('status')
        if new_status in dict(Task.STATUS_CHOICES):
            task.status = new_status
            task.save()
            
            # Notify reporter if status changed by assignee
            if task.reporter and task.reporter != request.user:
                send_notification(
                    recipient=task.reporter,
                    message=f"Task '{task.title}' status was updated to '{new_status}' by {request.user.username}.",
                    sender=request.user,
                    url=f"/tasks/task/{task.id}/"
                )
            
            messages.success(request, f"Task status updated to '{new_status}'.")
    
    return redirect(request.META.get('HTTP_REFERER', f"/tasks/board/{project.id}/"))


@login_required(login_url='login')
def add_dependency(request, task_id):
    """Add a block dependency between two tasks"""
    task = get_object_or_404(Task, id=task_id)
    project = task.project
    role = get_user_project_role(request.user, project)

    if not role:
        messages.error(request, "Unauthorized access.")
        return redirect('project_list')

    if request.method == 'POST':
        form = TaskDependencyForm(request.POST, task=task)
        if form.is_valid():
            dep = form.save(commit=False)
            dep.task = task
            dep.save()
            messages.success(request, "Dependency relationship added.")
        else:
            messages.error(request, "Failed to add dependency.")
            
    return redirect('task_detail', task_id=task.id)


@login_required(login_url='login')
def remove_dependency(request, dependency_id):
    """Remove a dependency relationship"""
    dep = get_object_or_404(TaskDependency, id=dependency_id)
    task = dep.task
    project = task.project
    role = get_user_project_role(request.user, project)

    if not role:
        messages.error(request, "Unauthorized access.")
        return redirect('project_list')

    dep.delete()
    messages.success(request, "Dependency relationship removed.")
    return redirect('task_detail', task_id=task.id)


@login_required(login_url='login')
def sprint_create(request, project_id):
    """Create a new sprint interval (Managers/Admins only)"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)

    if role not in ['Administrator', 'Project Manager']:
        messages.error(request, "You do not have permission to create Sprints.")
        return redirect('project_detail', project_id=project.id)

    if request.method == 'POST':
        form = SprintForm(request.POST)
        if form.is_valid():
            sprint = form.save(commit=False)
            sprint.project = project
            
            # If marked active, deactivate other sprints first
            if sprint.is_active:
                project.sprints.filter(is_active=True).update(is_active=False)
                
            sprint.save()
            messages.success(request, f"Sprint '{sprint.name}' created successfully.")
            return redirect('project_detail', project_id=project.id)
    else:
        form = SprintForm()

    return render(request, 'tasks/sprint_form.html', {'form': form, 'project': project})


@login_required(login_url='login')
def toggle_sprint_status(request, sprint_id):
    """Toggle a sprint's active state"""
    sprint = get_object_or_404(Sprint, id=sprint_id)
    project = sprint.project
    role = get_user_project_role(request.user, project)

    if role not in ['Administrator', 'Project Manager']:
        messages.error(request, "You do not have permission to manage Sprints.")
        return redirect('project_detail', project_id=project.id)

    if sprint.is_active:
        sprint.is_active = False
        sprint.save()
        messages.success(request, f"Sprint '{sprint.name}' deactivated.")
    else:
        # Deactivate all other sprints in project
        project.sprints.filter(is_active=True).update(is_active=False)
        sprint.is_active = True
        sprint.save()
        messages.success(request, f"Sprint '{sprint.name}' is now active.")

    return redirect('project_detail', project_id=project.id)


@login_required(login_url='login')
def reports(request, project_id):
    """Dashboard showing task velocity, members workload and a visual Gantt timeline"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)

    if not role:
        messages.error(request, "You do not have access to this project's reports.")
        return redirect('project_list')

    # Calculations for stats
    todo_count = project.tasks.filter(status='To Do').count()
    progress_count = project.tasks.filter(status='In Progress').count()
    review_count = project.tasks.filter(status='In Review').count()
    done_count = project.tasks.filter(status='Done').count()

    # Workload statistics (Tasks assigned per user)
    workload = User.objects.filter(project_memberships__project=project).annotate(
        task_count=Count('assigned_tasks', filter=models.Q(assigned_tasks__project=project)),
        total_est=Sum('assigned_tasks__estimated_hours', filter=models.Q(assigned_tasks__project=project))
    )

    # Gantt Chart Schedule Data (Tasks with start/end dates)
    scheduled_tasks = project.tasks.filter(start_date__isnull=False, due_date__isnull=False)

    context = {
        'project': project,
        'todo_count': todo_count,
        'progress_count': progress_count,
        'review_count': review_count,
        'done_count': done_count,
        'workload': workload,
        'scheduled_tasks': scheduled_tasks,
        'user_role': role,
        'is_manager': role in ['Administrator', 'Project Manager']
    }
    return render(request, 'projects/reports.html', context)
