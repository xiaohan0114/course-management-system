"""Legacy recovery URLs lead to administrator-assisted recovery."""
from flask import Blueprint, redirect, url_for

password_reset = Blueprint("password_reset", __name__, url_prefix="/password")


@password_reset.route("/forgot", methods=["GET", "POST"])
@password_reset.route("/reset", methods=["GET", "POST"])
@password_reset.route("/connect", methods=["GET", "POST"])
@password_reset.route("/verify", methods=["GET", "POST"])
def forgot():
    return redirect(url_for("account_pages.forgot_password"), code=303)
