"""
cat-feed-tracker / server/app/line/webhook.py
Logic for queries, setting changes and weight records from LINE
"""

import os
import logging
from datetime import datetime, timezone, timedelta
from linebot.v3.messaging import (
    Configuration,
    ApiClient,
    MessagingApi,
    ReplyMessageRequest,
    TextMessage,
)
from app.db.connection import get_conn
from app.line.notify import build_today_message
from app.config import CAT_PROFILES, get_tz, TZ_NAME

logger = logging.getLogger(__name__)

# ── State management ──────────────────────────────────────────────────────────
_waiting_limit_input: set[str] = set()
_waiting_weight_cat: set[str] = set()  # waiting for a cat number
_waiting_weight_input: dict[str, int] = {}  # user_id → cat_id, waiting for a weight value

# Built from config/cats.yaml (1-indexed)
CAT_NAMES = {i + 1: cat["name"] for i, cat in enumerate(CAT_PROFILES)}
CAT_EMOJI = {i + 1: cat["emoji"] for i, cat in enumerate(CAT_PROFILES)}


# ── Shared utilities ──────────────────────────────────────────────────────────
def _reply(reply_token: str, text: str) -> None:
    config = Configuration(access_token=os.getenv("LINE_CHANNEL_ACCESS_TOKEN", ""))
    api = MessagingApi(ApiClient(config))
    api.reply_message(
        ReplyMessageRequest(
            reply_token=reply_token,
            messages=[TextMessage(text=text)],
        )
    )


def _set_rule(key: str, value: str) -> None:
    conn = get_conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE feeding_rules SET value = %s, updated_at = NOW() WHERE key = %s",
                    (value, key),
                )
    finally:
        conn.close()


def _clear_all_states(user_id: str) -> None:
    """Clear every waiting state (used on cancel)"""
    _waiting_limit_input.discard(user_id)
    _waiting_weight_cat.discard(user_id)
    _waiting_weight_input.pop(user_id, None)


# ── Existing handlers ─────────────────────────────────────────────────────────
def handle_today(reply_token: str) -> None:
    """Today's record: everything from 00:00 JST until now"""
    body = build_today_message()
    if body is None:
        body = "🐱 今日はまだ給餌の記録がありません"
    _reply(reply_token, body)


def handle_average(reply_token: str) -> None:
    """Weekly averages (last 4 weeks) and monthly averages (last 3 months)"""
    body = "🐱 給餌平均\n\n" + _build_average_text()
    _reply(reply_token, body)


def _build_average_text() -> str:
    """Return the feeding average text (also reused in the display after recording a weight).
    Averages count only days that have a record as valid days.
    """
    tz = get_tz()
    now_utc = datetime.now(timezone.utc)
    today_jst = now_utc.astimezone(tz).date()
    day_start_utc = datetime(
        today_jst.year, today_jst.month, today_jst.day, tzinfo=tz
    ).astimezone(timezone.utc)

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            week_lines = ["🍽️ 週平均（直近4週）"]
            for i in range(4):
                w_end = day_start_utc - timedelta(weeks=i)
                w_start = w_end - timedelta(weeks=1)
                cur.execute(
                    """
                    SELECT COUNT(*) AS total,
                           COUNT(DISTINCT ((received_at AT TIME ZONE %s)::date)) AS active_days
                    FROM feed_events
                    WHERE received_at >= %s AND received_at < %s
                    """,
                    (TZ_NAME, w_start, w_end),
                )
                total, active_days = cur.fetchone()
                avg = round(total / active_days, 1) if active_days > 0 else 0
                w_start_jst = w_start.astimezone(tz).date()
                w_end_jst = w_end.astimezone(tz).date()
                week_lines.append(
                    f"  {w_start_jst.strftime('%m/%d')}〜{w_end_jst.strftime('%m/%d')}  {avg}回/日（{active_days}日）"
                )

            month_lines = ["📅 月平均（直近3ヶ月）"]
            for i in range(3):
                target = today_jst.replace(day=1)
                for _ in range(i):
                    target = (target - timedelta(days=1)).replace(day=1)
                m_start_jst = target
                if target.month == 12:
                    m_end_jst = target.replace(year=target.year + 1, month=1, day=1)
                else:
                    m_end_jst = target.replace(month=target.month + 1, day=1)
                m_start_utc = datetime(
                    m_start_jst.year,
                    m_start_jst.month,
                    m_start_jst.day,
                    tzinfo=tz,
                ).astimezone(timezone.utc)
                m_end_utc = datetime(
                    m_end_jst.year,
                    m_end_jst.month,
                    m_end_jst.day,
                    tzinfo=tz,
                ).astimezone(timezone.utc)
                cur.execute(
                    """
                    SELECT COUNT(*) AS total,
                           COUNT(DISTINCT ((received_at AT TIME ZONE %s)::date)) AS active_days
                    FROM feed_events
                    WHERE received_at >= %s AND received_at < %s
                    """,
                    (TZ_NAME, m_start_utc, m_end_utc),
                )
                total, active_days = cur.fetchone()
                avg = round(total / active_days, 1) if active_days > 0 else 0
                month_lines.append(
                    f"  {m_start_jst.strftime('%Y/%m')}  {avg}回/日（{active_days}日）"
                )
    finally:
        conn.close()

    return "\n".join(week_lines) + "\n\n" + "\n".join(month_lines)


