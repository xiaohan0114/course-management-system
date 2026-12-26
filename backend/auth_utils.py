
import os
import string
import sys

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)


# ==========================================
# 1. 密碼安全設定
# ==========================================

MAX_PASSWORD_LENGTH = 128

PASSWORD_HASH_METHOD = "scrypt:32768:8:3"

PASSWORD_SALT_LENGTH = 16

LOCAL_TEST_PASSWORDS = (
    sys.platform == "win32"
    and os.getenv("ALLOW_LOCAL_TEST_PASSWORDS") == "1"
)

ALLOWED_PASSWORD_CHARACTERS = (
    string.ascii_letters
    + string.digits
    + string.punctuation
)


# ==========================================
# 2. 驗證密碼格式
# ==========================================

def validate_password(password):

    # 確認密碼為字串
    if not isinstance(password, str):
        return False, "密碼格式錯誤"

    # 確認密碼不為空白
    if not password.strip():
        return False, "密碼不得為空白"

    # Windows-only local simulation mode; never enabled on PythonAnywhere/Linux.
    if LOCAL_TEST_PASSWORDS and len(password) == 6 and password.isascii() and password.isdigit():
        return True, "本機測試密碼格式正確"

    # 確認密碼最大長度
    if len(password) > MAX_PASSWORD_LENGTH:
        return False, (
            f"密碼不得超過 {MAX_PASSWORD_LENGTH} 個字元"
        )

    # 確認密碼僅包含允許的字元
    if any(
        char not in ALLOWED_PASSWORD_CHARACTERS
        for char in password
    ):
        return False, "密碼僅允許英文字母、數字及特殊符號"

    # 必須包含英文大寫
    if not any(
        char in string.ascii_uppercase
        for char in password
    ):
        return False, "密碼必須包含至少一個英文大寫字母"

    # 必須包含英文小寫
    if not any(
        char in string.ascii_lowercase
        for char in password
    ):
        return False, "密碼必須包含至少一個英文小寫字母"

    # 不強制包含數字

    return True, "密碼格式正確"


# ==========================================
# 3. 產生密碼雜湊值
# ==========================================

def hash_password(password):

    # 驗證密碼格式
    is_valid, message = validate_password(password)

    if not is_valid:
        raise ValueError(message)

    # 產生具有隨機鹽值的密碼雜湊
    password_hash = generate_password_hash(
        password,
        method=PASSWORD_HASH_METHOD,
        salt_length=PASSWORD_SALT_LENGTH
    )

    return password_hash


# ==========================================
# 4. 驗證使用者密碼
# ==========================================

def verify_password(password_hash, password):

    # 確認雜湊值格式
    if not isinstance(password_hash, str):
        return False

    # 確認密碼格式
    if not isinstance(password, str):
        return False

    # 防止空白資料
    if not password_hash or not password.strip():
        return False

    # 限制密碼最大長度
    if len(password) > MAX_PASSWORD_LENGTH:
        return False

    # 驗證密碼是否正確
    try:

        return check_password_hash(
            password_hash,
            password
        )

    except (ValueError, TypeError):

        return False
