from django.utils.cache import patch_cache_control, patch_vary_headers


def private_responses(get_response):
    """Keep account, token and personalized API responses out of shared caches."""

    def middleware(request):
        response = get_response(request)
        if request.path_info.startswith("/auth/") or "Authorization" in request.headers:
            patch_cache_control(response, private=True, no_store=True)
            patch_vary_headers(response, ("Authorization",))
        return response

    return middleware
