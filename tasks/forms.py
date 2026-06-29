from django import forms
from .models import Task, Comment, Attachment, TaskDependency
from projects.models import Project

class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = ['project', 'title', 'description', 'priority', 'status', 'assignee', 'start_date', 'due_date', 'estimated_time_hours']
        widgets = {
            'start_date': forms.DateInput(attrs={'type': 'date'}),
            'due_date': forms.DateInput(attrs={'type': 'date'}),
        }

    def __init__(self, *args, **kwargs):
        user = kwargs.pop('user', None)
        project = kwargs.pop('project', None)
        super().__init__(*args, **kwargs)
        
        # If project is passed, make it read-only or hidden, but for now just filter choices
        if project:
            self.fields['project'].initial = project
            self.fields['project'].queryset = Project.objects.filter(pk=project.pk)
        
        # We can further restrict assignee to project members, but we'll leave it open for now

class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ['content']
        widgets = {
            'content': forms.Textarea(attrs={'rows': 3, 'placeholder': 'Write a comment...'}),
        }

class AttachmentForm(forms.ModelForm):
    class Meta:
        model = Attachment
        fields = ['file']
        
class TaskDependencyForm(forms.ModelForm):
    class Meta:
        model = TaskDependency
        fields = ['depends_on']
        widgets = {
            'depends_on': forms.Select(attrs={'class': 'form-select'})
        }
        
    def __init__(self, *args, **kwargs):
        task = kwargs.pop('task', None)
        super().__init__(*args, **kwargs)
        if task:
            # Can't depend on itself or tasks from other projects
            self.fields['depends_on'].queryset = Task.objects.filter(
                project=task.project
            ).exclude(pk=task.pk)
