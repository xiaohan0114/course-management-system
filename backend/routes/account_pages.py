from secrets import compare_digest, token_urlsafe

from flask import Blueprint, flash, redirect, render_template, request, session, url_for

from db import get_db
from recovery_codes import request_reset, reset_password
from routes.auth import get_profile, login_account, logout, validate_username


account_pages = Blueprint("account_pages", __name__)
STAFF_HOME = {"system_admin": "admin.accounts", "course_manager": "management.courses"}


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
            if request.endpoint == "account_pages.sign_in":
                profile, status = get_profile()
                if status == 200:
                    destination = STAFF_HOME.get(profile.get_json()["data"].get("role"), destination)
            return redirect(url_for(destination), code=303)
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


USERNAME = ("username", "帳號", "text", "username", 50)


@account_pages.route("/login", methods=["GET", "POST"])
def sign_in():
    return account_form("登入", login_account, "account_pages.profile", (
        USERNAME,
        ("password", "密碼", "password", "current-password", 128),
    ))


@account_pages.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    username = request.form.get("username", "").strip()
    error = None
    if request.method == "POST":
        valid, error = validate_username(username)
        if valid:
            request_reset(get_db(), username)
            session["recovery_username"] = username
            flash("若帳號已啟用，系統已受理申請。請聯絡管理人員核對身分並取得驗證碼。")
            return redirect(url_for("account_pages.reset"), code=303)
    return render_template(
        "account.html", title="忘記密碼", fields=(USERNAME,), values={"username": username},
        csrf_token=form_token(), error=error, submit_label="申請重設密碼",
        hint="請輸入學號或管理帳號。送出後，請在 24 小時內聯絡管理人員核對身分。",
    )


@account_pages.route("/reset-password", methods=["GET", "POST"])
def reset():
    username = request.form.get("username", session.get("recovery_username", "")).strip()
    error = None
    if request.method == "POST":
        error = reset_password(get_db(), username, request.form.get("code", ""),
                               request.form.get("new_password", ""), request.form.get("confirm_password", ""))
        if not error:
            session.clear()
            flash("密碼已重設，請用新密碼登入。")
            return redirect(url_for("portal.search"), code=303)
    return render_template(
        "account.html", title="重設密碼", csrf_token=form_token(), error=error,
        values={"username": username}, submit_label="確認重設密碼",
        hint="驗證碼核發後 15 分鐘內有效，限用一次。新密碼至少 8 個字元，須含英文大寫與小寫字母。",
        fields=(USERNAME, ("code", "一次性驗證碼", "text", "one-time-code", 24),
                ("new_password", "新密碼", "password", "new-password", 128),
                ("confirm_password", "再次輸入新密碼", "password", "new-password", 128)),
    )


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
