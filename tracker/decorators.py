from django.contrib.auth.decorators import user_passes_test


def admin_only(view_func):
    """Restrict view access to active superusers, redirecting others to /login/."""
    decorator = user_passes_test(
        lambda user: user.is_active and user.is_superuser,
        login_url='/login/',
    )
    return decorator(view_func)
