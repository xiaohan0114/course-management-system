from secrets import compare_digest, token_urlsafe

from flask import Blueprint, flash, jsonify, redirect, render_template, request, session, url_for

from routes.auth import get_profile, login_account, logout, validate_username


account_pages = Blueprint("account_pages", __name__)


@account_pages.before_request
def check_form_token():
    if request.method != "POST":
        return

    if not valid_form_token():
        retry_endpoint = request.endpoint
        if retry_endpoint == "account_pages.sign_out":
            retry_endpoint = "account_pages.profile"
        return render_template(
            "account.html",
            title="表單已失效",
            error="請重新開啟頁面後再送出表單。",
            retry_url=url_for(retry_endpoint),
        ), 400


def valid_form_token():
    expected = session.get("account_form_token")
    submitted = request.form.get("csrf_token", "")
    return bool(expected) and compare_digest(expected.encode(), submitted.encode())


@account_pages.after_request
def prevent_account_page_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def form_token():
    if "account_form_token" not in session:
        session["account_form_token"] = token_urlsafe(32)
    return session["account_form_token"]


def account_form(title, submit, destination, fields):
    values = {}
    error = None
    status = 200
    if request.method == "POST":
        result, status = submit(request.form)
        if 200 <= status < 300:
            role = result.get_json().get("data", {}).get("role")
            destination = {
                "student": "portal.search",
                "system_admin": "system_admin.accounts",
                "course_manager": "course_management.courses",
            }.get(role, destination)
            return redirect(url_for(destination), code=303), 303
        error = result.get_json()["message"]
        values = {
            name: request.form.get(name, "")
            for name, _, field_type, _, _ in fields
            if field_type != "password"
        }

    return render_template(
        "account.html", title=title, fields=fields, values=values,
        csrf_token=form_token(), error=error,
    ), status


def login_user(data):
    username = data.get("username", "").strip()
    is_valid, message = validate_username(username)
    if not is_valid:
        return jsonify({"message": message}), 400
    return login_account(data)


USERNAME = ("username", "帳號", "text", "username", 50)


@account_pages.route("/login", methods=["GET", "POST"])
def sign_in():
    if request.method == "GET":
        return redirect(url_for("portal.search"), code=303)

    response, status = account_form("登入", login_user, "account_pages.profile", (
        USERNAME,
        ("password", "密碼", "password", "current-password", 128),
    ))
    if status >= 400:
        if status == 401:
            flash("帳號或密碼錯誤。", "login-error")
        else:
            flash("登入資料格式錯誤，請確認帳號後再試一次。", "error")
        return redirect(url_for("portal.search"), code=303)
    return response, status


@account_pages.get("/account")
def profile():
    result, status = get_profile()
    data = result.get_json()
    if status in (401, 403):
        flash(data["message"])
        return redirect(url_for("account_pages.sign_in"))
    if status != 200:
        return render_template(
            "account.html", title="我的帳號", error=data["message"],
            retry_url=url_for("account_pages.profile"),
        ), status
    return render_template(
        "account.html", title="我的帳號", profile=data["data"],
        csrf_token=form_token(),
    )


@account_pages.post("/logout")
def sign_out():
    logout()
    flash("已登出。")
    return redirect(url_for("account_pages.sign_in"), code=303)
