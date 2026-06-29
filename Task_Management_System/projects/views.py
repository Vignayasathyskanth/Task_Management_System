from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db.models import Q
from django.contrib.auth.models import User
from .models import Project, ProjectMember
from .forms import ProjectForm, ProjectMemberForm

def get_user_project_role(user, project):
    """Helper to retrieve a user's role within a project, respecting superuser/global admin roles"""
    if user.is_superuser:
        return 'Administrator'
    
    # Check global UserProfile role first
    try:
        if user.profile.is_administrator():
            return 'Administrator'
    except AttributeError:
        pass

    # Check project-specific role
    try:
        member = project.memberships.get(user=user)
        return member.role
    except ProjectMember.DoesNotExist:
        return None


@login_required(login_url='login')
def project_list(request):
    projects = Project.objects.all()

    return render(request, 'projects/project_list.html', {
        'projects': projects
    })


@login_required(login_url='login')
def project_create(request):
    """Create a new project (restricted to Administrators and Project Managers)"""
    # Permission check
    is_pm_or_admin = False
    try:
        if request.user.profile.is_administrator() or request.user.profile.is_project_manager() or request.user.is_superuser:
            is_pm_or_admin = True
    except AttributeError:
        if request.user.is_superuser:
            is_pm_or_admin = True

    if not is_pm_or_admin:
        messages.error(request, "You do not have permission to create projects.")
        return redirect('project_list')

    if request.method == 'POST':
        form = ProjectForm(request.POST)
        if form.is_valid():
            project = form.save(commit=False)
            project.created_by = request.user
            project.save()

            # Automatically add the creator as Project Manager
            role = 'Administrator' if request.user.is_superuser else 'Project Manager'
            ProjectMember.objects.create(project=project, user=request.user, role=role)

            messages.success(request, f"Project '{project.name}' created successfully.")
            return redirect('project_detail', project_id=project.id)
    else:
        form = ProjectForm()

    return render(request, 'projects/project_form.html', {'form': form, 'title': 'Create Project'})


@login_required(login_url='login')
def project_detail(request, project_id):
    """Detailed dashboard of a project, showing roadmap, stats, and sprints"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)

    if not role:
        messages.error(request, "You do not have access to this project.")
        return redirect('project_list')

    active_sprints = project.sprints.filter(is_active=True)
    backlog_tasks = project.tasks.filter(sprint__isnull=True)
    
    # Calculate stats
    total_tasks = project.tasks.count()
    done_tasks = project.tasks.filter(status='Done').count()
    in_progress_tasks = project.tasks.filter(status='In Progress').count()
    todo_tasks = project.tasks.filter(status='To Do').count()
    in_review_tasks = project.tasks.filter(status='In Review').count()

    progress = 0
    if total_tasks > 0:
        progress = int((done_tasks / total_tasks) * 100)

    context = {
        'project': project,
        'user_role': role,
        'active_sprints': active_sprints,
        'backlog_tasks': backlog_tasks,
        'total_tasks': total_tasks,
        'done_tasks': done_tasks,
        'in_progress_tasks': in_progress_tasks,
        'todo_tasks': todo_tasks,
        'in_review_tasks': in_review_tasks,
        'progress': progress,
        'is_manager': role in ['Administrator', 'Project Manager']
    }
    return render(request, 'projects/project_detail.html', context)


@login_required(login_url='login')
def project_edit(request, project_id):
    """Edit project configuration (Managers/Admins only)"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)

    if role not in ['Administrator', 'Project Manager']:
        messages.error(request, "You do not have permission to edit this project.")
        return redirect('project_detail', project_id=project.id)

    if request.method == 'POST':
        form = ProjectForm(request.POST, instance=project)
        if form.is_valid():
            form.save()
            messages.success(request, "Project details updated.")
            return redirect('project_detail', project_id=project.id)
    else:
        form = ProjectForm(instance=project)

    return render(request, 'projects/project_form.html', {'form': form, 'title': 'Edit Project', 'project': project})


@login_required(login_url='login')
def project_delete(request, project_id):
    """Delete project (Admins only)"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)

    if role != 'Administrator':
        messages.error(request, "Only Administrators can delete projects.")
        return redirect('project_detail', project_id=project.id)

    if request.method == 'POST':
        name = project.name
        project.delete()
        messages.success(request, f"Project '{name}' has been deleted.")
        return redirect('project_list')

    return render(request, 'projects/project_delete_confirm.html', {'project': project})


@login_required(login_url='login')
def project_members(request, project_id):
    """View and manage project memberships"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)

    if not role:
        messages.error(request, "You do not have access to this project's members.")
        return redirect('project_list')

    memberships = project.memberships.all()
    
    # Filter users who are not already project members for the add dropdown
    current_member_ids = memberships.values_list('user_id', flat=True)
    available_users = User.objects.exclude(id__in=current_member_ids)

    form = ProjectMemberForm()

    context = {
        'project': project,
        'memberships': memberships,
        'available_users': available_users,
        'form': form,
        'user_role': role,
        'is_manager': role in ['Administrator', 'Project Manager']
    }
    return render(request, 'projects/project_members.html', context)


@login_required(login_url='login')
def add_project_member(request, project_id):
    """Add a member to the project team"""
    project = get_object_or_404(Project, id=project_id)
    role = get_user_project_role(request.user, project)

    if role not in ['Administrator', 'Project Manager']:
        messages.error(request, "You do not have permission to manage members.")
        return redirect('project_members', project_id=project.id)

    if request.method == 'POST':
        form = ProjectMemberForm(request.POST)
        if form.is_valid():
            membership = form.save(commit=False)
            membership.project = project
            membership.save()
            
            # Send notification
            from notifications.helper import send_notification
            send_notification(
                recipient=membership.user,
                message=f"You have been added to the project '{project.name}' as '{membership.role}'.",
                sender=request.user,
                url=f"/projects/{project.id}/"
            )

            messages.success(request, f"Added {membership.user.username} to project.")
        else:
            messages.error(request, "Failed to add member. Make sure fields are valid.")
            
    return redirect('project_members', project_id=project.id)


@login_required(login_url='login')
def remove_project_member(request, member_id):
    """Remove a member from the project team"""
    membership = get_object_or_404(ProjectMember, id=member_id)
    project = membership.project
    role = get_user_project_role(request.user, project)

    if role not in ['Administrator', 'Project Manager']:
        messages.error(request, "You do not have permission to remove members.")
        return redirect('project_members', project_id=project.id)

    # Don't allow removing the last Administrator/Manager of the project
    if membership.role in ['Administrator', 'Project Manager'] and project.memberships.filter(role=membership.role).count() <= 1:
        messages.error(request, "Cannot remove the only remaining Manager/Administrator of this project.")
    else:
        username = membership.user.username
        membership.delete()
        messages.success(request, f"Removed {username} from the project.")
        
    return redirect('project_members', project_id=project.id)

@login_required(login_url='login')
def project_list(request):
    projects = Project.objects.all()

    return render(request, 'projects/project_list.html', {
        'projects': projects
    })