from django.urls import path

from . import views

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
]
