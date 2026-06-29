from django.urls import path
from . import views

app_name = 'tasks'

urlpatterns = [
    path('', views.task_list, name='task_list'),
    path('create/', views.task_create, name='task_create'),
    path('<int:pk>/', views.task_detail, name='task_detail'),
    path('<int:pk>/edit/', views.task_update, name='task_update'),
    path('project/<int:project_id>/kanban/', views.project_kanban, name='project_kanban'),
    path('project/<int:project_id>/calendar/', views.project_calendar, name='project_calendar'),
    path('project/<int:project_id>/gantt/', views.project_gantt, name='project_gantt'),
    path('dependency/<int:dependency_id>/remove/', views.remove_dependency, name='remove_dependency'),
    path('api/update_status/', views.update_task_status, name='update_task_status'),
]
