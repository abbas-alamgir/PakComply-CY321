from django.urls import path

from . import views

urlpatterns = [
    path('data-stores', views.DataStoreList.as_view()),
    path('data-stores/<uuid:pk>', views.DataStoreDetail.as_view()),
    path('data-categories', views.DataCategoryList.as_view()),
    path('data-categories/<uuid:pk>', views.DataCategoryDetail.as_view()),
    path('activities', views.ActivityList.as_view()),
    path('activities/import-csv', views.ActivityImportView.as_view()),
    path('activities/<uuid:pk>', views.ActivityDetail.as_view()),
    path('ropa/export', views.RopaExportView.as_view()),
    path('vendors', views.VendorList.as_view()),
    path('vendors/<uuid:pk>', views.VendorDetail.as_view()),
    path('transfers', views.TransferList.as_view()),
    path('transfers/<uuid:pk>', views.TransferDetail.as_view()),
    path('policies', views.PolicyListView.as_view()),
    path('policies/<uuid:pk>', views.PolicyDetailView.as_view()),
    path('policies/<uuid:pk>/analyze', views.PolicyAnalyzeView.as_view()),
    path('policies/<uuid:pk>/analysis', views.PolicyAnalysisView.as_view()),
]
