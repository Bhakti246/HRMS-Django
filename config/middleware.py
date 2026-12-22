import os


class ContentSecurityPolicyReportOnlyMiddleware:
    """Opt-in CSP report-only header while legacy inline handlers are removed."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if os.environ.get("DJANGO_CSP_REPORT_ONLY", "false").lower() in {"1", "true", "yes", "on"}:
            response["Content-Security-Policy-Report-Only"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self'; "
                "script-src 'self'; font-src 'self'; object-src 'none'; "
                "base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
            )
        return response
