from django.urls import path

from . import views
from . import views_phase2 as v2

urlpatterns = [
    path('org/scope', views.ScopeView.as_view(), name='org-scope'),
    path('org/applicable-rules', views.ApplicableRulesView.as_view(), name='org-applicable-rules'),
    path('rulebook', views.RulebookView.as_view(), name='rulebook'),
    path('rules', views.RuleListView.as_view(), name='rule-list'),
    path('rules/<str:rule_id>', views.RuleDetailView.as_view(), name='rule-detail'),
    path('assessments', views.AssessmentListView.as_view(), name='assessment-list'),
    path('assessments/<uuid:pk>', views.AssessmentDetailView.as_view(), name='assessment-detail'),
    path('assessments/<uuid:pk>/complete', views.AssessmentCompleteView.as_view(), name='assessment-complete'),
    path('assessments/<uuid:pk>/questions', views.AssessmentQuestionsView.as_view(), name='assessment-questions'),
    path('assessments/<uuid:pk>/answers/<str:question_code>', views.AnswerView.as_view(), name='assessment-answer'),
    path('assessments/<uuid:pk>/evaluate', v2.EvaluateView.as_view(), name='assessment-evaluate'),
    path('assessments/<uuid:pk>/findings', v2.FindingListView.as_view(), name='assessment-findings'),
    path('assessments/<uuid:pk>/mismatches', v2.MismatchListView.as_view(), name='assessment-mismatches'),
    path('assessments/<uuid:pk>/recommendations', v2.RecommendationListView.as_view(),
         name='assessment-recommendations'),
    path('checklist', v2.ChecklistView.as_view(), name='checklist'),
    path('tasks', v2.TaskListView.as_view(), name='task-list'),
    path('tasks/<uuid:pk>', v2.TaskDetailView.as_view(), name='task-detail'),
    path('exceptions', v2.ExceptionListView.as_view(), name='exception-list'),
    path('exceptions/<uuid:pk>/approve', v2.ExceptionApproveView.as_view(), name='exception-approve'),
    path('documents', v2.DocumentListView.as_view(), name='document-list'),
    path('documents/<uuid:pk>', v2.DocumentDetailView.as_view(), name='document-detail'),
    path('documents/<uuid:pk>/approve', v2.DocumentApproveView.as_view(), name='document-approve'),
    path('documents/<uuid:pk>/accept', v2.DocumentAcceptView.as_view(), name='document-accept'),
]
