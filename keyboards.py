# -*- coding: utf-8 -*-
"""
کیبوردهای ربات. برچسب دکمه‌های منوی اصلی از تنظیمات پویا (قابل ویرایش در پنل
مدیریت) خوانده می‌شوند تا صاحب ربات بتواند بدون تغییر کد، متن دکمه‌ها را عوض کند.
"""

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from config import PLANS, EDITABLE_TEXT_FIELDS, EDITABLE_BUTTON_FIELDS
import database as db


def t(key: str, default: str = "") -> str:
    """میانبر خواندن یک متن/برچسب از تنظیمات پویا."""
    return db.get_setting(key, default)


# ---------------------------- منوی اصلی ----------------------------

def main_menu_keyboard(user_id: int = None) -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(t("btn_buy_service", "🛒 خرید سرویس"), callback_data="buy_service")],
        [
            InlineKeyboardButton(t("btn_my_services", "🔍 سرویس های من"), callback_data="my_services"),
            InlineKeyboardButton(t("btn_add_balance", "💸 افزایش موجودی"), callback_data="add_balance"),
        ],
        [
            InlineKeyboardButton(t("btn_test_service", "🧭 سرویس تست"), callback_data="test_service"),
            InlineKeyboardButton(t("btn_my_profile", "👤 پروفایل من"), callback_data="my_profile"),
        ],
        [
            InlineKeyboardButton(t("btn_support", "📮 پشتیبانی"), callback_data="support"),
            InlineKeyboardButton(t("btn_guide", "⁉️ راهنما"), callback_data="guide"),
        ],
        [InlineKeyboardButton(t("btn_purchase_reports", "📁 گزارشات خرید"), callback_data="purchase_reports")],
    ]

    # دکمه‌های سفارشی‌ای که ادمین از پنل مدیریت اضافه کرده
    for cb in db.list_custom_buttons():
        if cb["btn_type"] == "url":
            buttons.append([InlineKeyboardButton(cb["title"], url=cb["content"])])
        else:
            buttons.append(
                [InlineKeyboardButton(cb["title"], callback_data=f"custom_{cb['id']}")]
            )

    if user_id is not None and db.is_admin(user_id):
        buttons.append([InlineKeyboardButton("⚙️ پنل مدیریت", callback_data="admin_panel")])
    return InlineKeyboardMarkup(buttons)


# ---------------------------- عضویت اجباری در کانال ----------------------------

def join_required_keyboard(channels: list) -> InlineKeyboardMarkup:
    rows = []
    for ch in channels:
        link = ch.get("invite_link") or "https://t.me"
        rows.append([InlineKeyboardButton(f"📢 {ch['title']}", url=link)])
    rows.append([InlineKeyboardButton("✅ عضو شدم", callback_data="check_join")])
    return InlineKeyboardMarkup(rows)


def back_button(callback_data: str = "back_main") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton(t("btn_back", "🔙 بازگشت"), callback_data=callback_data)]]
    )


def plans_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for plan in PLANS:
        text = f"{plan['title']} - {plan['price']:,} تومان"
        rows.append([InlineKeyboardButton(text, callback_data=f"plan_{plan['id']}")])
    rows.append([InlineKeyboardButton(t("btn_back", "🔙 بازگشت"), callback_data="back_main")])
    return InlineKeyboardMarkup(rows)


def confirm_purchase_keyboard(plan_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ تایید و خرید", callback_data=f"confirm_{plan_id}"),
                InlineKeyboardButton("❌ انصراف", callback_data="buy_service"),
            ]
        ]
    )


def add_balance_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("💳 کارت به کارت", callback_data="charge_card")],
            [InlineKeyboardButton(t("btn_back", "🔙 بازگشت"), callback_data="back_main")],
        ]
    )


# ---------------------------- تایید رسید (برای ادمین) ----------------------------

def deposit_review_keyboard(deposit_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ تایید و شارژ", callback_data=f"dep_ok_{deposit_id}"),
                InlineKeyboardButton("❌ رد رسید", callback_data=f"dep_no_{deposit_id}"),
            ]
        ]
    )


# ---------------------------- پنل مدیریت ----------------------------

