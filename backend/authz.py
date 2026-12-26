from functools import wraps

from flask import abort, g

from routes.auth import get_profile


def current_user():
    """Return the database-validated account for this request."""
    if not hasattr(g, "authz_user"):
        response, status = get_profile()
        if status >= 500:
            abort(status)
        g.authz_user = response.get_json().get("data") if status == 200 else None
    return g.authz_user


def role_required(*roles):
    def decorate(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None:
                abort(401)
            if user.get("role") not in roles:
                abort(403)
            g.current_user = user
            return view(*args, **kwargs)
        return wrapped
    return decorate
