from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any, Tuple
from .models import User
from .db import db


class UserRepository:
    @staticmethod
    def _now_iso() -> str:
        return datetime.utcnow().isoformat()

    @classmethod
    async def get_or_create_user(
        cls,
        user_id: int,
        username: Optional[str],
        first_name: Optional[str],
        last_name: Optional[str],
        utm_source: Optional[str] = None,
        referrer_id: Optional[int] = None
    ) -> Tuple[User, bool]:
        """
        Отримує або реєструє користувача.
        Повертає (User, is_new: bool).
        """
        now = cls._now_iso()
        clean_source = (utm_source.strip() if utm_source and utm_source.strip() else "direct")[:64]

        row = await db.fetch_one("SELECT * FROM users WHERE user_id = ?", user_id)

        if row:
            # Оновлюємо активність та профіль
            existing_utm = row.get("utm_source") or "direct"
            if existing_utm in ("direct", "") and clean_source != "direct":
                await db.execute(
                    """
                    UPDATE users 
                    SET last_seen = ?, username = ?, first_name = ?, last_name = ?, utm_source = ?
                    WHERE user_id = ?
                    """,
                    now, username, first_name, last_name, clean_source, user_id
                )
                final_utm = clean_source
            else:
                await db.execute(
                    """
                    UPDATE users 
                    SET last_seen = ?, username = ?, first_name = ?, last_name = ?
                    WHERE user_id = ?
                    """,
                    now, username, first_name, last_name, user_id
                )
                final_utm = existing_utm

            user = User(
                user_id=row["user_id"],
                username=username,
                first_name=first_name,
                last_name=last_name,
                birth_date=row.get("birth_date"),
                utm_source=final_utm,
                referrer_id=row.get("referrer_id"),
                free_tarot_credits=row.get("free_tarot_credits", 1),
                paid_tarot_credits=row.get("paid_tarot_credits", 0),
                free_compat_credits=row.get("free_compat_credits", 1),
                paid_compat_credits=row.get("paid_compat_credits", 0),
                nudge_sent=row.get("nudge_sent", 0),
                is_blocked=row.get("is_blocked", 0),
                first_seen=row.get("first_seen", now),
                last_seen=now,
                lang=row.get("lang", "uk"),
                gender=row.get("gender")
            )
            return user, False
        else:
            # Новий користувач: 1 безкоштовний розклад Таро + 1 безкоштовна сумісність
            valid_referrer: Optional[int] = None
            if referrer_id and referrer_id != user_id:
                r_row = await db.fetch_one("SELECT user_id FROM users WHERE user_id = ?", referrer_id)
                if r_row:
                    valid_referrer = referrer_id

            await db.execute(
                """
                INSERT INTO users (
                    user_id, username, first_name, last_name, birth_date,
                    utm_source, referrer_id, free_tarot_credits, paid_tarot_credits,
                    free_compat_credits, paid_compat_credits, nudge_sent, is_blocked,
                    first_seen, last_seen, lang, gender
                ) VALUES (?, ?, ?, ?, NULL, ?, ?, 1, 0, 1, 0, 0, 0, ?, ?, 'uk', NULL)
                """,
                user_id, username, first_name, last_name, clean_source, valid_referrer, now, now
            )

            # Нараховуємо рефереру бонус: +1 розклад Таро та +1 перевірку сумісності
            if valid_referrer:
                await db.execute(
                    """
                    UPDATE users 
                    SET free_tarot_credits = free_tarot_credits + 1,
                        free_compat_credits = free_compat_credits + 1
                    WHERE user_id = ?
                    """,
                    valid_referrer
                )
                await db.execute(
                    "INSERT INTO events (user_id, event_name, payload, created_at) VALUES (?, 'referral_bonus', ?, ?)",
                    valid_referrer, str(user_id), now
                )

            await db.execute(
                "INSERT INTO events (user_id, event_name, payload, created_at) VALUES (?, 'bot_start', ?, ?)",
                user_id, clean_source, now
            )

            user = User(
                user_id=user_id,
                username=username,
                first_name=first_name,
                last_name=last_name,
                birth_date=None,
                utm_source=clean_source,
                referrer_id=valid_referrer,
                free_tarot_credits=1,
                paid_tarot_credits=0,
                free_compat_credits=1,
                paid_compat_credits=0,
                nudge_sent=0,
                is_blocked=0,
                first_seen=now,
                last_seen=now,
                lang="uk",
                gender=None
            )
            return user, True

    @classmethod
    async def get_user(cls, user_id: int) -> Optional[User]:
        row = await db.fetch_one("SELECT * FROM users WHERE user_id = ?", user_id)
        if not row:
            return None
        return User(
            user_id=row["user_id"],
            username=row.get("username"),
            first_name=row.get("first_name"),
            last_name=row.get("last_name"),
            birth_date=row.get("birth_date"),
            utm_source=row.get("utm_source", "direct"),
            referrer_id=row.get("referrer_id"),
            free_tarot_credits=row.get("free_tarot_credits", 1),
            paid_tarot_credits=row.get("paid_tarot_credits", 0),
            free_compat_credits=row.get("free_compat_credits", 1),
            paid_compat_credits=row.get("paid_compat_credits", 0),
            nudge_sent=row.get("nudge_sent", 0),
            is_blocked=row.get("is_blocked", 0),
            first_seen=row.get("first_seen", ""),
            last_seen=row.get("last_seen", ""),
            lang=row.get("lang", "uk"),
            gender=row.get("gender")
        )

    @classmethod
    async def update_user_language(cls, user_id: int, lang: str) -> None:
        clean_lang = "ru" if lang == "ru" else "uk"
        await db.execute("UPDATE users SET lang = ? WHERE user_id = ?", clean_lang, user_id)

    @classmethod
    async def get_user_language(cls, user_id: int) -> str:
        row = await db.fetch_one("SELECT lang FROM users WHERE user_id = ?", user_id)
        if row and row.get("lang"):
            return str(row["lang"])
        return "uk"

    @classmethod
    async def set_user_gender(cls, user_id: int, gender: Optional[str]) -> None:
        """Оновлює стать користувача ('female' або 'male')."""
        clean_gender = gender.lower() if gender and gender.lower() in ("female", "male") else None
        await db.execute("UPDATE users SET gender = ? WHERE user_id = ?", clean_gender, user_id)

    @classmethod
    async def get_user_gender(cls, user_id: int) -> Optional[str]:
        """Отримує збережену стать користувача ('female', 'male' або None)."""
        row = await db.fetch_one("SELECT gender FROM users WHERE user_id = ?", user_id)
        if row and row.get("gender"):
            return str(row["gender"])
        return None

    @classmethod
    async def update_birth_date(cls, user_id: int, birth_date: str) -> None:
        await db.execute("UPDATE users SET birth_date = ? WHERE user_id = ?", birth_date, user_id)

    @classmethod
    async def deduct_tarot_credit(cls, user_id: int) -> bool:
        """Списує 1 кредит Таро (спочатку безкоштовний, потім платний)."""
        row = await db.fetch_one(
            "SELECT free_tarot_credits, paid_tarot_credits FROM users WHERE user_id = ?",
            user_id
        )
        if not row:
            return False

        free_c = row.get("free_tarot_credits", 0)
        paid_c = row.get("paid_tarot_credits", 0)

        if free_c > 0:
            # Витрачено спільний вітальний безкоштовний кредит — обнуляємо спільний пул
            await db.execute(
                "UPDATE users SET free_tarot_credits = 0, free_compat_credits = 0 WHERE user_id = ?",
                user_id
            )
            return True
        elif paid_c > 0:
            await db.execute("UPDATE users SET paid_tarot_credits = paid_tarot_credits - 1 WHERE user_id = ?", user_id)
            return True
        return False

    @classmethod
    async def add_tarot_credits(cls, user_id: int, count: int, is_paid: bool = True) -> None:
        column = "paid_tarot_credits" if is_paid else "free_tarot_credits"
        await db.execute(f"UPDATE users SET {column} = {column} + ? WHERE user_id = ?", count, user_id)

    @classmethod
    async def deduct_compat_credit(cls, user_id: int) -> bool:
        """Списує 1 кредит перевірки сумісності (спочатку безкоштовний, потім платний)."""
        row = await db.fetch_one(
            "SELECT free_compat_credits, paid_compat_credits, free_tarot_credits FROM users WHERE user_id = ?",
            user_id
        )
        if not row:
            return False

        free_c = row.get("free_compat_credits", 0)
        paid_c = row.get("paid_compat_credits", 0)

        if free_c > 0:
            # Витрачено спільний вітальний безкоштовний кредит — обнуляємо спільний пул
            await db.execute(
                "UPDATE users SET free_compat_credits = 0, free_tarot_credits = 0 WHERE user_id = ?",
                user_id
            )
            return True
        elif paid_c > 0:
            await db.execute("UPDATE users SET paid_compat_credits = paid_compat_credits - 1 WHERE user_id = ?", user_id)
            return True
        return False

    @classmethod
    async def deduct_arcana_credit(cls, user_id: int) -> bool:
        """Списує вітальний кредит при виборі Персонального Аркана (обнуляє спільний пул)."""
        row = await db.fetch_one(
            "SELECT free_tarot_credits, free_compat_credits FROM users WHERE user_id = ?",
            user_id
        )
        if not row:
            return False

        free_t = row.get("free_tarot_credits", 0)
        free_c = row.get("free_compat_credits", 0)

        if free_t > 0 or free_c > 0:
            await db.execute(
                "UPDATE users SET free_tarot_credits = 0, free_compat_credits = 0 WHERE user_id = ?",
                user_id
            )
            return True
        return False

    @classmethod
    async def add_compat_credits(cls, user_id: int, count: int, is_paid: bool = True) -> None:
        column = "paid_compat_credits" if is_paid else "free_compat_credits"
        await db.execute(f"UPDATE users SET {column} = {column} + ? WHERE user_id = ?", count, user_id)

    @classmethod
    async def get_payment_by_charge_id(cls, charge_id: str) -> Optional[Dict[str, Any]]:
        """Отримує платіж за його telegram_payment_charge_id."""
        return await db.fetch_one(
            "SELECT * FROM payments WHERE telegram_payment_charge_id = ?",
            charge_id
        )

    @classmethod
    async def revoke_payment_credits(cls, user_id: int, product_type: str) -> str:
        """
        Анулює надані платні кредити або доступ при поверненні коштів (/refund).
        Захищено від від'ємного балансу (мінімум 0).
        """
        user = await cls.get_user(user_id)
        if not user:
            return "користувача не знайдено"

        if product_type in ("tarot_1", "tarot_discount"):
            new_bal = max(0, (user.paid_tarot_credits or 0) - 1)
            await db.execute("UPDATE users SET paid_tarot_credits = ? WHERE user_id = ?", new_bal, user_id)
            return f"-1 платний розклад Таро (новий баланс: {new_bal})"
        elif product_type == "tarot_3":
            new_bal = max(0, (user.paid_tarot_credits or 0) - 3)
            await db.execute("UPDATE users SET paid_tarot_credits = ? WHERE user_id = ?", new_bal, user_id)
            return f"-3 платні розклади Таро (новий баланс: {new_bal})"
        elif product_type == "compat_1":
            new_bal = max(0, (user.paid_compat_credits or 0) - 1)
            await db.execute("UPDATE users SET paid_compat_credits = ? WHERE user_id = ?", new_bal, user_id)
            return f"-1 платна перевірка сумісності (новий баланс: {new_bal})"
        elif product_type == "arcana_love":
            await db.execute("DELETE FROM arcana_unlocks WHERE user_id = ?", user_id)
            return "анульовано доступ до любовного сценарію Аркана"
        return "продукт без кредитів"

    @classmethod
    async def record_payment(
        cls,
        user_id: int,
        product_type: str,
        stars_amount: int,
        charge_id: str
    ) -> None:
        now = cls._now_iso()
        await db.execute(
            """
            INSERT INTO payments (user_id, product_type, stars_amount, telegram_payment_charge_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            user_id, product_type, stars_amount, charge_id, now
        )
        await db.execute(
            "INSERT INTO events (user_id, event_name, payload, created_at) VALUES (?, 'payment_success', ?, ?)",
            user_id, f"{product_type}:{stars_amount}XTR", now
        )

    @classmethod
    async def record_event(cls, user_id: int, event_name: str, payload: Optional[str] = None) -> None:
        now = cls._now_iso()
        await db.execute(
            "INSERT INTO events (user_id, event_name, payload, created_at) VALUES (?, ?, ?, ?)",
            user_id, event_name, payload, now
        )

    @classmethod
    async def is_arcana_unlocked(cls, user_id: int) -> bool:
        row = await db.fetch_one("SELECT user_id FROM arcana_unlocks WHERE user_id = ?", user_id)
        return row is not None

    @classmethod
    async def unlock_arcana(cls, user_id: int) -> None:
        now = cls._now_iso()
        await db.execute(
            """
            INSERT INTO arcana_unlocks (user_id, unlocked_at) VALUES (?, ?)
            ON CONFLICT (user_id) DO UPDATE SET unlocked_at = EXCLUDED.unlocked_at
            """,
            user_id, now
        )

    @classmethod
    async def get_referral_info(cls, user_id: int) -> Dict[str, Any]:
        count = await db.fetch_val("SELECT COUNT(*) FROM users WHERE referrer_id = ?", user_id)
        return {"invited_count": count or 0}

    # --- Кэширование Арканов ---
    @classmethod
    async def get_arcana_cache(cls, user_id: int, birth_date: str) -> Optional[Dict[str, Any]]:
        return await db.fetch_one(
            "SELECT * FROM arcana_cache WHERE user_id = ? AND birth_date = ?",
            user_id, birth_date
        )

    @classmethod
    async def save_arcana_portrait(cls, user_id: int, birth_date: str, portrait_text: str) -> None:
        now = cls._now_iso()
        await db.execute(
            """
            INSERT INTO arcana_cache (user_id, birth_date, base_portrait, love_scenario, created_at)
            VALUES (?, ?, ?, NULL, ?)
            ON CONFLICT (user_id, birth_date) DO UPDATE SET base_portrait = EXCLUDED.base_portrait
            """,
            user_id, birth_date, portrait_text, now
        )

    @classmethod
    async def save_arcana_love(cls, user_id: int, birth_date: str, love_scenario: str) -> None:
        now = cls._now_iso()
        await db.execute(
            """
            INSERT INTO arcana_cache (user_id, birth_date, base_portrait, love_scenario, created_at)
            VALUES (?, ?, NULL, ?, ?)
            ON CONFLICT (user_id, birth_date) DO UPDATE SET love_scenario = EXCLUDED.love_scenario
            """,
            user_id, birth_date, love_scenario, now
        )

    # --- История раскладов ---
    @classmethod
    async def add_reading_history(cls, user_id: int, reading_type: str, title: str, content: str) -> None:
        now = cls._now_iso()
        await db.execute(
            """
            INSERT INTO readings_history (user_id, reading_type, title, content, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            user_id, reading_type, title, content, now
        )

    @classmethod
    async def get_readings_history(cls, user_id: int, limit: int = 5) -> List[Dict[str, Any]]:
        return await db.fetch_all(
            """
            SELECT id, reading_type, title, content, created_at
            FROM readings_history
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            user_id, limit
        )

    @classmethod
    async def get_reading_by_id(cls, reading_id: int, user_id: int) -> Optional[Dict[str, Any]]:
        return await db.fetch_one(
            "SELECT * FROM readings_history WHERE id = ? AND user_id = ?",
            reading_id, user_id
        )

    # --- Юнит-экономика LLM ---
    @classmethod
    async def record_llm_usage(
        cls,
        user_id: int,
        feature: str,
        model: str,
        prompt_tokens: int,
        completion_tokens: int
    ) -> None:
        now = cls._now_iso()
        await db.execute(
            """
            INSERT INTO llm_usage (user_id, feature, model, prompt_tokens, completion_tokens, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            user_id, feature, model, prompt_tokens, completion_tokens, now
        )

    @classmethod
    async def get_llm_usage_stats(cls) -> Dict[str, Any]:
        since_24h = (datetime.utcnow() - timedelta(days=1)).isoformat()
        row_24h = await db.fetch_one(
            """
            SELECT 
                COALESCE(SUM(prompt_tokens), 0) as p_tokens,
                COALESCE(SUM(completion_tokens), 0) as c_tokens,
                COUNT(*) as req_count
            FROM llm_usage
            WHERE created_at >= ?
            """,
            since_24h
        )
        row_all = await db.fetch_one(
            """
            SELECT 
                COALESCE(SUM(prompt_tokens), 0) as p_tokens,
                COALESCE(SUM(completion_tokens), 0) as c_tokens,
                COUNT(*) as req_count
            FROM llm_usage
            """
        )
        return {
            "tokens_24h": {
                "prompt": row_24h["p_tokens"] if row_24h else 0,
                "completion": row_24h["c_tokens"] if row_24h else 0,
                "total": (row_24h["p_tokens"] + row_24h["c_tokens"]) if row_24h else 0,
                "requests": row_24h["req_count"] if row_24h else 0
            },
            "tokens_all": {
                "prompt": row_all["p_tokens"] if row_all else 0,
                "completion": row_all["c_tokens"] if row_all else 0,
                "total": (row_all["p_tokens"] + row_all["c_tokens"]) if row_all else 0,
                "requests": row_all["req_count"] if row_all else 0
            }
        }

    # --- Retention Дожим ---
    @classmethod
    async def get_users_for_nudge(cls) -> List[Dict[str, Any]]:
        """
        Знаходить користувачів для м'якого дожиму:
        - старт бота від 2 до 24 годин тому;
        - мають невикористаний безкоштовний кредит (Таро або Сумісність);
        - жодного завершеного аналізу;
        - nudge_sent = 0 та не заблокували бота.
        """
        now = datetime.utcnow()
        since_24h = (now - timedelta(hours=24)).isoformat()
        since_2h = (now - timedelta(hours=2)).isoformat()

        query = """
            SELECT u.user_id, u.first_name, u.utm_source, u.lang
            FROM users u
            WHERE u.first_seen >= ? AND u.first_seen <= ?
              AND (u.free_tarot_credits >= 1 OR u.free_compat_credits >= 1)
              AND (u.nudge_sent IS NULL OR u.nudge_sent = 0)
              AND (u.is_blocked IS NULL OR u.is_blocked = 0)
              AND NOT EXISTS (
                  SELECT 1 FROM events e WHERE e.user_id = u.user_id AND e.event_name IN ('tarot_completed', 'compat_completed')
              )
            LIMIT 50;
        """
        return await db.fetch_all(query, since_24h, since_2h)

    @classmethod
    async def get_users_for_paywall_recovery(cls) -> List[Dict[str, Any]]:
        """
        Знаходить користувачів для дожиму з кинутих пейволів:
        - побачили paywall_tarot_shown або paywall_compat_shown від 45 до 90 хвилин тому;
        - ще не отримували paywall_nudge_sent;
        - не мають успішних платежів після показу пейволу;
        - не заблокували бота.
        """
        now = datetime.utcnow()
        since_90m = (now - timedelta(minutes=90)).isoformat()
        until_45m = (now - timedelta(minutes=45)).isoformat()

        query = """
            SELECT DISTINCT u.user_id, u.first_name, u.lang, u.gender
            FROM users u
            JOIN events e ON e.user_id = u.user_id
            WHERE e.event_name IN ('paywall_tarot_shown', 'paywall_compat_shown')
              AND e.created_at >= ? AND e.created_at <= ?
              AND (u.is_blocked IS NULL OR u.is_blocked = 0)
              AND NOT EXISTS (
                  SELECT 1 FROM events e2 
                  WHERE e2.user_id = u.user_id 
                    AND e2.event_name = 'paywall_nudge_sent'
              )
              AND NOT EXISTS (
                  SELECT 1 FROM payments p 
                  WHERE p.user_id = u.user_id 
                    AND p.created_at >= e.created_at
              )
            LIMIT 50;
        """
        return await db.fetch_all(query, since_90m, until_45m)

    @classmethod
    async def mark_nudge_sent(cls, user_id: int) -> None:
        await db.execute("UPDATE users SET nudge_sent = 1 WHERE user_id = ?", user_id)

    @classmethod
    async def mark_user_blocked(cls, user_id: int) -> None:
        await db.execute("UPDATE users SET is_blocked = 1, nudge_sent = 1 WHERE user_id = ?", user_id)

    # --- Сегменти розсилки (Broadcast) ---
    @classmethod
    async def get_broadcast_recipients(cls, segment: str) -> List[int]:
        if segment == "all":
            rows = await db.fetch_all(
                "SELECT user_id FROM users WHERE (is_blocked IS NULL OR is_blocked = 0)"
            )
        elif segment == "no_payments":
            query = """
                SELECT u.user_id 
                FROM users u 
                WHERE (u.is_blocked IS NULL OR u.is_blocked = 0)
                  AND NOT EXISTS (SELECT 1 FROM payments p WHERE p.user_id = u.user_id)
            """
            rows = await db.fetch_all(query)
        elif segment == "paid":
            query = """
                SELECT DISTINCT u.user_id 
                FROM users u 
                JOIN payments p ON u.user_id = p.user_id 
                WHERE (u.is_blocked IS NULL OR u.is_blocked = 0)
            """
            rows = await db.fetch_all(query)
        else:
            rows = []

        return [r["user_id"] for r in rows]

    # --- Аналітика для /admin ---
    @classmethod
    async def get_admin_metrics(cls) -> Dict[str, Any]:
        """Зведені метрики для панелі керування /admin."""
        total_users = await db.fetch_val("SELECT COUNT(*) FROM users") or 0

        today_prefix = datetime.utcnow().strftime("%Y-%m-%d")
        new_today = await db.fetch_val("SELECT COUNT(*) FROM users WHERE first_seen LIKE ?", f"{today_prefix}%") or 0

        since_24h = (datetime.utcnow() - timedelta(days=1)).isoformat()
        active_24h = await db.fetch_val("SELECT COUNT(*) FROM users WHERE last_seen >= ?", since_24h) or 0

        first_action_users = await db.fetch_val(
            "SELECT COUNT(DISTINCT user_id) FROM events WHERE event_name IN ('tarot_completed', 'compat_completed', 'arcana_completed')"
        ) or 0

        tarot_done_users = await db.fetch_val(
            "SELECT COUNT(DISTINCT user_id) FROM events WHERE event_name = 'tarot_completed'"
        ) or 0

        compat_done_users = await db.fetch_val(
            "SELECT COUNT(DISTINCT user_id) FROM events WHERE event_name = 'compat_completed'"
        ) or 0

        arcana_done_users = await db.fetch_val(
            "SELECT COUNT(DISTINCT user_id) FROM events WHERE event_name = 'arcana_completed'"
        ) or 0

        paywall_users = await db.fetch_val(
            "SELECT COUNT(DISTINCT user_id) FROM events WHERE event_name LIKE 'paywall%'"
        ) or 0

        clicked_pay_users = await db.fetch_val(
            "SELECT COUNT(DISTINCT user_id) FROM events WHERE event_name = 'clicked_pay'"
        ) or 0

        p_row = await db.fetch_one(
            "SELECT COUNT(*) as cnt, COALESCE(SUM(stars_amount), 0) as stars FROM payments"
        )
        payments_count = p_row["cnt"] if p_row else 0
        total_stars = p_row["stars"] if p_row else 0

        return {
            "total_users": total_users,
            "new_today": new_today,
            "active_24h": active_24h,
            "first_action_users": first_action_users,
            "tarot_done_users": tarot_done_users,
            "compat_done_users": compat_done_users,
            "arcana_done_users": arcana_done_users,
            "paywall_users": paywall_users,
            "clicked_pay_users": clicked_pay_users,
            "payments_count": payments_count,
            "total_stars": total_stars
        }

    @classmethod
    async def get_utm_funnel(cls) -> List[Dict[str, Any]]:
        """Воронка конверсії за UTM-джерелами."""
        query = """
            SELECT 
                COALESCE(u.utm_source, 'direct') as utm_source,
                COUNT(DISTINCT u.user_id) as total_starts,
                COUNT(DISTINCT CASE WHEN e.event_name IN ('tarot_completed', 'compat_completed', 'arcana_completed') THEN u.user_id END) as first_action_done,
                COUNT(DISTINCT CASE WHEN e.event_name = 'tarot_completed' THEN u.user_id END) as tarot_completed,
                COUNT(DISTINCT CASE WHEN e.event_name = 'compat_completed' THEN u.user_id END) as compat_completed,
                COUNT(DISTINCT CASE WHEN e.event_name = 'arcana_completed' THEN u.user_id END) as arcana_completed,
                COUNT(DISTINCT CASE WHEN e.event_name LIKE 'paywall%' THEN u.user_id END) as saw_paywall,
                COUNT(DISTINCT CASE WHEN e.event_name = 'clicked_pay' THEN u.user_id END) as clicked_pay,
                COALESCE(MAX(pay_agg.paying_users), 0) as paying_users,
                COALESCE(MAX(pay_agg.payments_count), 0) as payments_count,
                COALESCE(MAX(pay_agg.total_stars), 0) as total_stars
            FROM users u
            LEFT JOIN events e ON u.user_id = e.user_id
            LEFT JOIN (
                SELECT 
                    COALESCE(u2.utm_source, 'direct') as utm_source,
                    COUNT(DISTINCT p.user_id) as paying_users,
                    COUNT(p.id) as payments_count,
                    COALESCE(SUM(p.stars_amount), 0) as total_stars
                FROM payments p
                JOIN users u2 ON p.user_id = u2.user_id
                GROUP BY COALESCE(u2.utm_source, 'direct')
            ) pay_agg ON COALESCE(u.utm_source, 'direct') = pay_agg.utm_source
            GROUP BY COALESCE(u.utm_source, 'direct')
            ORDER BY total_starts DESC;
        """
        return await db.fetch_all(query)

    @classmethod
    async def get_all_users(cls) -> List[Dict[str, Any]]:
        """Вивантаження списку лідів у CSV."""
        return await db.fetch_all("SELECT * FROM users ORDER BY first_seen DESC")
