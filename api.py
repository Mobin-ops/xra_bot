# -*- coding: utf-8 -*-
"""
لایه ارتباط با وب‌سرویس پنل (iranisystem.com) برای ساخت/مدیریت سرویس‌های Xray/V2Ray.
این فایل بر اساس نمونه‌کدی که خودتان دادید نوشته شده و کمی توسعه پیدا کرده
تا در ربات به‌صورت تمیز قابل استفاده باشد.
"""

import logging
import requests

from config import API_BASE_URL, API_KEY_DEFAULT
import database as db

logger = logging.getLogger(__name__)


def get_api_key() -> str:
    """
    کلید وب‌سرویس را از دیتابیس (قابل تغییر از پنل مدیریت) می‌خواند.
    اگر هنوز در دیتابیس ثبت نشده باشد، از مقدار پیش‌فرض config استفاده می‌شود.
    """
    try:
        return db.get_setting("api_key", API_KEY_DEFAULT) or API_KEY_DEFAULT
    except Exception:
        return API_KEY_DEFAULT


def api(method: str, params: dict = None, request_method: str = "POST"):
    """
    تابع پایه ارتباط با وب‌سرویس.
    method: نام متد (مثلا status, clients, create, delete, ...)
    params: پارامترهای درخواست
    request_method: GET یا POST
    """
    params = params or {}
    url = API_BASE_URL + method + "/"
    headers = {"Authorization": "Bearer " + get_api_key()}

    try:
        if request_method.upper() == "POST":
            resp = requests.post(url=url, data=params, headers=headers, timeout=15)
        else:
            resp = requests.get(url=url, params=params, headers=headers, timeout=15)
        result = resp.json()
    except Exception as e:
        logger.error("API call failed [%s]: %s", method, e)
        result = None
    return result


# ---------------------------------------------------------------------------
# توابع سطح بالا که در هندلرهای ربات استفاده می‌شوند.
# نام متدها/پارامترها را باید مطابق مستندات واقعی iranisystem.com تنظیم کنید،
# چون در نمونه اولیه فقط سه متد نمونه (status / clients / create) آمده بود.
# ---------------------------------------------------------------------------

def get_status():
    """بررسی وضعیت اتصال به پنل/وب‌سرویس."""
    return api(method="status", request_method="GET")


def list_clients(limit: int = 50):
    """دریافت لیست کاربران/سرویس‌های ساخته‌شده در پنل."""
    return api(method="clients", params={"limit": limit}, request_method="GET")


def create_service(username: str, volume_gb: float, days: int, note: str = ""):
    """
    ساخت یک سرویس جدید Xray/V2Ray.
    خروجی مورد انتظار از پنل: دیکشنری شامل success و لینک اشتراک (subscription link)
    مثال فرضی: {"success": true, "sub_link": "...", "uuid": "..."}
    """
    params = {
        "username": username,
        "volume_gb": volume_gb,
        "days": days,
        "note": note,
    }
    return api(method="create", params=params, request_method="POST")


def delete_service(service_uid: str):
    """حذف/غیرفعال‌سازی یک سرویس."""
    return api(method="delete", params={"uid": service_uid}, request_method="POST")


def get_client_info(service_uid: str):
    """دریافت اطلاعات لحظه‌ای یک سرویس (حجم مصرفی، باقی‌مانده، تاریخ انقضا و ...)."""
    return api(
        method="client_info", params={"uid": service_uid}, request_method="GET"
    )
