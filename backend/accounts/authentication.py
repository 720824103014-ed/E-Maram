from rest_framework.authentication import SessionAuthentication


class CookieSessionAuthentication(SessionAuthentication):
    """Session authentication that returns 401 instead of 403 when unauthenticated."""

    def authenticate_header(self, request):
        return "Session"
