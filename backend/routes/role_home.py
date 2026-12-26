from flask import Blueprint, abort, redirect, url_for

from authz import current_user


role_home = Blueprint("role_home", __name__)


@role_home.get("/manager/")
def manager_home():
    user = current_user()
    if user is None:
        return redirect(url_for("account_pages.sign_in"))
    if user["role"] != "course_manager":
        abort(403)
    return redirect(url_for("course_management.courses"), code=303)