def admin_panel_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton("📊 آمار ربات", callback_data="adm_stats")],
        [InlineKeyboardButton("📣 عضویت اجباری کانال", callback_data="adm_channels")],
        [InlineKeyboardButton("📢 پیام همگانی", callback_data="adm_broadcast_start")],
        [InlineKeyboardButton("🔘 دکمه‌های سفارشی منو", callback_data="adm_custom_buttons")],
        [InlineKeyboardButton("🔑 تغییر کلید وب‌سرویس", callback_data="adm_edit_api_key")],
        [InlineKeyboardButton("💳 تنظیمات کارت به کارت", callback_data="adm_card_settings")],
        [InlineKeyboardButton("📝 ویرایش متن‌های ربات", callback_data="adm_texts")],
        [InlineKeyboardButton("🏷 ویرایش برچسب دکمه‌ها", callback_data="adm_buttons")],
        [InlineKeyboardButton("👥 مدیریت ادمین‌ها", callback_data="adm_admins")],
        [InlineKeyboardButton(t("btn_back", "🔙 بازگشت"), callback_data="back_main")],
    ]
    return InlineKeyboardMarkup(buttons)


# ---------------------------- مدیریت کانال‌های اجباری ----------------------------

def admin_channels_keyboard(channels: list) -> InlineKeyboardMarkup:
    rows = []
    for ch in channels:
        rows.append(
            [
                InlineKeyboardButton(f"📢 {ch['title']}", callback_data="noop"),
                InlineKeyboardButton("❌ حذف", callback_data=f"adm_del_channel_{ch['id']}"),
            ]
        )
    rows.append([InlineKeyboardButton("➕ افزودن کانال", callback_data="adm_add_channel")])
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel")])
    return InlineKeyboardMarkup(rows)


# ---------------------------- مدیریت دکمه‌های سفارشی ----------------------------

def admin_custom_buttons_keyboard(buttons_list: list) -> InlineKeyboardMarkup:
    rows = []
    for b in buttons_list:
        icon = "🔗" if b["btn_type"] == "url" else "📝"
        rows.append(
            [
                InlineKeyboardButton(f"{icon} {b['title']}", callback_data="noop"),
                InlineKeyboardButton("❌ حذف", callback_data=f"adm_del_custom_{b['id']}"),
            ]
        )
    rows.append([InlineKeyboardButton("➕ افزودن دکمه", callback_data="adm_add_custom")])
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel")])
    return InlineKeyboardMarkup(rows)


def custom_button_type_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("📝 متن ثابت (نمایش پیام)", callback_data="ctype_text")],
            [InlineKeyboardButton("🔗 لینک (باز شدن URL)", callback_data="ctype_url")],
            [InlineKeyboardButton("❌ انصراف", callback_data="adm_cancel_edit")],
        ]
    )


# ---------------------------- تایید/لغو پیام همگانی ----------------------------

def broadcast_confirm_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("✅ ارسال به همه", callback_data="bc_send"),
                InlineKeyboardButton("❌ انصراف", callback_data="bc_cancel"),
            ]
        ]
    )


def admin_card_settings_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("✏️ تغییر شماره کارت", callback_data="adm_edit_card_number")],
            [InlineKeyboardButton("✏️ تغییر نام صاحب حساب", callback_data="adm_edit_card_holder")],
            [InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel")],
        ]
    )


def admin_texts_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for key, label in EDITABLE_TEXT_FIELDS.items():
        rows.append([InlineKeyboardButton(f"✏️ {label}", callback_data=f"adm_edit_{key}")])
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel")])
    return InlineKeyboardMarkup(rows)


def admin_buttons_keyboard() -> InlineKeyboardMarkup:
    rows = []
    for key, label in EDITABLE_BUTTON_FIELDS.items():
        rows.append([InlineKeyboardButton(f"✏️ {label}", callback_data=f"adm_edit_{key}")])
    rows.append([InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel")])
    return InlineKeyboardMarkup(rows)


def admin_admins_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton("➕ افزودن ادمین", callback_data="adm_add_admin")],
            [InlineKeyboardButton("➖ حذف ادمین", callback_data="adm_remove_admin")],
            [InlineKeyboardButton("📋 لیست ادمین‌ها", callback_data="adm_list_admins")],
            [InlineKeyboardButton("🔙 بازگشت", callback_data="admin_panel")],
        ]
    )


def cancel_edit_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("❌ انصراف از ویرایش", callback_data="adm_cancel_edit")]]
    )