def handle_settings(reply_token: str) -> None:
    """Return the settings menu"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT value FROM feeding_rules WHERE key = 'notify_enabled'")
            enabled = cur.fetchone()[0] == "true"
            cur.execute("SELECT value FROM feeding_rules WHERE key = 'alert_limit'")
            limit = cur.fetchone()[0]
    finally:
        conn.close()

    status = "ON" if enabled else "OFF"
    body = (
        f"⚙️ 設定\n\n"
        f"通知：{status}\n"
        f"上限アラート：{limit}回\n\n"
        f"変更するには以下を送信してください：\n"
        f"・「通知オフ」または「通知オン」\n"
        f"・「上限変更」"
    )
    _reply(reply_token, body)


# ── Weight handlers ───────────────────────────────────────────────────────────
def handle_weight_start(reply_token: str) -> None:
    """Show the choice of cats and prompt for a number"""
    cat_lines = "\n".join(
        f"{i + 1}. {cat['emoji']} {cat['name']}"
        for i, cat in enumerate(CAT_PROFILES)
    )
    body = (
        "⚖️ 体重を記録します\n\n"
        "猫を選んでください：\n"
        f"{cat_lines}\n\n"
        "番号を送ってください\n"
        "（キャンセルする場合は「キャンセル」）"
    )
    _reply(reply_token, body)


def handle_weight_cat_selected(user_id: str, reply_token: str, cat_id: int) -> None:
    """Prompt for a weight value once a cat is chosen"""
    _waiting_weight_cat.discard(user_id)
    _waiting_weight_input[user_id] = cat_id
    cat_name = CAT_NAMES[cat_id]
    emoji = CAT_EMOJI[cat_id]
    _reply(
        reply_token,
        f"{emoji} {cat_name}の体重を測って入力してください\n"
        f"（例：5.6）\n\n"
        f"キャンセルする場合は「キャンセル」",
    )


def handle_weight_record(user_id: str, reply_token: str, text: str) -> None:
    """Save the weight to the DB and return the last 5 records + the feeding averages"""
    cat_id = _waiting_weight_input[user_id]
    cat_name = CAT_NAMES[cat_id]
    emoji = CAT_EMOJI[cat_id]

    # Validation
    try:
        weight = round(float(text), 1)
        if not (0.5 <= weight <= 20.0):
            raise ValueError("out of range")
    except ValueError:
        _reply(
            reply_token,
            "正しい体重を入力してください（例：5.6）\n"
            "キャンセルする場合は「キャンセル」",
        )
        return  # leave _waiting_weight_input as is (waiting for re-entry)

    # Save to the DB
    now_utc = datetime.now(timezone.utc)
    today_jst = now_utc.astimezone(get_tz()).date()

    conn = get_conn()
    try:
        with conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO cat_weights (cat_id, weight_kg, recorded_at)
                    VALUES (%s, %s, %s)
                    """,
                    (cat_id, weight, today_jst),
                )

        # Get the last 5 weights
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT weight_kg, recorded_at
                FROM cat_weights
                WHERE cat_id = %s
                ORDER BY recorded_at DESC, created_at DESC
                LIMIT 5
                """,
                (cat_id,),
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    _waiting_weight_input.pop(user_id, None)

    # Weight history text
    weight_lines = [f"✅ {emoji} {cat_name}の体重を記録しました\n"]
    weight_lines.append("📋 直近の体重：")
    for w, d in rows:
        marker = " ← 今回" if d == today_jst and w == weight else ""
        weight_lines.append(f"  {d.strftime('%m/%d')}  {float(w):.1f} kg{marker}")

    # Feeding averages (same content as the 「平均」 button)
    avg_text = _build_average_text()

    body = "\n".join(weight_lines) + "\n\n" + avg_text
    _reply(reply_token, body)


# ── Message routing ───────────────────────────────────────────────────────────
def handle_message(user_id: str, reply_token: str, text: str) -> None:
    text = text.strip()

    # Cancel is accepted from any state
    if text == "キャンセル":
        _clear_all_states(user_id)
        _reply(reply_token, "キャンセルしました。")
        return

    # ── Waiting for the limit count ──
    if user_id in _waiting_limit_input:
        if not text.isdigit():
            _reply(
                reply_token,
                "数字を入力してください。（キャンセルする場合は「キャンセル」）",
            )
            return
        new_limit = int(text)
        if new_limit < 1:
            _reply(reply_token, "1以上の数字を入力してください。")
            return
        conn = get_conn()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE feeding_rules SET value = %s, updated_at = NOW() WHERE key = 'alert_limit'",
                        (str(new_limit),),
                    )
        finally:
            conn.close()
        _waiting_limit_input.discard(user_id)
        _reply(
            reply_token, f"上限を{new_limit}回に変更しました。本日から適用されます。"
        )
        return

    # ── Waiting for a weight value ──
    if user_id in _waiting_weight_input:
        handle_weight_record(user_id, reply_token, text)
        return

    # ── Waiting for a cat number ──
    if user_id in _waiting_weight_cat:
        if text.isdigit() and 1 <= int(text) <= len(CAT_PROFILES):
            handle_weight_cat_selected(user_id, reply_token, int(text))
        else:
            valid = "・".join(str(i + 1) for i in range(len(CAT_PROFILES)))
            _reply(
                reply_token,
                f"{valid} のいずれかを送ってください。\n（キャンセルする場合は「キャンセル」）",
            )
        return

    # ── Normal commands ──
    if text == "今日の記録":
        handle_today(reply_token)
    elif text == "平均":
        handle_average(reply_token)
    elif text == "体重":
        _waiting_weight_cat.add(user_id)
        handle_weight_start(reply_token)
    elif text == "設定":
        handle_settings(reply_token)
    elif text == "通知オフ":
        _set_rule("notify_enabled", "false")
        _reply(reply_token, "🔕 通知をオフにしました。")
    elif text == "通知オン":
        _set_rule("notify_enabled", "true")
        _reply(reply_token, "🔔 通知をオンにしました。")
    elif text == "上限変更":
        conn = get_conn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT value FROM feeding_rules WHERE key = 'alert_limit'")
                current = cur.fetchone()[0]
        finally:
            conn.close()
        _waiting_limit_input.add(user_id)
        _reply(
            reply_token,
            f"1日の上限を何回にしますか？（現在：{current}回）\n"
            f"（キャンセルする場合は「キャンセル」）",
        )
