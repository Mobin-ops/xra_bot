# -*- coding: utf-8 -*-
"""
ربات فروش سرویس Xray/V2Ray روی تلگرام.
اجرا: python bot.py
"""

import asyncio
import logging
import time

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    ApplicationHandlerStop,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

import config
import database as db
import api as panel_api
from keyboards import (
    main_menu_keyboard,
    back_button,
    plans_keyboard,
    confirm_purchase_keyboard,
    add_balance_keyboard,
    deposit_review_keyboard,
    join_required_keyboard,
    admin_panel_keyboard,
    admin_card_settings_keyboard,
    admin_texts_keyboard,
    admin_buttons_keyboard,
    admin_admins_keyboard,
    admin_channels_keyboard,
    admin_custom_buttons_keyboard,
    custom_button_type_keyboard,
    broadcast_confirm_keyboard,
    cancel_edit_keyboard,
    t,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# وضعیت‌های موقت (state) کاربران - در حافظه؛ برای هر کاربر فقط یکی فعال است.
# ---------------------------------------------------------------------------
AWAITING_DEPOSIT_AMOUNT = set()        # کاربرانی که باید مبلغ واریزی را بفرستند
AWAITING_DEPOSIT_RECEIPT = {}          # user_id -> deposit_id (باید عکس رسید بفرستند)
AWAITING_SUPPORT_MESSAGE = set()       # کاربرانی که در حال ارسال پیام پشتیبانی هستند

# user_id -> نام کلید تنظیمات در حال ویرایش (برای پنل مدیریت)
ADMIN_EDIT_STATE = {}
# user_id -> "add" یا "remove"  (برای مدیریت ادمین‌ها)
ADMIN_MANAGE_STATE = {}
# user_id -> "add"  (در انتظار فوروارد پیام کانال یا یوزرنیم کانال)
ADMIN_CHANNEL_STATE = {}
# admin_id هایی که در انتظار ارسال محتوای پیام همگانی هستند
ADMIN_BROADCAST_STATE = set()
# admin_id -> (source_chat_id, source_message_id)  پیام همگانیِ در انتظار تایید
BROADCAST_PENDING = {}
# user_id -> {"step": "title"/"content", "title":.., "type":..}  ساخت دکمه سفارشی
ADMIN_CUSTOM_STATE = {}


def clear_user_states(user_id: int):
    AWAITING_DEPOSIT_AMOUNT.discard(user_id)
    AWAITING_DEPOSIT_RECEIPT.pop(user_id, None)
    AWAITING_SUPPORT_MESSAGE.discard(user_id)
    ADMIN_EDIT_STATE.pop(user_id, None)
    ADMIN_MANAGE_STATE.pop(user_id, None)
    ADMIN_CHANNEL_STATE.pop(user_id, None)
    ADMIN_BROADCAST_STATE.discard(user_id)
    BROADCAST_PENDING.pop(user_id, None)
    ADMIN_CUSTOM_STATE.pop(user_id, None)


# ============================================================
# عضویت اجباری در کانال
# ============================================================

def _parse_chat_id(value: str):
    value = value.strip()
    if value.lstrip("-").isdigit():
        return int(value)
    return value  # مثلا "@channelusername"


async def get_missing_channels(bot, user_id: int) -> list:
    """کانال‌هایی که کاربر هنوز عضوشان نیست را برمی‌گرداند."""
    missing = []
    for ch in db.list_required_channels():
        try:
            member = await bot.get_chat_member(
                chat_id=_parse_chat_id(ch["chat_id"]), user_id=user_id
            )
            if member.status in ("left", "kicked"):
                missing.append(ch)
        except Exception as e:
            logger.warning("بررسی عضویت کانال %s ناموفق بود: %s", ch["chat_id"], e)
            missing.append(ch)
    return missing


async def require_join(query, context) -> bool:
    """در ابتدای هندلرهای بخش‌های اصلی صدا زده می‌شود. اگر کاربر عضو کانال(های)
    اجباری نباشد، پیام عضویت را نشان می‌دهد و False برمی‌گرداند."""
    if not db.list_required_channels():
        return True
    missing = await get_missing_channels(context.bot, query.from_user.id)
    if missing:
        await query.answer("ابتدا باید در کانال(های) زیر عضو شوید.", show_alert=True)
        await query.edit_message_text(
            t("join_required_text", "برای استفاده از ربات باید عضو کانال شوید."),
            reply_markup=join_required_keyboard(missing),
        )
        return False
    return True


def welcome_text() -> str:
    return t("welcome_text", "به ربات خوش آمدید.")


# ============================================================
# دستورات اصلی
# ============================================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    db.ensure_user(user.id, user.username or "", user.full_name or "")
    clear_user_states(user.id)

    missing = await get_missing_channels(context.bot, user.id)
    if missing:
        await update.message.reply_text(
            t("join_required_text", "برای استفاده از ربات باید عضو کانال شوید."),
            reply_markup=join_required_keyboard(missing),
        )
        return

    await update.message.reply_text(
        welcome_text(), reply_markup=main_menu_keyboard(user.id)
    )


async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    clear_user_states(query.from_user.id)

    missing = await get_missing_channels(context.bot, query.from_user.id)
    if missing:
        await query.edit_message_text(
            t("join_required_text", "برای استفاده از ربات باید عضو کانال شوید."),
            reply_markup=join_required_keyboard(missing),
        )
        return

    await query.edit_message_text(
        welcome_text(), reply_markup=main_menu_keyboard(query.from_user.id)
    )


async def check_join(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user_id = query.from_user.id
    missing = await get_missing_channels(context.bot, user_id)
    if missing:
        await query.answer("هنوز در همه کانال‌ها عضو نشده‌اید ❌", show_alert=True)
        await query.edit_message_text(
            t("join_required_text", "برای استفاده از ربات باید عضو کانال شوید."),
            reply_markup=join_required_keyboard(missing),
        )
        return
    await query.answer("✅ عضویت شما تایید شد!", show_alert=True)
    await query.edit_message_text(
        welcome_text(), reply_markup=main_menu_keyboard(user_id)
    )


async def noop_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()


# ============================================================
# خرید سرویس
# ============================================================

async def buy_service(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    await query.edit_message_text(
        "🛒 یکی از پلن‌های زیر را انتخاب کنید:", reply_markup=plans_keyboard()
    )


async def show_plan_detail(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    plan_id = int(query.data.split("_")[1])
    plan = next((p for p in config.PLANS if p["id"] == plan_id), None)
    if not plan:
        await query.edit_message_text("پلن یافت نشد.", reply_markup=back_button("buy_service"))
        return

    balance = db.get_balance(query.from_user.id)
    volume_text = "نامحدود" if plan["volume_gb"] == 0 else f"{plan['volume_gb']} گیگابایت"
    text = (
        f"📦 پلن انتخابی: {plan['title']}\n"
        f"حجم: {volume_text}\n"
        f"مدت: {plan['days']} روز\n"
        f"قیمت: {plan['price']:,} تومان\n\n"
        f"💰 موجودی فعلی شما: {balance:,} تومان\n\n"
        "برای تکمیل خرید تایید کنید."
    )
    await query.edit_message_text(text, reply_markup=confirm_purchase_keyboard(plan_id))


async def confirm_purchase(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    plan_id = int(query.data.split("_")[1])
    plan = next((p for p in config.PLANS if p["id"] == plan_id), None)
    user_id = query.from_user.id

    if not plan:
        await query.edit_message_text("پلن یافت نشد.", reply_markup=back_button("buy_service"))
        return

    balance = db.get_balance(user_id)
    if balance < plan["price"]:
        text = (
            "❌ موجودی کیف پول شما کافی نیست.\n"
            f"موجودی فعلی: {balance:,} تومان\n"
            f"قیمت پلن: {plan['price']:,} تومان\n\n"
            "لطفا ابتدا کیف پول خود را شارژ کنید."
        )
        await query.edit_message_text(text, reply_markup=add_balance_keyboard())
        return

    await query.edit_message_text("⏳ در حال ساخت سرویس شما، لطفا صبر کنید...")

    username = f"user{user_id}_{int(time.time())}"
    result = panel_api.create_service(
        username=username, volume_gb=plan["volume_gb"], days=plan["days"]
    )

    if not result or not result.get("success"):
        await query.edit_message_text(
            "❌ متاسفانه در ساخت سرویس مشکلی پیش آمد. مبلغی از حساب شما کسر نشد.\n"
            "لطفا دوباره تلاش کنید یا با پشتیبانی تماس بگیرید.",
            reply_markup=back_button("buy_service"),
        )
        return

    db.change_balance(user_id, -plan["price"])
    sub_link = result.get("sub_link", "نامشخص")
    service_uid = result.get("uuid", "")
    db.add_order(
        user_id=user_id,
        plan_title=plan["title"],
        price=plan["price"],
        volume_gb=plan["volume_gb"],
        days=plan["days"],
        sub_link=sub_link,
        service_uid=service_uid,
    )

    text = (
        "✅ سرویس شما با موفقیت ساخته شد!\n\n"
        f"📦 پلن: {plan['title']}\n"
        f"🔗 لینک اتصال:\n`{sub_link}`\n\n"
        "این لینک را در اپلیکیشن V2Ray/Xray خود وارد کنید."
    )
    await query.edit_message_text(
        text, reply_markup=back_button("back_main"), parse_mode=ParseMode.MARKDOWN
    )


# ============================================================
# سرویس های من
# ============================================================

async def my_services(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    orders = db.get_user_orders(query.from_user.id)

    if not orders:
        await query.edit_message_text(
            "شما تاکنون هیچ سرویسی خریداری نکرده‌اید.",
            reply_markup=back_button("back_main"),
        )
        return

    lines = ["🔍 سرویس‌های شما:\n"]
    for o in orders[:10]:
        tag = "🧪 تست" if o["is_test"] else "💼 خریداری‌شده"
        lines.append(f"{tag} | {o['plan_title']}\n🔗 `{o['sub_link']}`\n")
    text = "\n".join(lines)
    await query.edit_message_text(
        text, reply_markup=back_button("back_main"), parse_mode=ParseMode.MARKDOWN
    )


# ============================================================
# افزایش موجودی (فقط کارت به کارت + تایید ادمین با رسید)
# ============================================================

async def add_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    balance = db.get_balance(query.from_user.id)
    text = (
        f"💰 موجودی فعلی شما: {balance:,} تومان\n\n"
        "برای افزایش موجودی روش زیر را انتخاب کنید:"
    )
    await query.edit_message_text(text, reply_markup=add_balance_keyboard())


async def charge_card(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    user_id = query.from_user.id
    clear_user_states(user_id)

    card_number = t("card_number", "----")
    card_holder = t("card_holder", "----")

    text = (
        "💳 پرداخت کارت به کارت\n\n"
        f"شماره کارت: `{card_number}`\n"
        f"به نام: {card_holder}\n\n"
        "1️⃣ مبلغ واریزی خود را (به تومان) در پیام بعدی فقط به‌صورت عدد ارسال کنید."
    )
    AWAITING_DEPOSIT_AMOUNT.add(user_id)
    await query.edit_message_text(
        text, reply_markup=back_button("back_main"), parse_mode=ParseMode.MARKDOWN
    )


# ============================================================
# پروفایل من
# ============================================================

async def my_profile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    user = query.from_user
    db_user = db.get_user(user.id)
    order_count = db.get_user_order_count(user.id)

    joined = time.strftime(
        "%Y-%m-%d", time.localtime(db_user["joined_at"])
    ) if db_user else "-"

    text = (
        "👤 پروفایل من\n\n"
        f"آیدی عددی: `{user.id}`\n"
        f"نام کاربری: @{user.username or '---'}\n"
        f"تاریخ عضویت: {joined}\n"
        f"💰 موجودی کیف پول: {db_user['balance'] if db_user else 0:,} تومان\n"
        f"🛒 تعداد خریدها: {order_count}"
    )
    await query.edit_message_text(
        text, reply_markup=back_button("back_main"), parse_mode=ParseMode.MARKDOWN
    )


# ============================================================
# سرویس تست
# ============================================================

async def test_service(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    user_id = query.from_user.id

    last_test = db.get_last_test(user_id)
    cooldown_seconds = config.TEST_SERVICE_COOLDOWN_HOURS * 3600
    remaining = cooldown_seconds - (int(time.time()) - last_test)

    if last_test and remaining > 0:
        hours = remaining // 3600
        minutes = (remaining % 3600) // 60
        await query.edit_message_text(
            f"⏳ شما قبلا سرویس تست دریافت کرده‌اید.\n"
            f"لطفا {hours} ساعت و {minutes} دقیقه دیگر دوباره تلاش کنید.",
            reply_markup=back_button("back_main"),
        )
        return

    await query.edit_message_text("⏳ در حال ساخت سرویس تست...")

    username = f"test{user_id}_{int(time.time())}"
    result = panel_api.create_service(
        username=username,
        volume_gb=config.TEST_SERVICE_VOLUME_GB,
        days=config.TEST_SERVICE_DAYS,
        note="test-service",
    )

    if not result or not result.get("success"):
        await query.edit_message_text(
            "❌ متاسفانه در ساخت سرویس تست مشکلی پیش آمد. لطفا بعدا تلاش کنید.",
            reply_markup=back_button("back_main"),
        )
        return

    sub_link = result.get("sub_link", "نامشخص")
    service_uid = result.get("uuid", "")
    db.add_order(
        user_id=user_id,
        plan_title=f"تست ({config.TEST_SERVICE_VOLUME_GB} گیگ / {config.TEST_SERVICE_DAYS} روز)",
        price=0,
        volume_gb=config.TEST_SERVICE_VOLUME_GB,
        days=config.TEST_SERVICE_DAYS,
        sub_link=sub_link,
        service_uid=service_uid,
        is_test=1,
    )
    db.set_last_test(user_id)

    text = (
        "✅ سرویس تست شما ساخته شد!\n\n"
        f"حجم: {config.TEST_SERVICE_VOLUME_GB} گیگابایت\n"
        f"مدت: {config.TEST_SERVICE_DAYS} روز\n"
        f"🔗 لینک اتصال:\n`{sub_link}`"
    )
    await query.edit_message_text(
        text, reply_markup=back_button("back_main"), parse_mode=ParseMode.MARKDOWN
    )


# ============================================================
# پشتیبانی
# ============================================================

async def support(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    clear_user_states(query.from_user.id)
    AWAITING_SUPPORT_MESSAGE.add(query.from_user.id)
    await query.edit_message_text(
        "📮 پیام خود را برای پشتیبانی ارسال کنید. کارشناسان ما در اسرع وقت پاسخ خواهند داد.",
        reply_markup=back_button("back_main"),
    )


# ============================================================
# راهنما
# ============================================================

async def guide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    await query.edit_message_text(t("guide_text", ""), reply_markup=back_button("back_main"))


# ============================================================
# گزارشات خرید
# ============================================================

async def purchase_reports(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    orders = db.get_user_orders(query.from_user.id)
    real_orders = [o for o in orders if not o["is_test"]]

    if not real_orders:
        await query.edit_message_text(
            "شما تاکنون خریدی ثبت نکرده‌اید.", reply_markup=back_button("back_main")
        )
        return

    lines = ["📁 گزارش خریدهای شما:\n"]
    total = 0
    for o in real_orders[:15]:
        date_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(o["created_at"]))
        lines.append(f"• {o['plan_title']} — {o['price']:,} تومان — {date_str}")
        total += o["price"]
    lines.append(f"\n💰 مجموع خرید: {total:,} تومان")

    await query.edit_message_text("\n".join(lines), reply_markup=back_button("back_main"))


# ============================================================
# نمایش محتوای دکمه‌های سفارشی (نوع متن)
# ============================================================

async def show_custom_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await require_join(query, context):
        return
    await query.answer()
    button_id = int(query.data.split("_")[1])
    cb = db.get_custom_button(button_id)
    if not cb:
        await query.edit_message_text("این دکمه دیگر وجود ندارد.", reply_markup=back_button("back_main"))
        return
    await query.edit_message_text(cb["content"], reply_markup=back_button("back_main"))


# ============================================================
# پنل مدیریت (فقط ادمین/مالک)
# ============================================================

async def admin_only_guard(query) -> bool:
    if not db.is_admin(query.from_user.id):
        await query.answer("⛔ شما دسترسی به این بخش را ندارید.", show_alert=True)
        return False
    await query.answer()
    return True


async def admin_panel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    clear_user_states(query.from_user.id)
    await query.edit_message_text(
        "⚙️ پنل مدیریت ربات\nیکی از گزینه‌ها را انتخاب کنید:",
        reply_markup=admin_panel_keyboard(),
    )


async def admin_card_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    text = (
        f"💳 تنظیمات کارت به کارت\n\n"
        f"شماره کارت فعلی: `{t('card_number')}`\n"
        f"نام صاحب حساب فعلی: {t('card_holder')}"
    )
    await query.edit_message_text(
        text, reply_markup=admin_card_settings_keyboard(), parse_mode=ParseMode.MARKDOWN
    )


async def admin_texts_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    await query.edit_message_text(
        "📝 کدام متن را می‌خواهید ویرایش کنید؟", reply_markup=admin_texts_keyboard()
    )


async def admin_buttons_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    await query.edit_message_text(
        "🏷 کدام برچسب دکمه را می‌خواهید ویرایش کنید؟", reply_markup=admin_buttons_keyboard()
    )


async def admin_admins_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    await query.edit_message_text(
        "👥 مدیریت ادمین‌ها", reply_markup=admin_admins_keyboard()
    )


async def admin_list_admins(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    ids = db.get_admin_ids()
    lines = ["📋 لیست ادمین‌ها:\n"]
    for i in ids:
        tag = " (مالک اصلی)" if i == config.OWNER_ID else ""
        lines.append(f"• `{i}`{tag}")
    await query.edit_message_text(
        "\n".join(lines), reply_markup=admin_admins_keyboard(), parse_mode=ParseMode.MARKDOWN
    )


async def admin_add_admin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    if query.from_user.id != config.OWNER_ID:
        await query.answer("⛔ فقط مالک اصلی می‌تواند ادمین اضافه کند.", show_alert=True)
        return
    ADMIN_MANAGE_STATE[query.from_user.id] = "add"
    await query.edit_message_text(
        "آیدی عددی کاربری که می‌خواهید ادمین شود را ارسال کنید:",
        reply_markup=cancel_edit_keyboard(),
    )


async def admin_remove_admin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    if query.from_user.id != config.OWNER_ID:
        await query.answer("⛔ فقط مالک اصلی می‌تواند ادمین حذف کند.", show_alert=True)
        return
    ADMIN_MANAGE_STATE[query.from_user.id] = "remove"
    await query.edit_message_text(
        "آیدی عددی ادمینی که می‌خواهید حذف شود را ارسال کنید:",
        reply_markup=cancel_edit_keyboard(),
    )


async def admin_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    s = db.get_stats()
    pending_amount_note = (
        f" ({s['pending_deposits']} در انتظار بررسی)" if s["pending_deposits"] else ""
    )
    text = (
        "📊 آمار ربات\n\n"
        f"👥 تعداد کل کاربران: {s['total_users']:,}\n"
        f"🆕 کاربران جدید امروز: {s['users_today']:,}\n\n"
        f"🛒 تعداد خریدهای موفق: {s['total_real_orders']:,}\n"
        f"👤 تعداد کاربران خریدار: {s['buyers_count']:,}\n"
        f"💰 مجموع فروش: {s['total_revenue']:,} تومان\n\n"
        f"🧪 تعداد استفاده از سرویس تست: {s['total_test_usage']:,}\n\n"
        f"💳 مجموع شارژهای تاییدشده: {s['total_deposits_approved']:,} تومان{pending_amount_note}\n"
        f"👛 مجموع موجودی کیف‌پول کاربران: {s['total_wallet_balance']:,} تومان"
    )
    await query.edit_message_text(text, reply_markup=admin_panel_keyboard())


# ---------------------------- عضویت اجباری کانال ----------------------------

async def admin_channels_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    clear_user_states(query.from_user.id)
    channels = db.list_required_channels()
    text = (
        "📣 عضویت اجباری کانال\n\n"
        "کاربران قبل از استفاده از ربات باید عضو کانال‌های زیر باشند:"
        if channels
        else "📣 عضویت اجباری کانال\n\nهنوز هیچ کانالی تنظیم نشده است."
    )
    await query.edit_message_text(text, reply_markup=admin_channels_keyboard(channels))


async def admin_add_channel_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    ADMIN_CHANNEL_STATE[query.from_user.id] = "add"
    text = (
        "➕ افزودن کانال اجباری\n\n"
        "⚠️ توجه: ربات باید ادمین کانال باشد تا بتواند عضویت را بررسی کند.\n\n"
        "یکی از راه‌های زیر را انجام دهید:\n"
        "1️⃣ یک پیام از کانال را همین‌جا فوروارد کنید (برای کانال‌های خصوصی یا عمومی)\n"
        "2️⃣ یا یوزرنیم کانال عمومی را با @ ارسال کنید (مثلا @mychannel)"
    )
    await query.edit_message_text(text, reply_markup=cancel_edit_keyboard())


async def admin_remove_channel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    channel_id = int(query.data[len("adm_del_channel_"):])
    db.remove_required_channel(channel_id)
    channels = db.list_required_channels()
    await query.edit_message_text(
        "✅ کانال حذف شد.\n\n📣 لیست کانال‌های اجباری:",
        reply_markup=admin_channels_keyboard(channels),
    )


# ---------------------------- دکمه‌های سفارشی منو ----------------------------

async def admin_custom_buttons_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    clear_user_states(query.from_user.id)
    buttons_list = db.list_custom_buttons()
    await query.edit_message_text(
        "🔘 دکمه‌های سفارشی منوی اصلی", reply_markup=admin_custom_buttons_keyboard(buttons_list)
    )


async def admin_add_custom_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    ADMIN_CUSTOM_STATE[query.from_user.id] = {"step": "title"}
    await query.edit_message_text(
        "عنوان دکمه (متنی که روی دکمه نمایش داده می‌شود) را ارسال کنید:",
        reply_markup=cancel_edit_keyboard(),
    )


async def admin_remove_custom_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    button_id = int(query.data[len("adm_del_custom_"):])
    db.remove_custom_button(button_id)
    buttons_list = db.list_custom_buttons()
    await query.edit_message_text(
        "✅ دکمه حذف شد.\n\n🔘 دکمه‌های سفارشی منوی اصلی",
        reply_markup=admin_custom_buttons_keyboard(buttons_list),
    )


async def admin_custom_type_choice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    state = ADMIN_CUSTOM_STATE.get(query.from_user.id)
    if not state or state.get("step") != "type":
        await query.edit_message_text(
            "این عملیات منقضی شده، دوباره تلاش کنید.", reply_markup=admin_panel_keyboard()
        )
        return
    btn_type = "url" if query.data == "ctype_url" else "text"
    state["type"] = btn_type
    state["step"] = "content"
    prompt = (
        "لینک را ارسال کنید (باید با http:// یا https:// شروع شود):"
        if btn_type == "url"
        else "متنی که با زدن این دکمه نمایش داده می‌شود را ارسال کنید:"
    )
    await query.edit_message_text(prompt, reply_markup=cancel_edit_keyboard())


# ---------------------------- پیام همگانی ----------------------------

async def admin_broadcast_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    clear_user_states(query.from_user.id)
    ADMIN_BROADCAST_STATE.add(query.from_user.id)
    await query.edit_message_text(
        "📢 پیام مورد نظر برای ارسال همگانی را بفرستید.\n"
        "می‌تواند متن، عکس، ویدیو یا هر نوع پیام دیگری باشد.",
        reply_markup=cancel_edit_keyboard(),
    )


async def broadcast_send(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    pending = BROADCAST_PENDING.pop(query.from_user.id, None)
    if not pending:
        await query.edit_message_text(
            "این درخواست منقضی شده است.", reply_markup=admin_panel_keyboard()
        )
        return

    source_chat_id, source_message_id = pending
    await query.edit_message_text("⏳ در حال ارسال پیام همگانی...")

    user_ids = db.get_all_user_ids()
    sent, failed = 0, 0
    for uid in user_ids:
        try:
            await context.bot.copy_message(
                chat_id=uid, from_chat_id=source_chat_id, message_id=source_message_id
            )
            sent += 1
        except Exception as e:
            failed += 1
            logger.info("broadcast failed for %s: %s", uid, e)
        await asyncio.sleep(0.05)

    await query.edit_message_text(
        f"✅ پیام همگانی ارسال شد.\n\nموفق: {sent}\nناموفق: {failed}",
        reply_markup=admin_panel_keyboard(),
    )


async def broadcast_cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await admin_only_guard(query):
        return
    BROADCAST_PENDING.pop(query.from_user.id, None)
    await query.edit_message_text(
        "❌ پیام همگانی لغو شد.", reply_markup=admin_panel_keyboard()
    )


async def admin_cancel_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    clear_user_states(query.from_user.id)
    await query.edit_message_text(
        "⚙️ پنل مدیریت ربات\nیکی از گزینه‌ها را انتخاب کنید:",
        reply_markup=admin_panel_keyboard(),
    )


async def admin_edit_field_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """شروع ویرایش یک فیلد تنظیمات (کلید API، شماره کارت، متن‌ها، برچسب دکمه‌ها)."""
    query = update.callback_query
    if not await admin_only_guard(query):
        return

    field_key = query.data[len("adm_edit_"):]
    ADMIN_EDIT_STATE[query.from_user.id] = field_key

    current_value = t(field_key, "")
    label_map = {
        "api_key": "کلید وب‌سرویس",
        "card_number": "شماره کارت",
        "card_holder": "نام صاحب حساب",
        **config.EDITABLE_TEXT_FIELDS,
        **config.EDITABLE_BUTTON_FIELDS,
    }
    label = label_map.get(field_key, field_key)

    text = (
        f"✏️ ویرایش «{label}»\n\n"
        f"مقدار فعلی:\n`{current_value}`\n\n"
        "مقدار جدید را در پیام بعدی ارسال کنید."
    )
    await query.edit_message_text(
        text, reply_markup=cancel_edit_keyboard(), parse_mode=ParseMode.MARKDOWN
    )


# ============================================================
# تایید/رد رسید واریزی توسط ادمین
# ============================================================

async def deposit_decision(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not db.is_admin(query.from_user.id):
        await query.answer("⛔ شما دسترسی ندارید.", show_alert=True)
        return
    await query.answer()

    is_approve = query.data.startswith("dep_ok_")
    deposit_id = int(query.data.split("_")[-1])
    deposit = db.get_deposit(deposit_id)

    if not deposit:
        await query.edit_message_caption("این درخواست یافت نشد.")
        return
    if deposit["status"] not in ("pending",):
        await query.edit_message_caption(f"این درخواست قبلا پردازش شده است. (وضعیت: {deposit['status']})")
        return

    if is_approve:
        db.set_deposit_status(deposit_id, "approved", reviewed_by=query.from_user.id)
        db.change_balance(deposit["user_id"], deposit["amount"])
        await query.edit_message_caption(
            f"✅ تایید شد توسط {query.from_user.id}\n"
            f"مبلغ {deposit['amount']:,} تومان به کیف پول کاربر اضافه شد."
        )
        try:
            await context.bot.send_message(
                deposit["user_id"],
                f"✅ رسید واریزی شما تایید شد و مبلغ {deposit['amount']:,} تومان به کیف پول شما اضافه شد.",
                reply_markup=back_button("back_main"),
            )
        except Exception as e:
            logger.warning("Could not notify user: %s", e)
    else:
        db.set_deposit_status(deposit_id, "rejected", reviewed_by=query.from_user.id)
        await query.edit_message_caption(f"❌ رد شد توسط {query.from_user.id}")
        try:
            await context.bot.send_message(
                deposit["user_id"],
                "❌ رسید ارسالی شما تایید نشد. در صورت اطمینان از پرداخت، با پشتیبانی تماس بگیرید.",
                reply_markup=back_button("back_main"),
            )
        except Exception as e:
            logger.warning("Could not notify user: %s", e)


# ============================================================
# روتر اولویت‌دار ادمین (پیام همگانی / افزودن کانال / دکمه سفارشی)
# این هندلر با اولویت بالاتر (group=-1) اجرا می‌شود و هر نوع پیامی
# (متن، عکس، ویدیو و ...) را می‌پذیرد. اگر مربوط به یکی از حالت‌های
# چندمرحله‌ای ادمین بود، آن را پردازش کرده و از ادامه پردازش جلوگیری
# می‌کند؛ در غیر این صورت بدون anything خاص برمی‌گردد تا هندلرهای عادی
# (handle_text / handle_photo) روی آن اجرا شوند.
# ============================================================

async def admin_state_router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    user = update.effective_user
    if message is None or user is None or not db.is_admin(user.id):
        return

    # --- ۱) در انتظار محتوای پیام همگانی ---
    if user.id in ADMIN_BROADCAST_STATE:
        ADMIN_BROADCAST_STATE.discard(user.id)
        BROADCAST_PENDING[user.id] = (message.chat_id, message.message_id)
        await message.reply_text(
            "این پیام برای همه کاربران ارسال شود؟",
            reply_markup=broadcast_confirm_keyboard(),
        )
        raise ApplicationHandlerStop

    # --- ۲) در انتظار افزودن کانال اجباری ---
    if ADMIN_CHANNEL_STATE.get(user.id) == "add":
        forwarded_chat = getattr(message, "forward_from_chat", None)
        if forwarded_chat is not None:
            ADMIN_CHANNEL_STATE.pop(user.id, None)
            title = forwarded_chat.title or forwarded_chat.username or str(forwarded_chat.id)
            if forwarded_chat.username:
                chat_id_value = f"@{forwarded_chat.username}"
                invite_link = f"https://t.me/{forwarded_chat.username}"
            else:
                chat_id_value = str(forwarded_chat.id)
                invite_link = ""
            db.add_required_channel(chat_id_value, title, invite_link)
            extra_note = (
                "" if invite_link else
                "\n⚠️ این کانال خصوصی است و لینک عمومی ندارد؛ لطفا از پنل تنظیمات "
                "لینک دعوت را برای کاربران هم جداگانه در اختیارشان بگذارید."
            )
            await message.reply_text(
                f"✅ کانال «{title}» اضافه شد.{extra_note}",
                reply_markup=admin_channels_keyboard(db.list_required_channels()),
            )
            raise ApplicationHandlerStop

        text = (message.text or "").strip()
        if text.startswith("@"):
            ADMIN_CHANNEL_STATE.pop(user.id, None)
            username = text.lstrip("@")
            db.add_required_channel(f"@{username}", text, f"https://t.me/{username}")
            await message.reply_text(
                f"✅ کانال «{text}» اضافه شد.",
                reply_markup=admin_channels_keyboard(db.list_required_channels()),
            )
            raise ApplicationHandlerStop

        await message.reply_text(
            "لطفا یک پیام از کانال فوروارد کنید یا یوزرنیم آن را با @ ارسال کنید.",
            reply_markup=cancel_edit_keyboard(),
        )
        raise ApplicationHandlerStop

    # --- ۳) مراحل ساخت دکمه سفارشی (عنوان / محتوا) ---
    state = ADMIN_CUSTOM_STATE.get(user.id)
    if state:
        text = (message.text or "").strip()
        if state["step"] == "title":
            if not text:
                await message.reply_text("لطفا یک عنوان متنی ارسال کنید.")
                raise ApplicationHandlerStop
            state["title"] = text
            state["step"] = "type"
            await message.reply_text(
                "نوع این دکمه چیست؟", reply_markup=custom_button_type_keyboard()
            )
            raise ApplicationHandlerStop

        if state["step"] == "content":
            if state["type"] == "url" and not (
                text.startswith("http://") or text.startswith("https://")
            ):
                await message.reply_text(
                    "لینک نامعتبر است. لطفا لینکی که با http:// یا https:// شروع "
                    "می‌شود ارسال کنید."
                )
                raise ApplicationHandlerStop
            if not text:
                await message.reply_text("لطفا محتوای معتبر ارسال کنید.")
                raise ApplicationHandlerStop

            db.add_custom_button(state["title"], state["type"], text)
            ADMIN_CUSTOM_STATE.pop(user.id, None)
            await message.reply_text(
                "✅ دکمه سفارشی با موفقیت اضافه شد.",
                reply_markup=admin_custom_buttons_keyboard(db.list_custom_buttons()),
            )
            raise ApplicationHandlerStop

    # هیچ حالت خاصی فعال نبود؛ بگذار هندلرهای عادی این پیام را پردازش کنند.
    return


# ============================================================
# دریافت عکس (رسید واریزی)
# ============================================================

async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if user.id not in AWAITING_DEPOSIT_RECEIPT:
        return  # عکس بی‌ربط؛ نادیده گرفته می‌شود

    deposit_id = AWAITING_DEPOSIT_RECEIPT.pop(user.id)
    deposit = db.get_deposit(deposit_id)
    if not deposit:
        await update.message.reply_text("درخواست شارژ یافت نشد، دوباره تلاش کنید.")
        return

    file_id = update.message.photo[-1].file_id
    db.attach_receipt(deposit_id, file_id)

    await update.message.reply_text(
        "✅ رسید شما ثبت شد و برای بررسی به ادمین ارسال گردید.\n"
        "پس از تایید، موجودی کیف پول شما افزایش خواهد یافت.",
        reply_markup=back_button("back_main"),
    )

    caption = (
        f"💳 رسید واریزی جدید\n"
        f"کاربر: {user.id} (@{user.username or '---'})\n"
        f"مبلغ اعلامی: {deposit['amount']:,} تومان\n"
        f"شماره درخواست: {deposit_id}"
    )
    for admin_id in db.get_admin_ids():
        try:
            await context.bot.send_photo(
                admin_id,
                photo=file_id,
                caption=caption,
                reply_markup=deposit_review_keyboard(deposit_id),
            )
        except Exception as e:
            logger.warning("Could not send receipt to admin %s: %s", admin_id, e)


# ============================================================
# دریافت پیام‌های متنی (مبلغ واریزی / پشتیبانی / ویرایش تنظیمات ادمین)
# ============================================================

async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = update.message.text.strip()

    # --- ویرایش تنظیمات توسط ادمین ---
    if user.id in ADMIN_EDIT_STATE and db.is_admin(user.id):
        field_key = ADMIN_EDIT_STATE.pop(user.id)
        db.set_setting(field_key, text)
        await update.message.reply_text(
            "✅ مقدار جدید ذخیره شد.", reply_markup=admin_panel_keyboard()
        )
        return

    # --- افزودن/حذف ادمین توسط مالک ---
    if user.id in ADMIN_MANAGE_STATE and user.id == config.OWNER_ID:
        action = ADMIN_MANAGE_STATE.pop(user.id)
        if not text.isdigit():
            await update.message.reply_text(
                "لطفا فقط آیدی عددی معتبر ارسال کنید.", reply_markup=admin_admins_keyboard()
            )
            return
        target_id = int(text)
        if action == "add":
            db.add_admin(target_id)
            await update.message.reply_text(
                f"✅ کاربر `{target_id}` به‌عنوان ادمین اضافه شد.",
                reply_markup=admin_admins_keyboard(),
                parse_mode=ParseMode.MARKDOWN,
            )
        else:
            db.remove_admin(target_id)
            await update.message.reply_text(
                f"✅ دسترسی ادمین کاربر `{target_id}` حذف شد.",
                reply_markup=admin_admins_keyboard(),
                parse_mode=ParseMode.MARKDOWN,
            )
        return

    # --- مرحله ثبت مبلغ واریزی ---
    if user.id in AWAITING_DEPOSIT_AMOUNT:
        AWAITING_DEPOSIT_AMOUNT.discard(user.id)
        amount_digits = "".join(ch for ch in text if ch.isdigit())
        if not amount_digits:
            await update.message.reply_text(
                "لطفا فقط عدد مبلغ واریزی را ارسال کنید.",
                reply_markup=back_button("back_main"),
            )
            return
        amount = int(amount_digits)
        deposit_id = db.add_deposit_request(user.id, amount)
        AWAITING_DEPOSIT_RECEIPT[user.id] = deposit_id
        await update.message.reply_text(
            f"مبلغ {amount:,} تومان ثبت شد.\n\n"
            "2️⃣ حالا لطفا عکس رسید پرداخت خود را ارسال کنید.",
            reply_markup=back_button("back_main"),
        )
        return

    # --- مرحله ارسال پیام پشتیبانی ---
    if user.id in AWAITING_SUPPORT_MESSAGE:
        AWAITING_SUPPORT_MESSAGE.discard(user.id)
        await update.message.reply_text(
            "✅ پیام شما برای پشتیبانی ارسال شد.", reply_markup=back_button("back_main")
        )
        for admin_id in db.get_admin_ids():
            try:
                await context.bot.send_message(
                    admin_id,
                    f"📮 پیام پشتیبانی جدید\n"
                    f"از طرف: {user.id} (@{user.username or '---'})\n\n"
                    f"{text}",
                )
            except Exception as e:
                logger.warning("Could not notify admin %s: %s", admin_id, e)
        return

    # پیام آزاد -> نمایش منو
    db.ensure_user(user.id, user.username or "", user.full_name or "")
    await update.message.reply_text(welcome_text(), reply_markup=main_menu_keyboard(user.id))


# ============================================================
# دستور ورود سریع به پنل مدیریت
# ============================================================

async def admin_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if not db.is_admin(user.id):
        return
    clear_user_states(user.id)
    await update.message.reply_text(
        "⚙️ پنل مدیریت ربات\nیکی از گزینه‌ها را انتخاب کنید:",
        reply_markup=admin_panel_keyboard(),
    )


# ============================================================
# محافظ خطای سراسری - هیچ دکمه‌ای نباید بدون پاسخ/توضیح بماند
# ============================================================

async def global_error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    logger.error("خطای مدیریت‌نشده در پردازش آپدیت: %s", context.error, exc_info=context.error)

    if isinstance(update, Update):
        try:
            if update.callback_query:
                await update.callback_query.answer(
                    "⚠️ خطایی رخ داد. لطفا دوباره تلاش کنید یا /start را بزنید.",
                    show_alert=True,
                )
            elif update.effective_message:
                await update.effective_message.reply_text(
                    "⚠️ خطایی رخ داد. لطفا دوباره تلاش کنید یا /start را بزنید."
                )
        except Exception as e:
            logger.warning("ارسال پیام خطا به کاربر هم ناموفق بود: %s", e)


# ============================================================
# ثبت‌نام هندلرها و اجرای ربات
# ============================================================

def main():
    if not config.OWNER_ID:
        logger.warning(
            "OWNER_ID تنظیم نشده است! تا زمانی که آیدی عددی خودتان را در config.py "
            "قرار ندهید، هیچ‌کس به پنل مدیریت دسترسی نخواهد داشت."
        )

    db.init_db()

    app = Application.builder().token(config.BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("admin", admin_command))

    app.add_handler(CallbackQueryHandler(show_main_menu, pattern="^back_main$"))
    app.add_handler(CallbackQueryHandler(check_join, pattern="^check_join$"))
    app.add_handler(CallbackQueryHandler(noop_callback, pattern="^noop$"))
    app.add_handler(CallbackQueryHandler(buy_service, pattern="^buy_service$"))
    app.add_handler(CallbackQueryHandler(show_plan_detail, pattern=r"^plan_\d+$"))
    app.add_handler(CallbackQueryHandler(confirm_purchase, pattern=r"^confirm_\d+$"))
    app.add_handler(CallbackQueryHandler(my_services, pattern="^my_services$"))
    app.add_handler(CallbackQueryHandler(add_balance, pattern="^add_balance$"))
    app.add_handler(CallbackQueryHandler(charge_card, pattern="^charge_card$"))
    app.add_handler(CallbackQueryHandler(my_profile, pattern="^my_profile$"))
    app.add_handler(CallbackQueryHandler(test_service, pattern="^test_service$"))
    app.add_handler(CallbackQueryHandler(support, pattern="^support$"))
    app.add_handler(CallbackQueryHandler(guide, pattern="^guide$"))
    app.add_handler(CallbackQueryHandler(purchase_reports, pattern="^purchase_reports$"))
    app.add_handler(CallbackQueryHandler(show_custom_button, pattern=r"^custom_\d+$"))

    # پنل مدیریت
    app.add_handler(CallbackQueryHandler(admin_panel, pattern="^admin_panel$"))
    app.add_handler(CallbackQueryHandler(admin_stats, pattern="^adm_stats$"))
    app.add_handler(CallbackQueryHandler(admin_card_settings, pattern="^adm_card_settings$"))
    app.add_handler(CallbackQueryHandler(admin_texts_menu, pattern="^adm_texts$"))
    app.add_handler(CallbackQueryHandler(admin_buttons_menu, pattern="^adm_buttons$"))
    app.add_handler(CallbackQueryHandler(admin_admins_menu, pattern="^adm_admins$"))
    app.add_handler(CallbackQueryHandler(admin_list_admins, pattern="^adm_list_admins$"))
    app.add_handler(CallbackQueryHandler(admin_add_admin_start, pattern="^adm_add_admin$"))
    app.add_handler(CallbackQueryHandler(admin_remove_admin_start, pattern="^adm_remove_admin$"))
    app.add_handler(CallbackQueryHandler(admin_cancel_edit, pattern="^adm_cancel_edit$"))

    # عضویت اجباری کانال
    app.add_handler(CallbackQueryHandler(admin_channels_menu, pattern="^adm_channels$"))
    app.add_handler(CallbackQueryHandler(admin_add_channel_start, pattern="^adm_add_channel$"))
    app.add_handler(CallbackQueryHandler(admin_remove_channel, pattern=r"^adm_del_channel_\d+$"))

    # دکمه‌های سفارشی منو
    app.add_handler(CallbackQueryHandler(admin_custom_buttons_menu, pattern="^adm_custom_buttons$"))
    app.add_handler(CallbackQueryHandler(admin_add_custom_start, pattern="^adm_add_custom$"))
    app.add_handler(CallbackQueryHandler(admin_remove_custom_button, pattern=r"^adm_del_custom_\d+$"))
    app.add_handler(CallbackQueryHandler(admin_custom_type_choice, pattern="^ctype_(text|url)$"))

    # پیام همگانی
    app.add_handler(CallbackQueryHandler(admin_broadcast_start, pattern="^adm_broadcast_start$"))
    app.add_handler(CallbackQueryHandler(broadcast_send, pattern="^bc_send$"))
    app.add_handler(CallbackQueryHandler(broadcast_cancel, pattern="^bc_cancel$"))

    # این باید بعد از موارد بالا ثبت شود چون الگوی آن با adm_edit_* دیگر تداخلی ندارد
    app.add_handler(CallbackQueryHandler(admin_edit_field_start, pattern="^adm_edit_"))

    # تایید/رد رسید
    app.add_handler(CallbackQueryHandler(deposit_decision, pattern=r"^dep_(ok|no)_\d+$"))

    # روتر اولویت‌دار ادمین - باید قبل از handle_photo/handle_text ثبت شود (group=-1)
    app.add_handler(MessageHandler(filters.ALL & ~filters.COMMAND, admin_state_router), group=-1)

    app.add_handler(MessageHandler(filters.PHOTO, handle_photo))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))

    app.add_error_handler(global_error_handler)

    logger.info("Bot started.")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
