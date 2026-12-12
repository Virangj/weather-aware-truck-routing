"""Dev-only permissive CORS middleware.

The assessment is demoed locally (Vite dev server on :5173 calling the
Django API on :8000, or the built frontend served from any static host).
For a real deployment this should be replaced with an allow-list.

It also answers CORS preflight (OPTIONS) requests directly: without this,
a cross-origin POST with a JSON body — e.g. the Vercel frontend calling
the Render backend — fails before it ever reaches the view, because the
view only accepts POST and would answer the preflight with 405.
"""


from django.http import HttpResponse


class DevCorsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == "OPTIONS":
            response = HttpResponse(status=200)
        else:
            response = self.get_response(request)
        response["Access-Control-Allow-Origin"] = "*"
        response["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        response["Access-Control-Allow-Headers"] = "Content-Type"
        return response
