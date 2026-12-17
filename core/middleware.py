from .permissions import current_employee


class CurrentEmployeeMiddleware:
    """Makes the signed-in person's Employee record available as ``request.employee``."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.employee = current_employee(request.user)
        return self.get_response(request)
