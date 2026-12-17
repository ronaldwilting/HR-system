from django.conf import settings

from .permissions import is_hr, is_manager


def roles(request):
    employee = getattr(request, "employee", None)
    return {
        "current_employee": employee,
        "user_is_hr": is_hr(employee),
        "user_is_manager": is_manager(employee),
        "user_is_admin": request.user.is_authenticated and request.user.is_superuser,
        "dev_login_enabled": settings.DEV_LOGIN_ENABLED,
    }
