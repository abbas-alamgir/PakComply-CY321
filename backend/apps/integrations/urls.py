from rest_framework.routers import SimpleRouter

from .views import IntegrationViewSet

router = SimpleRouter(trailing_slash=False)
router.register('integrations', IntegrationViewSet, basename='integration')

urlpatterns = router.urls
