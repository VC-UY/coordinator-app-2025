from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import (
    ManagerViewSet, WorkflowViewSet, TaskViewSet, SystemHealthView, 
    WorkflowStatusView, VolunteerStatusView, TaskPerformanceView,
    ResourceUtilizationView
)
from .availability_views import AvailabilityPredictionsView, AvailabilityProbeNowView
from .experiment_export import ExperimentExportView

router = DefaultRouter()
router.register(r'managers', ManagerViewSet, basename='manager')
router.register(r'workflows', WorkflowViewSet, basename='workflow')
router.register(r'tasks', TaskViewSet, basename='task')

urlpatterns = [
    path('system-health/', SystemHealthView.as_view(), name='system-health'),
    path('analytics/workflows_by_status/', WorkflowStatusView.as_view(), name='workflows-by-status'),
    path('analytics/volunteers_by_status/', VolunteerStatusView.as_view(), name='volunteers-by-status'),
    path('analytics/task_performance/', TaskPerformanceView.as_view(), name='task-performance'),
    path('analytics/resource_utilization/', ResourceUtilizationView.as_view(), name='resource-utilization'),
    path('availability-predictions/', AvailabilityPredictionsView.as_view(), name='availability-predictions'),
    path('availability-predictions/probe/', AvailabilityProbeNowView.as_view(), name='availability-probe-now'),
    path('experiments/export.zip', ExperimentExportView.as_view(), name='experiment-export-zip'),
]
urlpatterns += router.urls 