from django.urls import path

from api.urls import api
from core.dashboard import dashboard


urlpatterns = [
    path("", dashboard, name="dashboard"),
    path("dashboard/", dashboard, name="market-dashboard"),
    path("api/v1/", api.urls),
]


handler404 = "api.errors.not_found"
handler500 = "api.errors.server_error"
handler400 = "api.errors.bad_request"
handler403 = "api.errors.forbidden"