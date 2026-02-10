#!/usr/bin/env python3
"""
Standoff 2 Boost Bot - Полная версия с двумя способами оплаты и системой банов
"""

import os
import sys
import logging
import json
import time
import uuid
import requests
from datetime import datetime, timedelta
import telebot
from telebot import types

# ========== КОНФИГУРАЦИЯ ==========
TELEGRAM_BOT_TOKEN = "8476067932:AAGghtF7-MEoE8medCKbhSxTaEoGs2d2rpI"
ADMIN_USER_ID = 7520336008
CRYPTOBOT_API_TOKEN = "510899:AA0z7sc0sYEp5wjiIbzoGD5aBNIYsVlWVQW"
BOT_USERNAME = "InfoBoostSo2Bot"

# Тарифы подписок (два способа оплаты)
SUBSCRIPTION_PLANS = {
    'crypto_30days': {'price': 1.0, 'days': 30, 'name': '30 дней', 'emoji': '🟢', 'asset': 'USDT', 'type': 'crypto'},
    'crypto_180days': {'price': 3.0, 'days': 180, 'name': '6 месяцев', 'emoji': '🟡', 'asset': 'USDT', 'type': 'crypto'},
    'crypto_365days': {'price': 5.0, 'days': 365, 'name': '1 год', 'emoji': '🔴', 'asset': 'USDT', 'type': 'crypto'},
    'card_30days': {'price': 100, 'days': 30, 'name': '30 дней', 'emoji': '🟢', 'asset': 'RUB', 'type': 'card'},
    'card_180days': {'price': 300, 'days': 180, 'name': '6 месяцев', 'emoji': '🟡', 'asset': 'RUB', 'type': 'card'},
    'card_365days': {'price': 500, 'days': 365, 'name': '1 год', 'emoji': '🔴', 'asset': 'RUB', 'type': 'card'}
}

# Реферальная система
REFERRAL_REWARDS = {
    'visit': 1,
    'buy_30days': 5,
    'buy_180days': 10,
    'buy_365days': 15
}

# Уровни опасности
DANGER_LEVELS = {
    'low': {'emoji': '🟢', 'name': 'Низкий', 'desc': 'Безопасно, можно смело покупать'},
    'medium': {'emoji': '🟡', 'name': 'Средний', 'desc': 'Будьте осторожны, покупайте на свое усмотрение'},
    'high': {'emoji': '🔴', 'name': 'Высокий',
             'desc': 'Высокий риск, но помните кто не рискует, тот не пьёт шампанского'}
}

# Реквизиты для оплаты картой
CARD_PAYMENT_DETAILS = {
    'card_number': '2202 2080 2810 7077',
    'card_holder': 'ИВАН',
    'bank': 'Сбербанк',
    'payment_codes': {}
}


# ========== СИСТЕМА ХРАНЕНИЯ С БАНАМИ ==========
class MemoryStorage:
    def __init__(self):
        self.users = {}
        self.payments = {}
        self.card_payments = {}
        self.referrals = []
        self.subscriptions = {}
        self.broadcasts = []
        self.bans = {}  # Новое: система банов {user_id: ban_info}
        self.admin_logs = []  # Новое: логи действий админа

    def add_user(self, user_id: int, username: str, first_name: str, last_name: str = "",
                 referral_code: str = None, referred_by: str = None):
        # Проверяем, не забанен ли пользователь
        if self.is_user_banned(user_id):
            logging.warning(f"❌ Забаненный пользователь {user_id} пытается зарегистрироваться")
            return None

        if not referral_code:
            referral_code = f"ref{user_id}{int(time.time()) % 10000}"

        if user_id not in self.users:
            self.users[user_id] = {
                'user_id': user_id,
                'username': username or "",
                'first_name': first_name,
                'last_name': last_name or "",
                'referral_code': referral_code,
                'referred_by': referred_by,
                'total_referrals': 0,
                'join_date': datetime.now().isoformat(),
                'subscription': None,
                'warnings': 0,  # Новое: количество предупреждений
                'last_warning': None  # Новое: дата последнего предупреждения
            }

            if referred_by and referred_by != str(user_id):
                referrer = self.get_user_by_referral_code(referred_by)
                if referrer and not self.is_user_banned(referrer['user_id']):
                    self.add_referral_reward(
                        referrer_id=referrer['user_id'],
                        referred_id=user_id,
                        reward_type='visit',
                        reward_days=REFERRAL_REWARDS['visit']
                    )

        return referral_code

    def get_user(self, user_id: int):
        # Проверяем, не забанен ли пользователь
        if self.is_user_banned(user_id):
            return {
                'user_id': user_id,
                'first_name': 'Забаненный',
                'last_name': 'Пользователь',
                'username': '',
                'is_banned': True
            }
        return self.users.get(user_id)

    def get_user_by_referral_code(self, referral_code: str):
        for user in self.users.values():
            if user.get('referral_code') == referral_code and not self.is_user_banned(user['user_id']):
                return user
        return None

    def update_subscription(self, user_id: int, days: int, subscription_type: str = '30days'):
        if self.is_user_banned(user_id):
            logging.warning(f"❌ Попытка обновить подписку забаненному пользователю {user_id}")
            return None

        if user_id not in self.users:
            return None

        user = self.users[user_id]
        current_time = datetime.now()

        if user.get('subscription') and user['subscription']['until'] > current_time:
            until_date = user['subscription']['until'] + timedelta(days=days)
        else:
            until_date = current_time + timedelta(days=days)

        user['subscription'] = {
            'until': until_date,
            'type': subscription_type,
            'added_days': days,
            'last_update': current_time.isoformat()
        }

        logging.info(f"✅ Подписка обновлена для пользователя {user_id}: добавлено {days} дней, до {until_date}")
        return until_date

    def add_subscription_days(self, user_id: int, days: int):
        if self.is_user_banned(user_id):
            return None

        user = self.get_user(user_id)
        if not user:
            return None

        current_time = datetime.now()

        if not user.get('subscription'):
            until_date = current_time + timedelta(days=days)
        else:
            if user['subscription']['until'] < current_time:
                until_date = current_time + timedelta(days=days)
            else:
                until_date = user['subscription']['until'] + timedelta(days=days)

        user['subscription'] = {
            'until': until_date,
            'type': user.get('subscription', {}).get('type', 'card_30days'),
            'added_days': user.get('subscription', {}).get('added_days', 0) + days,
            'last_update': current_time.isoformat()
        }

        return until_date

    def check_subscription(self, user_id: int):
        # Забаненные пользователи не имеют доступа к подписке
        if self.is_user_banned(user_id):
            return False, None, "забанен"

        user = self.get_user(user_id)
        if not user or not user.get('subscription'):
            return False, None, None

        subscription = user['subscription']
        current_time = datetime.now()

        if subscription['until'] > current_time:
            days_left = (subscription['until'] - current_time).days
            if (subscription['until'] - current_time).seconds > 0:
                days_left += 1
            return True, subscription['until'].strftime("%d.%m.%Y %H:%M"), str(days_left)
        else:
            return False, None, None

    def add_payment(self, user_id: int, amount: float, subscription_type: str, payment_id: str,
                    invoice_id: str = None):
        self.payments[payment_id] = {
            'user_id': user_id,
            'amount': amount,
            'subscription_type': subscription_type,
            'payment_id': payment_id,
            'invoice_id': invoice_id,
            'status': 'pending',
            'payment_method': 'crypto',
            'created_at': datetime.now().isoformat()
        }

    def add_card_payment(self, user_id: int, amount: float, subscription_type: str,
                         payment_id: str, payment_code: str):
        self.card_payments[payment_id] = {
            'user_id': user_id,
            'amount': amount,
            'subscription_type': subscription_type,
            'payment_id': payment_id,
            'payment_code': payment_code,
            'status': 'pending',
            'photo_id': None,
            'file_type': None,
            'screenshot_sent': False,
            'created_at': datetime.now().isoformat()
        }

        CARD_PAYMENT_DETAILS['payment_codes'][payment_code] = {
            'user_id': user_id,
            'plan': subscription_type,
            'status': 'pending',
            'payment_id': payment_id
        }

    def update_payment_status(self, payment_id: str, status: str):
        if payment_id in self.card_payments:
            self.card_payments[payment_id]['status'] = status
            payment = self.card_payments[payment_id]
            payment_code = payment.get('payment_code')
            if payment_code and payment_code in CARD_PAYMENT_DETAILS['payment_codes']:
                CARD_PAYMENT_DETAILS['payment_codes'][payment_code]['status'] = status

        elif payment_id in self.payments:
            self.payments[payment_id]['status'] = status

    def get_payment_by_id(self, payment_id: str):
        if payment_id in self.card_payments:
            return self.card_payments[payment_id]
        elif payment_id in self.payments:
            return self.payments[payment_id]

        for payment in list(self.card_payments.values()) + list(self.payments.values()):
            if payment.get('payment_id') == payment_id:
                return payment

        return None

    def get_card_payment_by_code(self, payment_code: str):
        for payment in self.card_payments.values():
            if payment.get('payment_code') == payment_code:
                return payment
        return None

    def add_referral_reward(self, referrer_id: int, referred_id: int,
                            reward_type: str, reward_days: int):
        # Проверяем, не забанены ли пользователи
        if self.is_user_banned(referrer_id) or self.is_user_banned(referred_id):
            return

        self.referrals.append({
            'referrer_id': referrer_id,
            'referred_id': referred_id,
            'reward_type': reward_type,
            'reward_days': reward_days,
            'created_at': datetime.now().isoformat()
        })

        referrer = self.get_user(referrer_id)
        if referrer:
            referrer['total_referrals'] = referrer.get('total_referrals', 0) + 1

        self.add_subscription_days(referrer_id, reward_days)

    def get_user_referrals(self, user_id: int):
        return [r for r in self.referrals if r['referrer_id'] == user_id]

    def get_subscribed_users(self):
        subscribed = []
        current_time = datetime.now()
        for user_id, user in self.users.items():
            # Исключаем забаненных пользователей
            if self.is_user_banned(user_id):
                continue

            if user.get('subscription') and user['subscription']['until'] > current_time:
                subscribed.append(user)
        return subscribed

    # ========== СИСТЕМА БАНОВ ==========
    def ban_user(self, user_id: int, admin_id: int, reason: str = "Нарушение правил",
                 ban_duration: int = None, permanent: bool = False):
        """Забанить пользователя"""
        if user_id == ADMIN_USER_ID:
            return False, "Нельзя забанить администратора"

        user = self.get_user(user_id)
        if not user:
            return False, "Пользователь не найден"

        if self.is_user_banned(user_id):
            return False, "Пользователь уже забанен"

        ban_info = {
            'user_id': user_id,
            'admin_id': admin_id,
            'reason': reason,
            'banned_at': datetime.now().isoformat(),
            'permanent': permanent,
            'active': True
        }

        if ban_duration and not permanent:
            ban_info['duration_days'] = ban_duration
            ban_info['unban_date'] = (datetime.now() + timedelta(days=ban_duration)).isoformat()
        else:
            ban_info['permanent'] = True

        self.bans[user_id] = ban_info

        # Добавляем в логи
        self.add_admin_log(admin_id, f"ban_user:{user_id}", f"Забанен пользователь {user_id}. Причина: {reason}")

        logging.info(f"🔨 Пользователь {user_id} забанен администратором {admin_id}. Причина: {reason}")
        return True, "Пользователь забанен"

    def unban_user(self, user_id: int, admin_id: int):
        """Разбанить пользователя"""
        if user_id not in self.bans:
            return False, "Пользователь не забанен"

        del self.bans[user_id]

        # Добавляем в логи
        self.add_admin_log(admin_id, f"unban_user:{user_id}", f"Разбанен пользователь {user_id}")

        logging.info(f"✅ Пользователь {user_id} разбанен администратором {admin_id}")
        return True, "Пользователь разбанен"

    def is_user_banned(self, user_id: int):
        """Проверить, забанен ли пользователь"""
        if user_id not in self.bans:
            return False

        ban_info = self.bans[user_id]
        if not ban_info.get('active', True):
            return False

        # Проверяем срок бана
        if ban_info.get('permanent', False):
            return True

        if 'unban_date' in ban_info:
            try:
                unban_date = datetime.fromisoformat(ban_info['unban_date'])
                if datetime.now() > unban_date:
                    # Срок бана истек
                    del self.bans[user_id]
                    return False
                return True
            except:
                return True

        return True

    def get_ban_info(self, user_id: int):
        """Получить информацию о бане пользователя"""
        if user_id not in self.bans:
            return None
        return self.bans[user_id]

    def add_warning(self, user_id: int, admin_id: int, reason: str = "Нарушение правил"):
        """Добавить предупреждение пользователю"""
        user = self.get_user(user_id)
        if not user:
            return False, "Пользователь не найден"

        user['warnings'] = user.get('warnings', 0) + 1
        user['last_warning'] = datetime.now().isoformat()

        # Если 3 предупреждения - бан на 7 дней
        if user['warnings'] >= 3:
            self.ban_user(user_id, admin_id, f"3 предупреждения: {reason}", 7)
            user['warnings'] = 0
            return True, "Пользователь получил 3 предупреждения и был забанен на 7 дней"

        # Добавляем в логи
        self.add_admin_log(admin_id, f"warning:{user_id}",
                           f"Предупреждение пользователю {user_id}. Причина: {reason}. Всего предупреждений: {user['warnings']}")

        return True, f"Предупреждение выдано. Всего предупреждений: {user['warnings']}/3"

    def clear_warnings(self, user_id: int, admin_id: int):
        """Снять все предупреждения"""
        user = self.get_user(user_id)
        if not user:
            return False, "Пользователь не найден"

        user['warnings'] = 0
        user['last_warning'] = None

        # Добавляем в логи
        self.add_admin_log(admin_id, f"clear_warnings:{user_id}", f"Сняты предупреждения у пользователя {user_id}")

        return True, "Все предупреждения сняты"

    def get_banned_users(self):
        """Получить список забаненных пользователей"""
        banned_users = []
        current_time = datetime.now()

        for user_id, ban_info in self.bans.items():
            if not ban_info.get('active', True):
                continue

            user = self.users.get(user_id, {})
            username = user.get('username', f"id{user_id}")
            first_name = user.get('first_name', 'Пользователь')

            ban_data = {
                'user_id': user_id,
                'username': username,
                'first_name': first_name,
                'reason': ban_info.get('reason', 'Не указана'),
                'banned_at': ban_info.get('banned_at', 'Неизвестно'),
                'admin_id': ban_info.get('admin_id', 'Неизвестно'),
                'permanent': ban_info.get('permanent', False)
            }

            if 'unban_date' in ban_info and not ban_info.get('permanent', False):
                try:
                    unban_date = datetime.fromisoformat(ban_info['unban_date'])
                    ban_data['unban_date'] = unban_date.strftime("%d.%m.%Y %H:%M")
                    ban_data['days_left'] = (unban_date - current_time).days
                except:
                    ban_data['unban_date'] = ban_info['unban_date']

            banned_users.append(ban_data)

        return banned_users

    def add_admin_log(self, admin_id: int, action: str, details: str):
        """Добавить запись в логи админа"""
        self.admin_logs.append({
            'admin_id': admin_id,
            'action': action,
            'details': details,
            'timestamp': datetime.now().isoformat()
        })

        # Ограничиваем размер логов (последние 1000 записей)
        if len(self.admin_logs) > 1000:
            self.admin_logs = self.admin_logs[-1000:]

    def get_admin_logs(self, limit: int = 50):
        """Получить логи админа"""
        return self.admin_logs[-limit:]

    # ========== СТАТИСТИКА ==========
    def get_stats(self):
        total_users = len(self.users)
        current_time = datetime.now()

        active_subs = len([u for u in self.users.values()
                           if u.get('subscription') and u['subscription']['until'] > current_time])

        crypto_revenue = 0
        for payment in self.payments.values():
            if payment['status'] == 'completed':
                crypto_revenue += payment['amount']

        card_revenue = 0
        for payment in self.card_payments.values():
            if payment['status'] == 'completed':
                card_revenue += payment['amount']

        total_referrals = sum(u.get('total_referrals', 0) for u in self.users.values())

        # Статистика по банам
        banned_count = len([uid for uid in self.bans if self.is_user_banned(uid)])
        warnings_count = sum(1 for u in self.users.values() if u.get('warnings', 0) > 0)

        return {
            'total_users': total_users,
            'active_subs': active_subs,
            'crypto_revenue': crypto_revenue,
            'card_revenue': card_revenue,
            'total_referrals': total_referrals,
            'banned_users': banned_count,
            'users_with_warnings': warnings_count
        }

    def save_to_file(self, filename="data.json"):
        data = {
            'users': {},
            'payments': self.payments,
            'card_payments': self.card_payments,
            'referrals': self.referrals,
            'broadcasts': self.broadcasts,
            'card_details': CARD_PAYMENT_DETAILS,
            'bans': self.bans,
            'admin_logs': self.admin_logs,
            'timestamp': datetime.now().isoformat()
        }

        for user_id, user in self.users.items():
            user_copy = user.copy()
            if user_copy.get('subscription') and isinstance(user_copy['subscription']['until'], datetime):
                user_copy['subscription']['until'] = user_copy['subscription']['until'].isoformat()
            data['users'][str(user_id)] = user_copy

        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2, default=str)
            logging.info(f"✅ Данные сохранены в {filename}")
        except Exception as e:
            logging.error(f"❌ Ошибка сохранения данных: {e}")

    def load_from_file(self, filename="data.json"):
        try:
            if os.path.exists(filename):
                with open(filename, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                self.users = {}
                for user_id_str, user_data in data.get('users', {}).items():
                    try:
                        user_id = int(user_id_str)
                    except:
                        user_id = user_id_str

                    if user_data.get('subscription') and isinstance(user_data['subscription']['until'], str):
                        user_data['subscription']['until'] = datetime.fromisoformat(user_data['subscription']['until'])

                    self.users[user_id] = user_data

                self.payments = data.get('payments', {})
                self.card_payments = data.get('card_payments', {})
                self.referrals = data.get('referrals', [])
                self.broadcasts = data.get('broadcasts', [])
                self.bans = data.get('bans', {})
                self.admin_logs = data.get('admin_logs', [])

                if 'card_details' in data:
                    CARD_PAYMENT_DETAILS.update(data['card_details'])

                logging.info(f"✅ Данные загружены из {filename}")
        except Exception as e:
            logging.error(f"❌ Ошибка загрузки данных: {e}")


storage = MemoryStorage()


# ========== CRYPTOBOT API ==========
class CryptoBotPayment:
    def __init__(self, api_token: str):
        self.api_token = api_token
        self.base_url = "https://pay.crypt.bot/api"
        self.headers = {
            "Crypto-Pay-API-Token": api_token,
            "Content-Type": "application/json"
        }

    def create_invoice(self, user_id: int, plan_key: str) -> dict:
        plan = SUBSCRIPTION_PLANS.get(plan_key, SUBSCRIPTION_PLANS['crypto_30days'])

        payload = {
            "asset": plan['asset'],
            "amount": str(plan['price']),
            "description": f"Подписка Standoff 2 - {plan['name']}",
            "hidden_message": f"user_id:{user_id}|plan:{plan_key}",
            "paid_btn_name": "callback",
            "paid_btn_url": f"https://t.me/{BOT_USERNAME}",
            "payload": f"{user_id}|{plan_key}|{int(time.time())}",
            "allow_comments": False,
            "allow_anonymous": False
        }

        try:
            response = requests.post(
                f"{self.base_url}/createInvoice",
                json=payload,
                headers=self.headers,
                timeout=30
            )

            if response.status_code == 200:
                data = response.json()
                if data.get('ok'):
                    invoice = data['result']
                    return {
                        'success': True,
                        'invoice_id': invoice['invoice_id'],
                        'pay_url': invoice['pay_url'],
                        'bot_invoice_url': invoice['bot_invoice_url'],
                        'amount': float(invoice['amount']),
                        'asset': invoice['asset']
                    }
                else:
                    return {'success': False, 'error': data.get('error', 'Unknown error')}
            else:
                return {'success': False, 'error': f"HTTP {response.status_code}"}

        except Exception as e:
            logging.error(f"Ошибка создания счета CryptoBot: {e}")
            return {'success': False, 'error': str(e)}

    def check_invoice(self, invoice_id: str) -> dict:
        try:
            response = requests.get(
                f"{self.base_url}/getInvoices?invoice_ids={invoice_id}",
                headers=self.headers,
                timeout=30
            )

            if response.status_code == 200:
                data = response.json()
                if data.get('ok') and data['result']['items']:
                    invoice = data['result']['items'][0]
                    return {
                        'success': True,
                        'status': invoice['status'],
                        'paid_at': invoice.get('paid_at'),
                        'payload': invoice.get('payload')
                    }
                else:
                    return {'success': False, 'error': data.get('error', 'Invoice not found')}
            else:
                return {'success': False, 'error': f"HTTP {response.status_code}"}

        except Exception as e:
            logging.error(f"Ошибка проверки счета CryptoBot: {e}")
            return {'success': False, 'error': str(e)}

    def get_me(self) -> dict:
        try:
            response = requests.get(
                f"{self.base_url}/getMe",
                headers=self.headers,
                timeout=30
            )

            if response.status_code == 200:
                data = response.json()
                if data.get('ok'):
                    return {'success': True, 'app_id': data['result']['app_id']}
                else:
                    return {'success': False, 'error': data.get('error', 'Auth failed')}
            else:
                return {'success': False, 'error': f"HTTP {response.status_code}"}

        except Exception as e:
            logging.error(f"Ошибка подключения к CryptoBot: {e}")
            return {'success': False, 'error': str(e)}


cryptobot = CryptoBotPayment(CRYPTOBOT_API_TOKEN)


# ========== ПЛАТЕЖНАЯ СИСТЕМА ==========
class PaymentSystem:
    @staticmethod
    def create_payment(user_id: int, plan_key: str):
        # Проверяем, не забанен ли пользователь
        if storage.is_user_banned(user_id):
            return {
                'success': False,
                'error': 'Вы забанены и не можете совершать покупки'
            }

        plan = SUBSCRIPTION_PLANS.get(plan_key, SUBSCRIPTION_PLANS['crypto_30days'])

        if plan['type'] == 'crypto':
            payment_id = f"crypto_{uuid.uuid4().hex[:8]}"
            invoice_result = cryptobot.create_invoice(user_id, plan_key)

            if invoice_result['success']:
                storage.add_payment(
                    user_id=user_id,
                    amount=plan['price'],
                    subscription_type=plan_key,
                    payment_id=payment_id,
                    invoice_id=invoice_result['invoice_id']
                )

                return {
                    'payment_id': payment_id,
                    'invoice_id': invoice_result['invoice_id'],
                    'pay_url': invoice_result['pay_url'],
                    'bot_invoice_url': invoice_result['bot_invoice_url'],
                    'amount': plan['price'],
                    'asset': plan['asset'],
                    'status': 'pending',
                    'payment_method': 'crypto',
                    'success': True
                }
            else:
                return {
                    'payment_id': payment_id,
                    'amount': plan['price'],
                    'status': 'pending',
                    'payment_method': 'crypto',
                    'success': False,
                    'error': invoice_result.get('error')
                }

        else:  # card payment
            payment_id = f"card_{uuid.uuid4().hex[:8]}"
            payment_code = str(uuid.uuid4())[:6].upper()

            storage.add_card_payment(
                user_id=user_id,
                amount=plan['price'],
                subscription_type=plan_key,
                payment_id=payment_id,
                payment_code=payment_code
            )

            return {
                'payment_id': payment_id,
                'payment_code': payment_code,
                'amount': plan['price'],
                'asset': plan['asset'],
                'status': 'pending',
                'payment_method': 'card',
                'success': True
            }


payment_system = PaymentSystem()

# ========== СОЗДАНИЕ БОТА ==========
bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN, parse_mode='HTML')

# ========== ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ ДЛЯ СОСТОЯНИЙ ==========
user_states = {}


# ========== ФУНКЦИИ ==========
def format_boost_message(text: str, danger_level: str = "medium", photo_id: str = None):
    danger = DANGER_LEVELS.get(danger_level, DANGER_LEVELS['medium'])
    current_time = datetime.now().strftime("%H:%M")
    current_date = datetime.now().strftime("%d.%m.%Y")

    message = (
        f"🎮 <b>СТАНДОФФ 2 - УВЕДОМЛЕНИЕ О БУСТЕ</b> 🎮\n\n"
        f"📝 <b>Сообщение:</b>\n{text}\n\n"
        f"────────────────────\n"
        f"⚠️ <b>Уровень опасности:</b> {danger['emoji']} {danger['name']}\n"
        f"📋 <b>Описание:</b> {danger['desc']}\n"
        f"🕐 <b>Время:</b> {current_time}\n"
        f"📅 <b>Дата:</b> {current_date}\n"
        f"────────────────────\n\n"
        f"<i>#буст #standoff2 #опасность_{danger_level}</i>"
    )

    return message, photo_id


def format_subscription_message(days_left: int, until_date: str, subscription_type: str = '30days'):
    plan = SUBSCRIPTION_PLANS.get(subscription_type, SUBSCRIPTION_PLANS['crypto_30days'])

    return (
        f"⭐ <b>ТВОЯ ПОДПИСКА</b>\n\n"
        f"✅ <b>Статус:</b> Активна\n"
        f"📅 <b>Тип:</b> {plan['emoji']} {plan['name']}\n"
        f"📆 <b>Действует до:</b> {until_date}\n"
        f"⏳ <b>Осталось дней:</b> {days_left}\n\n"
        f"Ты получаешь все уведомления о бустах!"
    )


def format_referral_info(user_data):
    referral_link = f"https://t.me/{BOT_USERNAME}?start=ref{user_data['referral_code']}"

    return (
        f"👥 <b>РЕФЕРАЛЬНАЯ СИСТЕМА</b>\n\n"
        f"📊 <b>Всего приглашено:</b> {user_data.get('total_referrals', 0)}\n"
        f"🔗 <b>Твоя реферальная ссылка:</b>\n<code>{referral_link}</code>\n\n"
        f"🎁 <b>Бонусы за приглашение:</b>\n"
        f"• За переход по ссылке: +{REFERRAL_REWARDS['visit']} день\n"
        f"• За покупку 30 дней: +{REFERRAL_REWARDS['buy_30days']} дней\n"
        f"• За покупку 6 месяцев: +{REFERRAL_REWARDS['buy_180days']} дней\n"
        f"• За покупку года: +{REFERRAL_REWARDS['buy_365days']} дней\n\n"
        f"<b>Скопируй ссылку выше и приглашай друзей!</b>"
    )


# ========== ОБРАБОТЧИКИ КОМАНД С ПРОВЕРКОЙ БАНА ==========
@bot.message_handler(commands=['start'])
def start_command(message):
    user = message.from_user

    # Проверяем, не забанен ли пользователь
    if storage.is_user_banned(user.id):
        ban_info = storage.get_ban_info(user.id)
        if ban_info:
            reason = ban_info.get('reason', 'Нарушение правил')
            banned_at = ban_info.get('banned_at', 'Неизвестно')

            if isinstance(banned_at, str):
                try:
                    banned_dt = datetime.fromisoformat(banned_at)
                    banned_at = banned_dt.strftime("%d.%m.%Y %H:%M")
                except:
                    pass

            if ban_info.get('permanent', False):
                ban_message = (
                    f"🚫 <b>ВЫ ЗАБАНЕНЫ НАВСЕГДА</b>\n\n"
                    f"🔨 <b>Причина:</b> {reason}\n"
                    f"📅 <b>Дата бана:</b> {banned_at}\n"
                    f"👮 <b>Администратор:</b> {ban_info.get('admin_id', 'Неизвестно')}\n\n"
                    f"<i>Для разблокировки обратитесь к администратору</i>"
                )
            else:
                if 'unban_date' in ban_info:
                    unban_date = ban_info['unban_date']
                    if isinstance(unban_date, str):
                        try:
                            unban_dt = datetime.fromisoformat(unban_date)
                            unban_date = unban_dt.strftime("%d.%m.%Y %H:%M")
                        except:
                            pass

                    days_left = "Неизвестно"
                    if isinstance(unban_date, datetime):
                        days_left = (unban_date - datetime.now()).days

                    ban_message = (
                        f"🚫 <b>ВЫ ЗАБАНЕНЫ</b>\n\n"
                        f"🔨 <b>Причина:</b> {reason}\n"
                        f"📅 <b>Дата бана:</b> {banned_at}\n"
                        f"📅 <b>Разбан:</b> {unban_date}\n"
                        f"⏳ <b>Осталось дней:</b> {days_left}\n"
                        f"👮 <b>Администратор:</b> {ban_info.get('admin_id', 'Неизвестно')}\n\n"
                        f"<i>Дождитесь окончания срока бана</i>"
                    )
                else:
                    ban_message = (
                        f"🚫 <b>ВЫ ЗАБАНЕНЫ</b>\n\n"
                        f"🔨 <b>Причина:</b> {reason}\n"
                        f"📅 <b>Дата бана:</b> {banned_at}\n"
                        f"👮 <b>Администратор:</b> {ban_info.get('admin_id', 'Неизвестно')}\n\n"
                        f"<i>Для разблокировки обратитесь к администратору</i>"
                    )

            bot.send_message(message.chat.id, ban_message)
            return

    referral_code = None
    if len(message.text.split()) > 1:
        param = message.text.split()[1]
        if param.startswith('ref'):
            referral_code = param[3:]

    user_referral_code = storage.add_user(
        user_id=user.id,
        username=user.username or "",
        first_name=user.first_name,
        last_name=user.last_name or "",
        referral_code=None,
        referred_by=referral_code
    )

    has_sub, until_date, days_left = storage.check_subscription(user.id)

    welcome_text = (
        f"👋 <b>Привет, {user.first_name}!</b>\n\n"
        "🎮 <b>БУСТ-БОТ STANDOFF 2</b>\n\n"
        "⚡ <b>Мгновенные уведомления о бустах:</b>\n"
        "• ⚠️ Уровень опасности (низкий/средний/высокий)\n"
        "• 🕐 Точное время начала буста\n"
        "• 📊 Рекомендации по безопасности\n\n"
        "<b>Выберите способ оплаты:</b>"
    )

    keyboard = types.InlineKeyboardMarkup(row_width=2)

    if has_sub:
        welcome_text += f"\n✅ <b>Твоя подписка активна до:</b> {until_date}"
        buttons = [
            types.InlineKeyboardButton("💰 КРИПТО ОПЛАТА (USDT)", callback_data="crypto_menu"),
            types.InlineKeyboardButton("💳 ОПЛАТА КАРТОЙ (RUB)", callback_data="card_menu"),
            types.InlineKeyboardButton("📊 МОЯ ПОДПИСКА", callback_data="my_sub"),
            types.InlineKeyboardButton("👥 РЕФЕРАЛЫ", callback_data="referrals"),
            types.InlineKeyboardButton("❓ КАК ЭТО РАБОТАЕТ", callback_data="how_it_works"),
            types.InlineKeyboardButton("📞 ПОДДЕРЖКА", callback_data="support")
        ]
    else:
        welcome_text += "\n❌ <b>У тебя нет активной подписки</b>"
        buttons = [
            types.InlineKeyboardButton("💰 КРИПТО ОПЛАТА (USDT)", callback_data="crypto_menu"),
            types.InlineKeyboardButton("💳 ОПЛАТА КАРТОЙ (RUB)", callback_data="card_menu"),
            types.InlineKeyboardButton("👥 РЕФЕРАЛЫ", callback_data="referrals"),
            types.InlineKeyboardButton("❓ КАК ЭТО РАБОТАЕТ", callback_data="how_it_works"),
            types.InlineKeyboardButton("📞 ПОДДЕРЖКА", callback_data="support")
        ]

    if user.id == ADMIN_USER_ID:
        buttons.append(types.InlineKeyboardButton("👑 АДМИН ПАНЕЛЬ", callback_data="admin_panel"))

    keyboard.add(*buttons)

    bot.send_message(
        message.chat.id,
        welcome_text,
        reply_markup=keyboard
    )


# ========== ОСНОВНЫЕ ОБРАБОТЧИКИ ==========
@bot.callback_query_handler(func=lambda call: call.data == 'crypto_menu')
def crypto_menu_callback(call):
    # Проверяем бан
    if storage.is_user_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
        return

    keyboard = types.InlineKeyboardMarkup(row_width=1)

    for plan_key, plan in SUBSCRIPTION_PLANS.items():
        if plan['type'] == 'crypto':
            keyboard.add(
                types.InlineKeyboardButton(
                    f"{plan['emoji']} {plan['name']} - {plan['price']} {plan['asset']}",
                    callback_data=f"buy_{plan_key}"
                )
            )

    keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

    bot.edit_message_text(
        "<b>💰 ВЫБЕРИТЕ ТАРИФ (КРИПТО ОПЛАТА):</b>\n\n"
        "<b>Крипто (USDT):</b>\n"
        "• 🟢 30 дней - 1.0 USDT\n"
        "• 🟡 6 месяцев - 3.0 USDT\n"
        "• 🔴 1 год - 5.0 USDT\n\n"
        "<b>Оплата через CryptoBot</b>",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=keyboard
    )


@bot.callback_query_handler(func=lambda call: call.data == 'card_menu')
def card_menu_callback(call):
    # Проверяем бан
    if storage.is_user_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
        return

    keyboard = types.InlineKeyboardMarkup(row_width=1)

    for plan_key, plan in SUBSCRIPTION_PLANS.items():
        if plan['type'] == 'card':
            keyboard.add(
                types.InlineKeyboardButton(
                    f"{plan['emoji']} {plan['name']} - {plan['price']} {plan['asset']}",
                    callback_data=f"buy_{plan_key}"
                )
            )

    keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

    bot.edit_message_text(
        "<b>💰 ВЫБЕРИТЕ ТАРИФ (ОПЛАТА КАРТОЙ):</b>\n\n"
        "<b>Карта (RUB):</b>\n"
        "• 🟢 30 дней - 100 RUB\n"
        "• 🟡 6 месяцев - 300 RUB\n"
        "• 🔴 1 год - 500 RUB\n\n"
        "<b>Инструкция по оплате:</b>\n"
        "1. Выберите тариф\n"
        "2. Получите реквизиты и уникальный код\n"
        "3. Оплатите по реквизитам\n"
        "4. Отправьте скриншот/чек с кодом\n"
        "5. Админ проверит и активирует подписку\n\n"
        "<b>✨ При повторной покупке дни прибавляются к текущей подписке!</b>",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=keyboard
    )


@bot.callback_query_handler(func=lambda call: call.data.startswith('buy_'))
def buy_subscription_callback(call):
    user_id = call.from_user.id

    # Проверяем бан
    if storage.is_user_banned(user_id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены и не можете совершать покупки", show_alert=True)
        return

    plan_key = call.data.replace('buy_', '')

    if plan_key not in SUBSCRIPTION_PLANS:
        bot.edit_message_text(
            "❌ <b>Ошибка: тариф не найден</b>",
            call.message.chat.id,
            call.message.message_id
        )
        return

    plan = SUBSCRIPTION_PLANS[plan_key]

    try:
        payment = payment_system.create_payment(user_id=user_id, plan_key=plan_key)

        if not payment.get('success', True):
            bot.edit_message_text(
                "❌ <b>Ошибка при создании платежа</b>\n\n"
                f"Попробуйте другой способ оплаты или напишите в поддержку.\n"
                f"Ошибка: {payment.get('error', 'Неизвестная ошибка')}",
                call.message.chat.id,
                call.message.message_id
            )
            return

        payment_id = payment['payment_id']

        if payment['payment_method'] == 'crypto':
            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(
                types.InlineKeyboardButton(
                    f"💳 ОПЛАТИТЬ {plan['price']} {plan['asset']}",
                    url=payment['pay_url']
                )
            )
            keyboard.add(
                types.InlineKeyboardButton(
                    "🤖 Открыть в CryptoBot",
                    url=payment['bot_invoice_url']
                )
            )
            keyboard.add(
                types.InlineKeyboardButton("🔄 ПРОВЕРИТЬ ОПЛАТУ", callback_data=f"check_{payment_id}"),
                types.InlineKeyboardButton("🔙 НАЗАД", callback_data="crypto_menu")
            )

            bot.edit_message_text(
                f"💎 <b>ОФОРМЛЕНИЕ ПОДПИСКИ (КРИПТО)</b>\n\n"
                f"💰 <b>Тариф:</b> {plan['emoji']} {plan['name']}\n"
                f"💵 <b>Стоимость:</b> {plan['price']} {plan['asset']}\n"
                f"📅 <b>Срок:</b> {plan['days']} дней\n\n"
                f"<b>Оплата через CryptoBot</b>\n\n"
                f"⚠️ <b>После оплаты нажми 'ПРОВЕРИТЬ ОПЛАТУ'</b>\n"
                f"✨ <b>Дни прибавляются к текущей подписке!</b>",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=keyboard
            )

        else:  # card payment
            payment_code = payment['payment_code']

            payment_details = (
                f"💎 <b>ОФОРМЛЕНИЕ ПОДПИСКИ (КАРТА)</b>\n\n"
                f"💰 <b>Тариф:</b> {plan['emoji']} {plan['name']}\n"
                f"💵 <b>Стоимость:</b> {plan['price']} {plan['asset']}\n"
                f"📅 <b>Срок:</b> {plan['days']} дней\n\n"
                f"<b>РЕКВИЗИТЫ ДЛЯ ОПЛАТЫ:</b>\n"
                f"🏦 Банк: {CARD_PAYMENT_DETAILS['bank']}\n"
                f"💳 Номер карты: <code>{CARD_PAYMENT_DETAILS['card_number']}</code>\n"
                f"👤 Получатель: {CARD_PAYMENT_DETAILS['card_holder']}\n\n"
                f"<b>ВАЖНО! При оплате в комментарии укажите:</b>\n"
                f"<code>{payment_code}</code>\n\n"
                f"<b>УНИКАЛЬНЫЙ КОД ДЛЯ ОПЛАТЫ:</b>\n"
                f"<b>{payment_code}</b>\n\n"
                f"<b>ИНСТРУКЦИЯ:</b>\n"
                f"1. Оплатите {plan['price']} {plan['asset']} по реквизитам выше\n"
                f"2. В комментарии к платежу укажите код: <code>{payment_code}</code>\n"
                f"3. Сделайте скриншот чека/подтверждения оплаты\n"
                f"4. Нажмите кнопку '📤 ОТПРАВИТЬ СКРИНШОТ' ниже\n"
                f"5. Отправьте скриншот\n"
                f"6. Админ проверит платеж и активирует подписку\n\n"
                f"✨ <b>Дни прибавляются к текущей подписке!</b>\n"
                f"<b>Код платежа сохраняется 24 часа!</b>"
            )

            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(
                types.InlineKeyboardButton("📤 ОТПРАВИТЬ СКРИНШОТ", callback_data=f"card_screenshot_{payment_id}"),
                types.InlineKeyboardButton("🔄 ПРОВЕРИТЬ СТАТУС", callback_data=f"card_status_{payment_id}")
            )
            keyboard.add(types.InlineKeyboardButton("🔙 НАЗАД", callback_data="card_menu"))

            bot.edit_message_text(
                payment_details,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=keyboard
            )

    except Exception as e:
        logging.error(f"Ошибка создания платежа: {e}")
        bot.edit_message_text(
            "❌ <b>Ошибка при создании платежа</b>\n\n"
            "Попробуй позже или напиши в поддержку.",
            call.message.chat.id,
            call.message.message_id
        )


@bot.callback_query_handler(func=lambda call: call.data.startswith('card_screenshot_'))
def card_screenshot_callback(call):
    # Проверяем бан
    if storage.is_user_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
        return

    payment_id = call.data.replace("card_screenshot_", "")
    payment = storage.get_payment_by_id(payment_id)

    if not payment:
        bot.edit_message_text(
            "❌ <b>Платеж не найден</b>\n\n"
            "Пожалуйста, начните процесс оплаты заново.",
            call.message.chat.id,
            call.message.message_id
        )
        return

    user_id = call.from_user.id
    user_states[user_id] = {
        'state': 'waiting_screenshot',
        'payment_id': payment_id,
        'payment_method': 'card'
    }

    bot.edit_message_text(
        "📤 <b>ОТПРАВЬТЕ СКРИНШОТ ЧЕКА</b>\n\n"
        "Пожалуйста, отправьте скриншот или фото подтверждения оплаты.\n\n"
        "<b>На фото должен быть виден:</b>\n"
        "• Сумма платежа\n"
        "• Дата и время\n"
        "• Комментарий с кодом (если есть)\n\n"
        "Можно отправить как фото или документом.\n\n"
        "⚠️ <b>После отправки скриншота нажмите '🔄 ПРОВЕРИТЬ СТАТУС'</b>",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=types.InlineKeyboardMarkup().add(
            types.InlineKeyboardButton("🔄 ПРОВЕРИТЬ СТАТУС", callback_data=f"card_status_{payment_id}")
        )
    )


@bot.message_handler(content_types=['photo', 'document'])
def receive_screenshot(message):
    user_id = message.from_user.id

    # Проверяем бан
    if storage.is_user_banned(user_id):
        bot.send_message(message.chat.id, "🚫 Вы забанены и не можете отправлять файлы")
        return

    if user_id not in user_states or user_states[user_id].get('state') != 'waiting_screenshot':
        if user_id == ADMIN_USER_ID and user_id in user_states and user_states[user_id].get(
                'state') == 'admin_waiting_text':
            if message.photo:
                photo_id = message.photo[-1].file_id
                text = message.caption if message.caption else ""

                user_states[user_id] = {
                    'state': 'admin_waiting_danger',
                    'text': text,
                    'photo_id': photo_id,
                    'chat_id': message.chat.id
                }

                keyboard = types.InlineKeyboardMarkup()
                for level_key, level_data in DANGER_LEVELS.items():
                    keyboard.add(
                        types.InlineKeyboardButton(
                            f"{level_data['emoji']} {level_data['name']}",
                            callback_data=f"admin_danger_{level_key}"
                        )
                    )
                keyboard.add(types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_cancel"))

                if text:
                    try:
                        bot.send_photo(
                            message.chat.id,
                            photo_id,
                            caption=f"📝 <b>Текст уведомления:</b>\n{text}\n\n"
                                    "⚠️ <b>ВЫБЕРИТЕ УРОВЕНЬ ОПАСНОСТИ:</b>",
                            reply_markup=keyboard
                        )
                    except:
                        bot.send_message(
                            message.chat.id,
                            f"📝 <b>Текст уведомления:</b>\n{text}\n\n"
                            "⚠️ <b>ВЫБЕРИТЕ УРОВЕНЬ ОПАСНОСТИ:</b>",
                            reply_markup=keyboard
                        )
                else:
                    user_states[user_id] = {
                        'state': 'admin_waiting_text_after_photo',
                        'photo_id': photo_id,
                        'chat_id': message.chat.id
                    }

                    bot.send_message(
                        message.chat.id,
                        f"✅ <b>Фото получено!</b>\n\n"
                        f"Теперь отправьте текст для уведомления.\n\n"
                        f"<b>Отправьте текстовое сообщение с описанием буста:</b>",
                        reply_markup=types.InlineKeyboardMarkup().add(
                            types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_cancel")
                        )
                    )
        return

    state = user_states[user_id]
    payment_id = state.get('payment_id')

    if not payment_id:
        bot.send_message(message.chat.id, "❌ Ошибка: платеж не найден")
        if user_id in user_states:
            del user_states[user_id]
        return

    payment = storage.get_payment_by_id(payment_id)
    if not payment:
        bot.send_message(message.chat.id, "❌ Ошибка: платеж не найден")
        if user_id in user_states:
            del user_states[user_id]
        return

    if message.photo:
        file_id = message.photo[-1].file_id
        file_type = 'photo'
    elif message.document:
        file_id = message.document.file_id
        file_type = 'document'
    else:
        bot.send_message(message.chat.id, "❌ Пожалуйста, отправьте фото или документ")
        return

    payment['photo_id'] = file_id
    payment['file_type'] = file_type
    payment['status'] = 'pending_review'
    payment['screenshot_sent'] = True
    payment['screenshot_sent_at'] = datetime.now().isoformat()

    storage.update_payment_status(payment_id, 'pending_review')

    user = storage.get_user(user_id)
    username = user.get('username') if user else user.get('first_name', 'Пользователь')

    plan = SUBSCRIPTION_PLANS.get(payment.get('subscription_type', 'card_30days'), SUBSCRIPTION_PLANS['card_30days'])
    plan_name = plan.get('name', 'Неизвестный тариф')

    try:
        admin_message = (
            f"🔔 <b>НОВЫЙ ПЛАТЕЖ НА ПРОВЕРКУ</b>\n\n"
            f"👤 <b>Пользователь:</b> {username} (ID: {user_id})\n"
            f"💰 <b>Сумма:</b> {payment.get('amount', 0)} {plan.get('asset', 'RUB')}\n"
            f"📅 <b>Тариф:</b> {plan_name}\n"
            f"🔢 <b>Код оплаты:</b> <code>{payment.get('payment_code', 'нет')}</code>\n"
            f"🆔 <b>ID платежа:</b> {payment_id}\n\n"
            f"<b>Действия:</b>"
        )

        admin_keyboard = types.InlineKeyboardMarkup()
        admin_keyboard.add(
            types.InlineKeyboardButton("✅ ПОДТВЕРДИТЬ ОПЛАТУ", callback_data=f"admin_approve_{payment_id}"),
            types.InlineKeyboardButton("❌ ОТКЛОНИТЬ", callback_data=f"admin_reject_{payment_id}")
        )

        if file_type == 'photo':
            bot.send_photo(
                ADMIN_USER_ID,
                file_id,
                caption=admin_message,
                reply_markup=admin_keyboard
            )
        else:
            bot.send_document(
                ADMIN_USER_ID,
                file_id,
                caption=admin_message,
                reply_markup=admin_keyboard
            )

        logging.info(f"✅ Скриншот отправлен админу для платежа {payment_id}")

    except Exception as e:
        logging.error(f"Ошибка отправки админу: {e}")
        bot.send_message(message.chat.id, "❌ Ошибка отправки админу, попробуйте позже")
        return

    bot.send_message(
        message.chat.id,
        "✅ <b>Скриншот получен!</b>\n\n"
        "Администратор проверит ваш платеж в ближайшее время.\n"
        "Вы можете проверить статус по кнопке ниже.",
        reply_markup=types.InlineKeyboardMarkup().add(
            types.InlineKeyboardButton("🔄 ПРОВЕРИТЬ СТАТУС", callback_data=f"card_status_{payment_id}")
        )
    )

    if user_id in user_states:
        del user_states[user_id]


@bot.callback_query_handler(func=lambda call: call.data.startswith('card_status_'))
def check_card_status_callback(call):
    try:
        # Проверяем бан
        if storage.is_user_banned(call.from_user.id):
            bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
            return

        payment_id = call.data.replace("card_status_", "")
        payment = storage.get_payment_by_id(payment_id)

        if not payment:
            bot.answer_callback_query(call.id, "❌ Платеж не найден", show_alert=True)
            return

        status = payment.get('status', 'pending')
        user_id = call.from_user.id

        if status == 'pending':
            message = (
                "⏳ <b>ОЖИДАНИЕ ОПЛАТЫ</b>\n\n"
                "Ожидается оплата и отправка скриншота.\n\n"
                "<b>Что делать:</b>\n"
                "1. Оплатите по реквизитам\n"
                "2. Нажмите '📤 ОТПРАВИТЬ СКРИНШОТ'\n"
                "3. Отправьте скриншот чека"
            )

            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(
                types.InlineKeyboardButton("📤 ОТПРАВИТЬ СКРИНШОТ", callback_data=f"card_screenshot_{payment_id}")
            )
            keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

        elif status == 'pending_review':
            message = (
                "👨‍💼 <b>НА ПРОВЕРКЕ У АДМИНА</b>\n\n"
                "Ваш скриншот получен и отправлен администратору на проверку.\n\n"
                "<b>Ожидайте подтверждения в течение 24 часов.</b>\n"
                "Как только админ проверит платеж, вы получите уведомление."
            )

            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(
                types.InlineKeyboardButton("🔄 ОБНОВИТЬ СТАТУС", callback_data=f"card_status_{payment_id}")
            )
            keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

        elif status == 'completed':
            has_sub, until_date, days_left = storage.check_subscription(user_id)
            if has_sub:
                plan = SUBSCRIPTION_PLANS.get(payment.get('subscription_type', 'card_30days'), {})
                plan_name = plan.get('name', 'Подписка')

                message = (
                    f"✅ <b>ОПЛАТА ПОДТВЕРЖДЕНА!</b>\n\n"
                    f"🎉 <b>Тариф:</b> {plan_name}\n"
                    f"📅 <b>Подписка активна до:</b> <b>{until_date}</b>\n"
                    f"⏳ <b>Осталось дней:</b> <b>{days_left}</b>\n\n"
                    f"✨ <b>Дни успешно прибавлены к вашей подписке!</b>\n\n"
                    f"Спасибо за покупку! 🎮"
                )
            else:
                message = (
                    "✅ <b>ОПЛАТА ПОДТВЕРЖДЕНА!</b>\n\n"
                    "Администратор подтвердил ваш платеж.\n"
                    "Если подписка не активирована, обратитесь в поддержку."
                )

            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(types.InlineKeyboardButton("📊 МОЯ ПОДПИСКА", callback_data="my_sub"))
            keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

        elif status == 'rejected':
            message = (
                "❌ <b>ПЛАТЕЖ ОТКЛОНЕН</b>\n\n"
                "Ваш платеж был отклонен администратором.\n\n"
                "<b>Возможные причины:</b>\n"
                "• Неверная сумма\n"
                "• Неправильный код в комментарии\n"
                "• Нечеткий скриншот\n"
                "• Подозрительная активность\n\n"
                "Если вы уверены, что оплатили правильно,\n"
                "свяжитесь с поддержкой для уточнения."
            )

            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(
                types.InlineKeyboardButton("📞 ПОДДЕРЖКА", callback_data="support")
            )
            keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

        else:
            message = f"❌ <b>Неизвестный статус платежа: {status}</b>"
            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

        try:
            bot.edit_message_text(
                message,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=keyboard
            )
        except Exception as e:
            bot.send_message(call.message.chat.id, message, reply_markup=keyboard)
            bot.answer_callback_query(call.id, "✅ Статус обновлен")

    except Exception as e:
        logging.error(f"Ошибка при проверке статуса платежа: {str(e)}")
        bot.answer_callback_query(call.id, "❌ Ошибка при проверке статуса", show_alert=True)


@bot.callback_query_handler(func=lambda call: call.data.startswith('admin_approve_'))
def admin_approve_payment(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    payment_id = call.data.replace("admin_approve_", "")
    payment = storage.get_payment_by_id(payment_id)

    if not payment:
        bot.answer_callback_query(call.id, "❌ Платеж не найден", show_alert=True)
        return

    if payment.get('status') == 'completed':
        bot.answer_callback_query(call.id, "⚠️ Платеж уже был подтвержден ранее", show_alert=True)
        return

    user_id = payment['user_id']
    plan = SUBSCRIPTION_PLANS.get(payment.get('subscription_type', 'card_30days'), SUBSCRIPTION_PLANS['card_30days'])
    until_date = storage.update_subscription(user_id, plan['days'], payment.get('subscription_type', 'card_30days'))

    payment['status'] = 'completed'
    payment['approved_at'] = datetime.now().isoformat()
    payment['approved_by'] = ADMIN_USER_ID
    storage.update_payment_status(payment_id, 'completed')

    try:
        has_sub, until_str, days_left = storage.check_subscription(user_id)

        bot.send_message(
            user_id,
            f"✅ <b>ОПЛАТА ПОДТВЕРЖДЕНА!</b>\n\n"
            f"🎉 <b>Тариф:</b> {plan['name']}\n"
            f"📅 <b>Добавлено дней:</b> {plan['days']}\n"
            f"💰 <b>Сумма:</b> {payment['amount']} {plan['asset']}\n\n"
            f"✨ <b>Ваша подписка теперь активна до:</b> <b>{until_date.strftime('%d.%m.%Y %H:%M')}</b>\n"
            f"⏳ <b>Осталось дней:</b> {days_left}\n\n"
            f"Спасибо за покупку! 🎮\n"
            f"Теперь вы будете получать все уведомления о бустах."
        )
        logging.info(f"✅ Подписка активирована для пользователя {user_id}")
    except Exception as e:
        logging.error(f"Ошибка отправки пользователю: {e}")

    try:
        bot.edit_message_text(
            f"✅ <b>Платеж подтвержден!</b>\n\n"
            f"👤 Пользователю {user_id} добавлено {plan['days']} дней\n"
            f"📅 Подписка до: {until_date.strftime('%d.%m.%Y %H:%M')}\n"
            f"💰 Тариф: {plan['name']}",
            call.message.chat.id,
            call.message.message_id
        )
    except Exception as e:
        bot.send_message(
            call.message.chat.id,
            f"✅ <b>Платеж подтвержден!</b>\n\n"
            f"👤 Пользователю {user_id} добавлено {plan['days']} дней\n"
            f"📅 Подписка до: {until_date.strftime('%d.%m.%Y %H:%M')}\n"
            f"💰 Тариф: {plan['name']}"
        )

    bot.answer_callback_query(call.id, "✅ Платеж подтвержден")


@bot.callback_query_handler(func=lambda call: call.data.startswith('admin_reject_'))
def admin_reject_payment(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    payment_id = call.data.replace("admin_reject_", "")
    payment = storage.get_payment_by_id(payment_id)

    if not payment:
        bot.answer_callback_query(call.id, "❌ Платеж не найден", show_alert=True)
        return

    if payment.get('status') == 'rejected':
        bot.answer_callback_query(call.id, "⚠️ Платеж уже был отклонен ранее", show_alert=True)
        return

    payment['status'] = 'rejected'
    payment['rejected_at'] = datetime.now().isoformat()
    payment['rejected_by'] = ADMIN_USER_ID
    storage.update_payment_status(payment_id, 'rejected')

    try:
        bot.send_message(
            payment['user_id'],
            "❌ <b>ПЛАТЕЖ ОТКЛОНЕН</b>\n\n"
            "Ваш платеж был отклонен администратором.\n\n"
            "<b>Возможные причины:</b>\n"
            "• Неверная сумма\n"
            "• Неправильный код в комментарии\n"
            "• Нечеткий скриншот\n\n"
            "Если вы уверены, что оплатили правильно,\n"
            "свяжитесь с поддержкой для уточнения."
        )
    except Exception as e:
        logging.error(f"Ошибка отправки пользователю: {e}")

    try:
        bot.edit_message_text(
            "❌ <b>Платеж отклонен</b>\n\n"
            "Пользователь уведомлен об отказе.",
            call.message.chat.id,
            call.message.message_id
        )
    except Exception as e:
        bot.send_message(
            call.message.chat.id,
            "❌ <b>Платеж отклонен</b>\n\n"
            "Пользователь уведомлен об отказе."
        )

    bot.answer_callback_query(call.id, "❌ Платеж отклонен")


# ========== ОСТАЛЬНЫЕ ОБРАБОТЧИКИ ==========
@bot.callback_query_handler(func=lambda call: call.data.startswith('check_'))
def check_payment_callback(call):
    # Проверяем бан
    if storage.is_user_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
        return

    payment_id = call.data.replace("check_", "")
    payment = storage.get_payment_by_id(payment_id)

    if not payment:
        bot.edit_message_text(
            "❌ <b>Платеж не найден</b>",
            call.message.chat.id,
            call.message.message_id
        )
        return

    if payment.get('status') == 'completed':
        has_sub, until_date, days_left = storage.check_subscription(call.from_user.id)
        if has_sub:
            keyboard = types.InlineKeyboardMarkup()
            keyboard.add(types.InlineKeyboardButton("📊 МОЯ ПОДПИСКА", callback_data="my_sub"))
            bot.edit_message_text(
                f"✅ <b>Платеж подтвержден!</b>\n\n"
                f"✨ <b>Дни прибавлены к подписке!</b>\n"
                f"📅 Подписка активна до: <b>{until_date}</b>\n"
                f"⏳ Осталось дней: <b>{days_left}</b>",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=keyboard
            )
        else:
            bot.edit_message_text(
                "⚠️ <b>Платеж подтвержден, но подписка не активирована</b>\n\n"
                "Напиши в поддержку для решения проблемы.",
                call.message.chat.id,
                call.message.message_id
            )
    else:
        if payment.get('payment_method') == 'crypto' and payment.get('invoice_id'):
            invoice_result = cryptobot.check_invoice(payment['invoice_id'])
            if invoice_result['success'] and invoice_result['status'] == 'paid':
                payment['status'] = 'completed'
                storage.update_payment_status(payment_id, 'completed')

                plan = SUBSCRIPTION_PLANS.get(payment['subscription_type'], SUBSCRIPTION_PLANS['crypto_30days'])
                user_id = payment['user_id']
                until_date = storage.update_subscription(user_id, plan['days'], payment['subscription_type'])

                has_sub, until_date, days_left = storage.check_subscription(call.from_user.id)
                if has_sub:
                    keyboard = types.InlineKeyboardMarkup()
                    keyboard.add(types.InlineKeyboardButton("📊 МОЯ ПОДПИСКА", callback_data="my_sub"))
                    bot.edit_message_text(
                        f"✅ <b>Платеж подтвержден!</b>\n\n"
                        f"✨ <b>Дни прибавлены к подписке!</b>\n"
                        f"📅 Подписка активна до: <b>{until_date}</b>\n"
                        f"⏳ Осталось дней: <b>{days_left}</b>",
                        call.message.chat.id,
                        call.message.message_id,
                        reply_markup=keyboard
                    )
                    return

        bot.edit_message_text(
            "⏳ <b>Платеж еще не обработан</b>\n\n"
            "Статус: Ожидание\n"
            "Подожди немного и проверь снова.",
            call.message.chat.id,
            call.message.message_id
        )


@bot.callback_query_handler(func=lambda call: call.data == 'my_sub')
def my_subscription_callback(call):
    # Проверяем бан
    if storage.is_user_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
        return

    user_id = call.from_user.id
    has_sub, until_date, days_left = storage.check_subscription(user_id)

    if has_sub:
        user_data = storage.get_user(user_id)
        subscription_type = user_data.get('subscription', {}).get('type', 'card_30days') if user_data and user_data.get(
            'subscription') else 'card_30days'
        message = format_subscription_message(int(days_left), until_date, subscription_type)
        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))
    else:
        message = (
            "❌ <b>У ТЕБЯ НЕТ АКТИВНОЙ ПОДПИСКИ</b>\n\n"
            "<b>Выберите способ оплаты:</b>\n"
            "💰 <b>Крипто (USDT):</b>\n"
            "• 🟢 30 дней - 1.0 USDT\n"
            "• 🟡 6 месяцев - 3.0 USDT\n"
            "• 🔴 1 год - 5.0 USDT\n\n"
            "💳 <b>Карта (RUB):</b>\n"
            "• 🟢 30 дней - 100 RUB\n"
            "• 🟡 6 месяцев - 300 RUB\n"
            "• 🔴 1 год - 500 RUB\n\n"
            "<b>Без подписки ты можешь пропустить важные бусты!</b>\n"
            "✨ <b>При повторной покупке дни прибавляются к текущей подписке!</b>"
        )
        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(
            types.InlineKeyboardButton("💰 КРИПТО ОПЛАТА", callback_data="crypto_menu"),
            types.InlineKeyboardButton("💳 ОПЛАТА КАРТОЙ", callback_data="card_menu"),
            types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start")
        )

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except Exception as e:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'referrals')
def referrals_callback(call):
    # Проверяем бан
    if storage.is_user_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
        return

    user_id = call.from_user.id
    user_data = storage.get_user(user_id)

    if not user_data:
        bot.edit_message_text(
            "❌ Пользователь не найден",
            call.message.chat.id,
            call.message.message_id
        )
        return

    message = format_referral_info(user_data)

    referrals_list = storage.get_user_referrals(user_id)
    if referrals_list:
        message += "\n\n📋 <b>Твои рефералы:</b>\n"
        for i, ref in enumerate(referrals_list[:10], 1):
            referred_user = storage.get_user(ref['referred_id'])
            username = referred_user.get('username') if referred_user else f"id{ref['referred_id']}"
            reward = ref.get('reward_days', 0)
            message += f"{i}. @{username} (+{reward} дней)\n"

        if len(referrals_list) > 10:
            message += f"\n... и еще {len(referrals_list) - 10} рефералов"

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'how_it_works')
def how_it_works_callback(call):
    # Проверяем бан
    if storage.is_user_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
        return

    message = (
        "🤖 <b>КАК РАБОТАЕТ БОТ?</b>\n\n"
        "1. <b>ВЫБОР ТАРИФА</b> - выбираешь подписку\n"
        "2. <b>ОПЛАТА</b> - оплачиваешь крипто или картой\n"
        "3. <b>ПОДПИСКА</b> - получаешь доступ на срок\n"
        "4. <b>УВЕДОМЛЕНИЯ</b> - приходят уведомления о бустах\n"
        "5. <b>ИНФОРМАЦИЯ</b> - уровень опасности и рекомендации\n\n"
        "<b>РЕФЕРАЛЫ</b> - приглашай друзей и получай бонусы!\n\n"
        "✨ <b>ПОВТОРНАЯ ПОКУПКА:</b> Дни прибавляются к текущей подписке!\n\n"
        "💡 <b>СОВЕТ:</b> Лучше не покупать скин, если высокий уровень опасности!"
    )

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(
        types.InlineKeyboardButton("💰 КУПИТЬ ПОДПИСКУ", callback_data="back_to_start"),
        types.InlineKeyboardButton("👥 РЕФЕРАЛЫ", callback_data="referrals"),
        types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start")
    )

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'support')
def support_callback(call):
    # Проверяем бан
    if storage.is_user_banned(call.from_user.id):
        bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
        return

    message = (
        "📞 <b>ПОДДЕРЖКА</b>\n\n"
        "<b>По всем вопросам:</b>\n"
        "• Оплата и подписка\n"
        "• Технические проблемы\n"
        "• Проверка платежей\n"
        "• Предложения по улучшению\n\n"
        "<b>Связь:</b>\n"
        "👤 Напишите в Telegram: @i_cops_i\n\n"
        "⏰ <b>Время ответа:</b> 1-24 часа\n"
        "🔄 <b>Работаем:</b> Круглосуточно"
    )

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'back_to_start')
def back_to_start_callback(call):
    try:
        user_id = call.from_user.id

        # Проверяем бан
        if storage.is_user_banned(user_id):
            bot.answer_callback_query(call.id, "🚫 Вы забанены", show_alert=True)
            return

        user_data = storage.get_user(user_id)
        if not user_data:
            bot.send_message(call.message.chat.id, "❌ Ошибка: пользователь не найден")
            return

        has_sub, until_date, days_left = storage.check_subscription(user_id)

        welcome_text = (
            f"👋 <b>Привет, {user_data['first_name']}!</b>\n\n"
            "🎮 <b>БУСТ-БОТ STANDOFF 2</b>\n\n"
            "⚡ <b>Мгновенные уведомления о бустах:</b>\n"
            "• ⚠️ Уровень опасности (низкий/средний/высокий)\n"
            "• 🕐 Точное время начала буста\n"
            "• 📊 Рекомендации по безопасности\n\n"
            "<b>Выберите способ оплаты:</b>"
        )

        keyboard = types.InlineKeyboardMarkup(row_width=2)

        if has_sub:
            welcome_text += f"\n✅ <b>Твоя подписка активна до:</b> {until_date}"
            buttons = [
                types.InlineKeyboardButton("💰 КРИПТО ОПЛАТА (USDT)", callback_data="crypto_menu"),
                types.InlineKeyboardButton("💳 ОПЛАТА КАРТОЙ (RUB)", callback_data="card_menu"),
                types.InlineKeyboardButton("📊 МОЯ ПОДПИСКА", callback_data="my_sub"),
                types.InlineKeyboardButton("👥 РЕФЕРАЛЫ", callback_data="referrals"),
                types.InlineKeyboardButton("❓ КАК ЭТО РАБОТАЕТ", callback_data="how_it_works"),
                types.InlineKeyboardButton("📞 ПОДДЕРЖКА", callback_data="support")
            ]
        else:
            welcome_text += "\n❌ <b>У тебя нет активной подписки</b>"
            buttons = [
                types.InlineKeyboardButton("💰 КРИПТО ОПЛАТА (USDT)", callback_data="crypto_menu"),
                types.InlineKeyboardButton("💳 ОПЛАТА КАРТОЙ (RUB)", callback_data="card_menu"),
                types.InlineKeyboardButton("👥 РЕФЕРАЛЫ", callback_data="referrals"),
                types.InlineKeyboardButton("❓ КАК ЭТО РАБОТАЕТ", callback_data="how_it_works"),
                types.InlineKeyboardButton("📞 ПОДДЕРЖКА", callback_data="support")
            ]

        if user_id == ADMIN_USER_ID:
            buttons.append(types.InlineKeyboardButton("👑 АДМИН ПАНЕЛЬ", callback_data="admin_panel"))

        keyboard.add(*buttons)

        try:
            bot.edit_message_text(
                welcome_text,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=keyboard
            )
        except:
            bot.send_message(
                call.message.chat.id,
                welcome_text,
                reply_markup=keyboard
            )

    except Exception as e:
        logging.error(f"Ошибка в back_to_start: {e}")
        try:
            bot.delete_message(call.message.chat.id, call.message.message_id)
        except:
            pass
        bot.send_message(
            call.message.chat.id,
            "⚠️ Произошла ошибка. Используйте команду /start"
        )


# ========== АДМИНСКИЕ ФУНКЦИИ С СИСТЕМОЙ БАНОВ ==========
@bot.message_handler(commands=['admin'])
def admin_command(message):
    if message.from_user.id != ADMIN_USER_ID:
        bot.send_message(message.chat.id, "❌ Доступ запрещен!")
        return

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("📢 ОТПРАВИТЬ УВЕДОМЛЕНИЕ", callback_data="admin_send"))
    keyboard.add(types.InlineKeyboardButton("📊 СТАТИСТИКА", callback_data="admin_stats"))
    keyboard.add(types.InlineKeyboardButton("👥 ПОДПИСЧИКИ", callback_data="admin_subs"))
    keyboard.add(types.InlineKeyboardButton("💳 ПРОВЕРИТЬ ПЛАТЕЖИ", callback_data="admin_check_payments"))
    keyboard.add(types.InlineKeyboardButton("🔨 УПРАВЛЕНИЕ БАНАМИ", callback_data="admin_ban_menu"))
    keyboard.add(types.InlineKeyboardButton("📋 ЛОГИ ДЕЙСТВИЙ", callback_data="admin_logs"))
    keyboard.add(types.InlineKeyboardButton("💾 СОХРАНИТЬ ДАННЫЕ", callback_data="admin_save"))
    keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

    bot.send_message(
        message.chat.id,
        "👑 <b>ПАНЕЛЬ АДМИНИСТРАТОРА</b>\n\n"
        "<b>Доступные действия:</b>\n"
        "• Отправка уведомлений о бустах\n"
        "• Просмотр статистики\n"
        "• Управление подписчиками\n"
        "• Проверка платежей картой\n"
        "• <b>Управление банами</b> - ЗАБЛОКИРОВАТЬ пользователей\n"
        "• Просмотр логов действий\n"
        "• Сохранение данных\n\n"
        "Выберите действие:",
        reply_markup=keyboard
    )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_ban_menu')
def admin_ban_menu_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    banned_users = storage.get_banned_users()
    banned_count = len(banned_users)

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("🔨 ЗАБАНИТЬ ПОЛЬЗОВАТЕЛЯ", callback_data="admin_ban_user"))
    keyboard.add(types.InlineKeyboardButton("✅ РАЗБАНИТЬ ПОЛЬЗОВАТЕЛЯ", callback_data="admin_unban_user"))
    keyboard.add(types.InlineKeyboardButton("📋 СПИСОК ЗАБАНЕННЫХ", callback_data="admin_banned_list"))
    keyboard.add(types.InlineKeyboardButton("⚠️ ВЫДАТЬ ПРЕДУПРЕЖДЕНИЕ", callback_data="admin_warn_user"))
    keyboard.add(types.InlineKeyboardButton("📊 СТАТИСТИКА БАНОВ", callback_data="admin_ban_stats"))
    keyboard.add(types.InlineKeyboardButton("🔙 В АДМИНКУ", callback_data="admin_panel"))

    message = (
        f"🔨 <b>УПРАВЛЕНИЕ БАНАМИ</b>\n\n"
        f"📊 <b>Статистика:</b>\n"
        f"• Забанено пользователей: {banned_count}\n"
        f"• Предупреждений выдано: {sum(1 for u in storage.users.values() if u.get('warnings', 0) > 0)}\n\n"
        f"<b>Доступные действия:</b>\n"
        f"• Забанить пользователя по ID\n"
        f"• Разбанить пользователя\n"
        f"• Посмотреть список забаненных\n"
        f"• Выдать предупреждение\n"
        f"• Статистика банов\n\n"
        f"<b>Система предупреждений:</b>\n"
        f"• 1-2 предупреждения - предупреждение\n"
        f"• 3 предупреждения - бан на 7 дней\n"
        f"• Постоянный бан - нарушение серьезных правил"
    )

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_ban_user')
def admin_ban_user_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    user_states[call.from_user.id] = {
        'state': 'admin_waiting_ban_user',
        'chat_id': call.message.chat.id
    }

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_ban_menu"))

    try:
        bot.edit_message_text(
            "🔨 <b>ЗАБАНИТЬ ПОЛЬЗОВАТЕЛЯ</b>\n\n"
            "<b>Отправьте ID пользователя для бана:</b>\n\n"
            "<b>Формат:</b>\n"
            "<code>ID_пользователя причина_бана</code>\n\n"
            "<b>Примеры:</b>\n"
            "<code>123456789 Нарушение правил чата</code>\n"
            "<code>987654321 Мошенничество</code>\n"
            "<code>555555555 Спам постоянный</code>\n\n"
            "<b>Для постоянного бана добавьте 'permanent':</b>\n"
            "<code>123456789 Мошенничество permanent</code>\n\n"
            "<b>Для бана на N дней:</b>\n"
            "<code>123456789 Нарушение 7</code> (бан на 7 дней)\n\n"
            "<i>Примечание: ID можно получить из статистики или при проверке платежей</i>",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            "🔨 <b>ЗАБАНИТЬ ПОЛЬЗОВАТЕЛЯ</b>\n\n"
            "<b>Отправьте ID пользователя для бана:</b>\n\n"
            "<b>Формат:</b>\n"
            "<code>ID_пользователя причина_бана</code>\n\n"
            "<b>Примеры:</b>\n"
            "<code>123456789 Нарушение правил чата</code>\n"
            "<code>987654321 Мошенничество</code>\n"
            "<code>555555555 Спам постоянный</code>\n\n"
            "<b>Для постоянного бана добавьте 'permanent':</b>\n"
            "<code>123456789 Мошенничество permanent</code>\n\n"
            "<b>Для бана на N дней:</b>\n"
            "<code>123456789 Нарушение 7</code> (бан на 7 дней)\n\n"
            "<i>Примечание: ID можно получить из статистики или при проверке платежей</i>",
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_unban_user')
def admin_unban_user_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    user_states[call.from_user.id] = {
        'state': 'admin_waiting_unban_user',
        'chat_id': call.message.chat.id
    }

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_ban_menu"))

    try:
        bot.edit_message_text(
            "✅ <b>РАЗБАНИТЬ ПОЛЬЗОВАТЕЛЯ</b>\n\n"
            "<b>Отправьте ID пользователя для разбана:</b>\n\n"
            "<b>Формат:</b>\n"
            "<code>ID_пользователя</code>\n\n"
            "<b>Пример:</b>\n"
            "<code>123456789</code>\n\n"
            "<i>Примечание: можно разбанить только забаненных пользователей</i>",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            "✅ <b>РАЗБАНИТЬ ПОЛЬЗОВАТЕЛЯ</b>\n\n"
            "<b>Отправьте ID пользователя для разбана:</b>\n\n"
            "<b>Формат:</b>\n"
            "<code>ID_пользователя</code>\n\n"
            "<b>Пример:</b>\n"
            "<code>123456789</code>\n\n"
            "<i>Примечание: можно разбанить только забаненных пользователей</i>",
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_warn_user')
def admin_warn_user_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    user_states[call.from_user.id] = {
        'state': 'admin_waiting_warn_user',
        'chat_id': call.message.chat.id
    }

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_ban_menu"))

    try:
        bot.edit_message_text(
            "⚠️ <b>ВЫДАТЬ ПРЕДУПРЕЖДЕНИЕ</b>\n\n"
            "<b>Отправьте ID пользователя и причину:</b>\n\n"
            "<b>Формат:</b>\n"
            "<code>ID_пользователя причина</code>\n\n"
            "<b>Пример:</b>\n"
            "<code>123456789 Спам в чате</code>\n"
            "<code>987654321 Грубое поведение</code>\n\n"
            "<b>Система предупреждений:</b>\n"
            "• 1-2 предупреждения - предупреждение\n"
            "• 3 предупреждения - бан на 7 дней\n\n"
            "<i>Примечание: чтобы снять предупреждения, используйте команду /clear_warnings ID</i>",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            "⚠️ <b>ВЫДАТЬ ПРЕДУПРЕЖДЕНИЕ</b>\n\n"
            "<b>Отправьте ID пользователя и причину:</b>\n\n"
            "<b>Формат:</b>\n"
            "<code>ID_пользователя причина</code>\n\n"
            "<b>Пример:</b>\n"
            "<code>123456789 Спам в чате</code>\n"
            "<code>987654321 Грубое поведение</code>\n\n"
            "<b>Система предупреждений:</b>\n"
            "• 1-2 предупреждения - предупреждение\n"
            "• 3 предупреждения - бан на 7 дней\n\n"
            "<i>Примечание: чтобы снять предупреждения, используйте команду /clear_warnings ID</i>",
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_banned_list')
def admin_banned_list_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    banned_users = storage.get_banned_users()

    if not banned_users:
        message = "📭 <b>Нет забаненных пользователей</b>"
        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(types.InlineKeyboardButton("🔙 В УПРАВЛЕНИЕ БАНАМИ", callback_data="admin_ban_menu"))
    else:
        message = f"🔨 <b>ЗАБАНЕННЫЕ ПОЛЬЗОВАТЕЛИ: {len(banned_users)}</b>\n\n"

        for i, user in enumerate(banned_users[:15], 1):
            username = f"@{user['username']}" if user['username'] else f"id{user['user_id']}"
            name = user['first_name']

            if user.get('permanent', False):
                duration = "НАВСЕГДА"
            elif 'days_left' in user:
                duration = f"{user['days_left']} дней"
            else:
                duration = "Неизвестно"

            message += (
                f"{i}. {username} ({name})\n"
                f"   🆔 ID: {user['user_id']}\n"
                f"   📅 Срок: {duration}\n"
                f"   📝 Причина: {user['reason'][:50]}...\n\n"
            )

        if len(banned_users) > 15:
            message += f"... и еще {len(banned_users) - 15} пользователей\n"

        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(types.InlineKeyboardButton("🔙 В УПРАВЛЕНИЕ БАНАМИ", callback_data="admin_ban_menu"))

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_ban_stats')
def admin_ban_stats_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    stats = storage.get_stats()
    banned_users = storage.get_banned_users()

    permanent_bans = sum(1 for u in banned_users if u.get('permanent', False))
    temp_bans = len(banned_users) - permanent_bans

    users_with_warnings = []
    for user_id, user in storage.users.items():
        warnings = user.get('warnings', 0)
        if warnings > 0:
            users_with_warnings.append({
                'user_id': user_id,
                'username': user.get('username', ''),
                'first_name': user.get('first_name', ''),
                'warnings': warnings
            })

    message = (
        f"📊 <b>СТАТИСТИКА БАНОВ И ПРЕДУПРЕЖДЕНИЙ</b>\n\n"
        f"🔨 <b>Баны:</b>\n"
        f"• Всего забанено: {stats['banned_users']}\n"
        f"• Постоянные баны: {permanent_bans}\n"
        f"• Временные баны: {temp_bans}\n\n"
        f"⚠️ <b>Предупреждения:</b>\n"
        f"• Пользователей с предупреждениями: {stats['users_with_warnings']}\n\n"
    )

    if users_with_warnings:
        message += f"<b>Пользователи с предупреждениями:</b>\n"
        for i, user in enumerate(users_with_warnings[:10], 1):
            username = f"@{user['username']}" if user['username'] else f"id{user['user_id']}"
            message += f"{i}. {username} - {user['warnings']}/3 предупреждений\n"

        if len(users_with_warnings) > 10:
            message += f"... и еще {len(users_with_warnings) - 10} пользователей\n"

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("🔙 В УПРАВЛЕНИЕ БАНАМИ", callback_data="admin_ban_menu"))

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_logs')
def admin_logs_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    logs = storage.get_admin_logs(50)

    if not logs:
        message = "📭 <b>Логи действий пусты</b>"
    else:
        message = f"📋 <b>ПОСЛЕДНИЕ ДЕЙСТВИЯ АДМИНА ({len(logs)})</b>\n\n"

        for i, log in enumerate(reversed(logs[-20:]), 1):
            try:
                timestamp = datetime.fromisoformat(log['timestamp']).strftime("%d.%m.%Y %H:%M")
            except:
                timestamp = log['timestamp']

            details = log['details'][:100] + "..." if len(log['details']) > 100 else log['details']
            message += f"{i}. <b>{timestamp}</b>\n{details}\n\n"

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("🔙 В АДМИНКУ", callback_data="admin_panel"))

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


# Обработчик текстовых сообщений для админа (баны)
@bot.message_handler(func=lambda message: message.from_user.id == ADMIN_USER_ID and
                                          message.from_user.id in user_states and
                                          user_states[message.from_user.id].get('state') in [
                                              'admin_waiting_ban_user',
                                              'admin_waiting_unban_user',
                                              'admin_waiting_warn_user'
                                          ])
def admin_handle_ban_actions(message):
    user_id = message.from_user.id
    state = user_states[user_id]['state']

    if state == 'admin_waiting_ban_user':
        # Обработка бана пользователя
        parts = message.text.strip().split(' ', 2)

        if len(parts) < 2:
            bot.send_message(message.chat.id, "❌ <b>Неверный формат!</b>\n\n"
                                              "Используйте: <code>ID причина</code>\n"
                                              "Пример: <code>123456789 Нарушение правил</code>")
            return

        try:
            target_user_id = int(parts[0])
        except ValueError:
            bot.send_message(message.chat.id, "❌ <b>Неверный ID пользователя!</b>\n"
                                              "ID должен быть числом.")
            return

        reason = parts[1] if len(parts) > 1 else "Нарушение правил"
        permanent = False
        ban_duration = None

        # Проверяем дополнительные параметры
        if len(parts) > 2:
            third_param = parts[2].lower()
            if third_param == 'permanent':
                permanent = True
            else:
                try:
                    ban_duration = int(third_param)
                except:
                    reason = ' '.join(parts[1:])

        # Забаниваем пользователя
        success, result_message = storage.ban_user(
            user_id=target_user_id,
            admin_id=user_id,
            reason=reason,
            ban_duration=ban_duration,
            permanent=permanent
        )

        if success:
            # Отправляем сообщение забаненному пользователю
            try:
                ban_info = storage.get_ban_info(target_user_id)
                if ban_info.get('permanent', False):
                    ban_msg = (
                        f"🚫 <b>ВЫ ЗАБАНЕНЫ НАВСЕГДА</b>\n\n"
                        f"🔨 <b>Причина:</b> {reason}\n"
                        f"📅 <b>Дата бана:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
                        f"<i>Для разблокировки обратитесь к администратору</i>"
                    )
                else:
                    if 'unban_date' in ban_info:
                        try:
                            unban_date = datetime.fromisoformat(ban_info['unban_date'])
                            unban_date_str = unban_date.strftime("%d.%m.%Y %H:%M")
                            days_left = (unban_date - datetime.now()).days
                            ban_msg = (
                                f"🚫 <b>ВЫ ЗАБАНЕНЫ</b>\n\n"
                                f"🔨 <b>Причина:</b> {reason}\n"
                                f"📅 <b>Дата бана:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}\n"
                                f"📅 <b>Разбан:</b> {unban_date_str}\n"
                                f"⏳ <b>Осталось дней:</b> {days_left}\n\n"
                                f"<i>Дождитесь окончания срока бана</i>"
                            )
                        except:
                            ban_msg = (
                                f"🚫 <b>ВЫ ЗАБАНЕНЫ</b>\n\n"
                                f"🔨 <b>Причина:</b> {reason}\n"
                                f"📅 <b>Дата бана:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
                                f"<i>Для разблокировки обратитесь к администратору</i>"
                            )
                    else:
                        ban_msg = (
                            f"🚫 <b>ВЫ ЗАБАНЕНЫ</b>\n\n"
                            f"🔨 <b>Причина:</b> {reason}\n"
                            f"📅 <b>Дата бана:</b> {datetime.now().strftime('%d.%m.%Y %H:%M')}\n\n"
                            f"<i>Для разблокировки обратитесь к администратору</i>"
                        )

                bot.send_message(target_user_id, ban_msg)
            except Exception as e:
                logging.error(f"Не удалось отправить сообщение забаненному пользователю: {e}")

            bot.send_message(message.chat.id, f"✅ <b>Пользователь {target_user_id} забанен!</b>\n\n"
                                              f"Причина: {reason}\n"
                                              f"Тип бана: {'Постоянный' if permanent else f'На {ban_duration} дней' if ban_duration else 'По умолчанию'}")
        else:
            bot.send_message(message.chat.id, f"❌ <b>Ошибка:</b> {result_message}")

        # Очищаем состояние
        del user_states[user_id]

        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(types.InlineKeyboardButton("🔙 В УПРАВЛЕНИЕ БАНАМИ", callback_data="admin_ban_menu"))
        bot.send_message(message.chat.id, "Выберите действие:", reply_markup=keyboard)

    elif state == 'admin_waiting_unban_user':
        # Обработка разбана пользователя
        try:
            target_user_id = int(message.text.strip())
        except ValueError:
            bot.send_message(message.chat.id, "❌ <b>Неверный ID пользователя!</b>\n"
                                              "ID должен быть числом.")
            return

        # Разбаниваем пользователя
        success, result_message = storage.unban_user(target_user_id, user_id)

        if success:
            # Отправляем сообщение разбаненному пользователю
            try:
                bot.send_message(target_user_id,
                                 "✅ <b>ВЫ РАЗБАНЕНЫ</b>\n\n"
                                 "Ваш бан был снят администратором.\n"
                                 "Теперь вы можете снова пользоваться ботом.")
            except Exception as e:
                logging.error(f"Не удалось отправить сообщение разбаненному пользователю: {e}")

            bot.send_message(message.chat.id, f"✅ <b>Пользователь {target_user_id} разбанен!</b>")
        else:
            bot.send_message(message.chat.id, f"❌ <b>Ошибка:</b> {result_message}")

        # Очищаем состояние
        del user_states[user_id]

        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(types.InlineKeyboardButton("🔙 В УПРАВЛЕНИЕ БАНАМИ", callback_data="admin_ban_menu"))
        bot.send_message(message.chat.id, "Выберите действие:", reply_markup=keyboard)

    elif state == 'admin_waiting_warn_user':
        # Обработка выдачи предупреждения
        parts = message.text.strip().split(' ', 1)

        if len(parts) < 2:
            bot.send_message(message.chat.id, "❌ <b>Неверный формат!</b>\n\n"
                                              "Используйте: <code>ID причина</code>\n"
                                              "Пример: <code>123456789 Спам в чате</code>")
            return

        try:
            target_user_id = int(parts[0])
        except ValueError:
            bot.send_message(message.chat.id, "❌ <b>Неверный ID пользователя!</b>\n"
                                              "ID должен быть числом.")
            return

        reason = parts[1]

        # Выдаем предупреждение
        success, result_message = storage.add_warning(target_user_id, user_id, reason)

        if success:
            # Отправляем сообщение пользователю
            try:
                user = storage.get_user(target_user_id)
                warnings = user.get('warnings', 0) if user else 0

                warn_msg = (
                    f"⚠️ <b>ВЫ ПОЛУЧИЛИ ПРЕДУПРЕЖДЕНИЕ</b>\n\n"
                    f"📝 <b>Причина:</b> {reason}\n"
                    f"📊 <b>Всего предупреждений:</b> {warnings}/3\n\n"
                )

                if warnings == 3:
                    warn_msg += "🚫 <b>Вы получили 3 предупреждения и были забанены на 7 дней!</b>\n"
                else:
                    warn_msg += f"<i>При получении 3 предупреждений вы будете забанены на 7 дней</i>"

                bot.send_message(target_user_id, warn_msg)
            except Exception as e:
                logging.error(f"Не удалось отправить сообщение пользователю: {e}")

            bot.send_message(message.chat.id, f"✅ <b>Пользователю {target_user_id} выдано предупреждение!</b>\n\n"
                                              f"Причина: {reason}\n"
                                              f"{result_message}")
        else:
            bot.send_message(message.chat.id, f"❌ <b>Ошибка:</b> {result_message}")

        # Очищаем состояние
        del user_states[user_id]

        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(types.InlineKeyboardButton("🔙 В УПРАВЛЕНИЕ БАНАМИ", callback_data="admin_ban_menu"))
        bot.send_message(message.chat.id, "Выберите действие:", reply_markup=keyboard)


# Команда для снятия предупреждений
@bot.message_handler(commands=['clear_warnings'])
def clear_warnings_command(message):
    if message.from_user.id != ADMIN_USER_ID:
        bot.send_message(message.chat.id, "❌ Доступ запрещен!")
        return

    parts = message.text.strip().split(' ')
    if len(parts) < 2:
        bot.send_message(message.chat.id, "❌ <b>Неверный формат!</b>\n\n"
                                          "Используйте: <code>/clear_warnings ID_пользователя</code>\n"
                                          "Пример: <code>/clear_warnings 123456789</code>")
        return

    try:
        target_user_id = int(parts[1])
    except ValueError:
        bot.send_message(message.chat.id, "❌ <b>Неверный ID пользователя!</b>\n"
                                          "ID должен быть числом.")
        return

    # Снимаем предупреждения
    success, result_message = storage.clear_warnings(target_user_id, message.from_user.id)

    if success:
        # Отправляем сообщение пользователю
        try:
            bot.send_message(target_user_id,
                             "✅ <b>ВАШИ ПРЕДУПРЕЖДЕНИЯ СНЯТЫ</b>\n\n"
                             "Администратор снял все ваши предупреждения.\n"
                             "Теперь у вас 0/3 предупреждений.")
        except Exception as e:
            logging.error(f"Не удалось отправить сообщение пользователю: {e}")

        bot.send_message(message.chat.id, f"✅ <b>Предупреждения пользователя {target_user_id} сняты!</b>")
    else:
        bot.send_message(message.chat.id, f"❌ <b>Ошибка:</b> {result_message}")


# ========== ОСТАЛЬНЫЕ АДМИНСКИЕ ФУНКЦИИ ==========
@bot.callback_query_handler(func=lambda call: call.data == 'admin_check_payments')
def admin_check_payments_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    pending_payments = []
    for payment_id, payment in storage.card_payments.items():
        if payment.get('status') == 'pending_review':
            pending_payments.append((payment_id, payment))

    if not pending_payments:
        message = "📭 <b>Нет платежей на проверку</b>"
        keyboard = types.InlineKeyboardMarkup()
        keyboard.add(types.InlineKeyboardButton("🔙 В АДМИНКУ", callback_data="admin_panel"))
    else:
        message = f"🔔 <b>ПЛАТЕЖИ НА ПРОВЕРКУ: {len(pending_payments)}</b>\n\n"

        keyboard = types.InlineKeyboardMarkup(row_width=1)
        for payment_id, payment in pending_payments[:10]:
            user = storage.get_user(payment['user_id'])
            username = user.get('username') if user else f"ID: {payment['user_id']}"
            plan = SUBSCRIPTION_PLANS.get(payment.get('subscription_type', 'card_30days'), {})
            plan_name = plan.get('name', 'Неизвестно')
            amount = payment.get('amount', 0)
            asset = plan.get('asset', 'RUB')
            code = payment.get('payment_code', 'нет')

            message += f"👤 {username}\n💰 {amount} {asset} ({plan_name})\n🔢 Код: {code}\n\n"

            keyboard.add(
                types.InlineKeyboardButton(
                    f"👤 {username[:15]}... - {amount} {asset}",
                    callback_data=f"admin_view_payment_{payment_id}"
                )
            )

        if len(pending_payments) > 10:
            message += f"... и еще {len(pending_payments) - 10} платежей"

        keyboard.add(types.InlineKeyboardButton("🔙 В АДМИНКУ", callback_data="admin_panel"))

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except Exception as e:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data.startswith('admin_view_payment_'))
def admin_view_payment_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    payment_id = call.data.replace("admin_view_payment_", "")
    payment = storage.get_payment_by_id(payment_id)

    if not payment:
        bot.answer_callback_query(call.id, "❌ Платеж не найден", show_alert=True)
        return

    user = storage.get_user(payment['user_id'])
    username = user.get('username') if user else f"ID: {payment['user_id']}"
    first_name = user.get('first_name', 'Пользователь') if user else 'Пользователь'

    plan = SUBSCRIPTION_PLANS.get(payment.get('subscription_type', 'card_30days'), {})
    plan_name = plan.get('name', 'Неизвестно')

    created_at = payment.get('created_at', 'Неизвестно')
    if isinstance(created_at, str):
        try:
            created_dt = datetime.fromisoformat(created_at)
            created_at = created_dt.strftime("%d.%m.%Y %H:%M")
        except:
            pass

    message = (
        f"👤 <b>Пользователь:</b> @{username} ({first_name})\n"
        f"🆔 <b>ID:</b> {payment['user_id']}\n\n"
        f"💰 <b>Сумма:</b> {payment.get('amount', 0)} {plan.get('asset', 'RUB')}\n"
        f"📅 <b>Тариф:</b> {plan_name}\n"
        f"🔢 <b>Код оплаты:</b> <code>{payment.get('payment_code', 'нет')}</code>\n"
        f"📅 <b>Создан:</b> {created_at}\n"
        f"🆔 <b>ID платежа:</b> {payment_id}\n\n"
        f"<b>Действия:</b>"
    )

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(
        types.InlineKeyboardButton("✅ ПОДТВЕРДИТЬ ОПЛАТУ", callback_data=f"admin_approve_{payment_id}"),
        types.InlineKeyboardButton("❌ ОТКЛОНИТЬ", callback_data=f"admin_reject_{payment_id}")
    )
    keyboard.add(types.InlineKeyboardButton("🔙 К СПИСКУ ПЛАТЕЖЕЙ", callback_data="admin_check_payments"))

    if payment.get('photo_id') and payment.get('file_type'):
        if payment['file_type'] == 'photo':
            bot.send_photo(
                call.message.chat.id,
                payment['photo_id'],
                caption=message,
                reply_markup=keyboard
            )
        else:
            bot.send_document(
                call.message.chat.id,
                payment['photo_id'],
                caption=message,
                reply_markup=keyboard
            )
    else:
        try:
            bot.edit_message_text(
                message,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=keyboard
            )
        except:
            bot.send_message(
                call.message.chat.id,
                message,
                reply_markup=keyboard
            )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_panel')
def admin_panel_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("📢 ОТПРАВИТЬ УВЕДОМЛЕНИЕ", callback_data="admin_send"))
    keyboard.add(types.InlineKeyboardButton("📊 СТАТИСТИКА", callback_data="admin_stats"))
    keyboard.add(types.InlineKeyboardButton("👥 ПОДПИСЧИКИ", callback_data="admin_subs"))
    keyboard.add(types.InlineKeyboardButton("💳 ПРОВЕРИТЬ ПЛАТЕЖИ", callback_data="admin_check_payments"))
    keyboard.add(types.InlineKeyboardButton("🔨 УПРАВЛЕНИЕ БАНАМИ", callback_data="admin_ban_menu"))
    keyboard.add(types.InlineKeyboardButton("📋 ЛОГИ ДЕЙСТВИЙ", callback_data="admin_logs"))
    keyboard.add(types.InlineKeyboardButton("💾 СОХРАНИТЬ ДАННЫЕ", callback_data="admin_save"))
    keyboard.add(types.InlineKeyboardButton("🔙 НА ГЛАВНУЮ", callback_data="back_to_start"))

    try:
        bot.edit_message_text(
            "👑 <b>ПАНЕЛЬ АДМИНИСТРАТОРА</b>\n\n"
            "<b>Доступные действия:</b>\n"
            "• Отправка уведомлений о бустах\n"
            "• Просмотр статистики\n"
            "• Управление подписчиками\n"
            "• Проверка платежей картой\n"
            "• <b>Управление банами</b> - ЗАБЛОКИРОВАТЬ пользователей\n"
            "• Просмотр логов действий\n"
            "• Сохранение данных\n\n"
            "Выберите действие:",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            "👑 <b>ПАНЕЛЬ АДМИНИСТРАТОРА</b>\n\n"
            "<b>Доступные действия:</b>\n"
            "• Отправка уведомлений о бустах\n"
            "• Просмотр статистики\n"
            "• Управление подписчиками\n"
            "• Проверка платежей картой\n"
            "• <b>Управление банами</b> - ЗАБЛОКИРОВАТЬ пользователей\n"
            "• Просмотр логов действий\n"
            "• Сохранение данных\n\n"
            "Выберите действие:",
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_stats')
def admin_stats_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    stats = storage.get_stats()
    subscribed_users = storage.get_subscribed_users()

    pending_card = 0
    completed_card = 0
    for payment in storage.card_payments.values():
        if payment.get('status') == 'pending_review':
            pending_card += 1
        elif payment.get('status') == 'completed':
            completed_card += 1

    crypto_count = len([p for p in storage.payments.values() if p.get('status') == 'completed'])

    message = (
        "📊 <b>СТАТИСТИКА БОТА</b>\n\n"
        f"👥 <b>Всего пользователей:</b> {stats['total_users']}\n"
        f"⭐ <b>Активных подписок:</b> {stats['active_subs']}\n"
        f"👥 <b>Всего рефералов:</b> {stats['total_referrals']}\n"
        f"🚫 <b>Забанено пользователей:</b> {stats['banned_users']}\n"
        f"⚠️ <b>С предупреждениями:</b> {stats['users_with_warnings']}\n\n"
        f"💰 <b>Крипто доход:</b> {stats['crypto_revenue']:.2f} USDT ({crypto_count} платежей)\n"
        f"💳 <b>Карта доход:</b> {stats['card_revenue']} RUB ({completed_card} платежей)\n"
        f"⏳ <b>Ожидают проверки:</b> {pending_card}\n\n"
        f"📈 <b>Активные подписчики:</b> {len(subscribed_users)}"
    )

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("🔙 В АДМИНКУ", callback_data="admin_panel"))

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_subs')
def admin_subs_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    subscribed_users = storage.get_subscribed_users()

    if not subscribed_users:
        message = "📭 <b>Нет активных подписчиков</b>"
    else:
        message = "👥 <b>АКТИВНЫЕ ПОДПИСЧИКИ:</b>\n\n"
        for i, user in enumerate(subscribed_users[:20], 1):
            username = user.get('username') or f"id{user['user_id']}"
            if user.get('subscription'):
                until_date = user['subscription']['until'].strftime("%d.%m.%Y")
                plan = SUBSCRIPTION_PLANS.get(user['subscription'].get('type', 'card_30days'), {})
                plan_name = plan.get('name', '30 дней')
                days_left = (user['subscription']['until'] - datetime.now()).days
                if days_left < 0:
                    days_left = 0
                message += f"{i}. @{username} ({plan_name}, {days_left} дн., до {until_date})\n"
            else:
                message += f"{i}. @{username} (без подписки)\n"

        if len(subscribed_users) > 20:
            message += f"\n... и еще {len(subscribed_users) - 20} подписчиков"

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("🔙 В АДМИНКУ", callback_data="admin_panel"))

    try:
        bot.edit_message_text(
            message,
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            message,
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_save')
def admin_save_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    storage.save_to_file()
    bot.answer_callback_query(call.id, "✅ Данные сохранены в файл data.json")
    bot.send_message(call.message.chat.id, "✅ <b>Данные успешно сохранены в файл data.json</b>")


# ========== ОСТАЛЬНЫЕ ФУНКЦИИ РАССЫЛКИ ==========
@bot.callback_query_handler(func=lambda call: call.data == 'admin_send')
def admin_send_start(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    user_states[call.from_user.id] = {
        'state': 'admin_waiting_text',
        'chat_id': call.message.chat.id
    }

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_cancel"))

    try:
        bot.edit_message_text(
            "📝 <b>ВВЕДИТЕ ТЕКСТ УВЕДОМЛЕНИЯ О БУСТЕ:</b>\n\n"
            "<b>Можно отправить:</b>\n"
            "1. <b>Только текст</b> - отправьте текстовое сообщение\n"
            "2. <b>Фото с текстом</b> - отправьте фото, текст должен быть в подписи (caption)\n\n"
            "<b>Пример текста:</b>\n"
            "• Буст в ближайшее время\n"
            "• Начало через 15 минут\n"
            "• Рекомендую быть осторожным\n\n"
            "<b>Примечание:</b>\n"
            "Если отправляете фото без текста - вас попросят ввести текст отдельно",
            call.message.chat.id,
            call.message.message_id,
            reply_markup=keyboard
        )
    except:
        bot.send_message(
            call.message.chat.id,
            "📝 <b>ВВЕДИТЕ ТЕКСТ УВЕДОМЛЕНИЯ О БУСТЕ:</b>\n\n"
            "<b>Можно отправить:</b>\n"
            "1. <b>Только текст</b> - отправьте текстовое сообщение\n"
            "2. <b>Фото с текстом</b> - отправьте фото, текст должен быть в подписи (caption)\n\n"
            "<b>Пример текста:</b>\n"
            "• Буст в ближайшее время\n"
            "• Начало через 15 минут\n"
            "• Рекомендую быть осторожным\n\n"
            "<b>Примечание:</b>\n"
            "Если отправляете фото без текста - вас попросят ввести текст отдельно",
            reply_markup=keyboard
        )


@bot.message_handler(func=lambda message: message.from_user.id == ADMIN_USER_ID and
                                          message.from_user.id in user_states and
                                          user_states[message.from_user.id].get('state') in ['admin_waiting_text',
                                                                                             'admin_waiting_text_after_photo'])
def admin_receive_text_or_photo(message):
    user_id = message.from_user.id

    if user_id not in user_states:
        return

    state = user_states[user_id]['state']

    if state == 'admin_waiting_text':
        if message.photo:
            return

        text = message.text
        photo_id = None

        user_states[user_id] = {
            'state': 'admin_waiting_danger',
            'text': text,
            'photo_id': photo_id,
            'chat_id': message.chat.id
        }

        keyboard = types.InlineKeyboardMarkup()
        for level_key, level_data in DANGER_LEVELS.items():
            keyboard.add(
                types.InlineKeyboardButton(
                    f"{level_data['emoji']} {level_data['name']}",
                    callback_data=f"admin_danger_{level_key}"
                )
            )
        keyboard.add(types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_cancel"))

        bot.send_message(
            message.chat.id,
            f"📝 <b>Текст уведомления:</b>\n{text}\n\n"
            "⚠️ <b>ВЫБЕРИТЕ УРОВЕНЬ ОПАСНОСТИ:</b>",
            reply_markup=keyboard
        )

    elif state == 'admin_waiting_text_after_photo':
        text = message.text
        photo_id = user_states[user_id].get('photo_id')

        user_states[user_id] = {
            'state': 'admin_waiting_danger',
            'text': text,
            'photo_id': photo_id,
            'chat_id': message.chat.id
        }

        keyboard = types.InlineKeyboardMarkup()
        for level_key, level_data in DANGER_LEVELS.items():
            keyboard.add(
                types.InlineKeyboardButton(
                    f"{level_data['emoji']} {level_data['name']}",
                    callback_data=f"admin_danger_{level_key}"
                )
            )
        keyboard.add(types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_cancel"))

        if photo_id:
            try:
                bot.send_photo(
                    message.chat.id,
                    photo_id,
                    caption=f"📝 <b>Текст уведомления:</b>\n{text}\n\n"
                            "⚠️ <b>ВЫБЕРИТЕ УРОВЕНЬ ОПАСНОСТИ:</b>",
                    reply_markup=keyboard
                )
            except:
                bot.send_message(
                    message.chat.id,
                    f"📝 <b>Текст уведомления:</b>\n{text}\n\n"
                    "⚠️ <b>ВЫБЕРИТЕ УРОВЕНЬ ОПАСНОСТИ:</b>",
                    reply_markup=keyboard
                )
        else:
            bot.send_message(
                message.chat.id,
                f"📝 <b>Текст уведомления:</b>\n{text}\n\n"
                "⚠️ <b>ВЫБЕРИТЕ УРОВЕНЬ ОПАСНОСТИ:</b>",
                reply_markup=keyboard
            )


@bot.callback_query_handler(func=lambda call: call.data.startswith('admin_danger_'))
def admin_receive_danger(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    danger_key = call.data.replace("admin_danger_", "")
    danger_data = DANGER_LEVELS.get(danger_key, DANGER_LEVELS['medium'])

    if call.from_user.id not in user_states:
        bot.answer_callback_query(call.id, "❌ Ошибка: состояние не найдено", show_alert=True)
        return

    state = user_states[call.from_user.id]
    text = state.get('text', '')
    photo_id = state.get('photo_id')

    preview_text, _ = format_boost_message(text, danger_key, photo_id)

    user_states[call.from_user.id] = {
        'state': 'admin_confirm_send',
        'text': text,
        'photo_id': photo_id,
        'danger': danger_key,
        'chat_id': call.message.chat.id
    }

    keyboard = types.InlineKeyboardMarkup()
    keyboard.add(
        types.InlineKeyboardButton("✅ ОТПРАВИТЬ", callback_data="admin_confirm_send_final"),
        types.InlineKeyboardButton("❌ ОТМЕНА", callback_data="admin_cancel_send")
    )

    if photo_id:
        try:
            bot.send_photo(
                call.message.chat.id,
                photo_id,
                caption=(
                    f"📋 <b>ПРЕДПРОСМОТР СООБЩЕНИЯ:</b>\n\n"
                    f"{preview_text}\n\n"
                    f"Уровень опасности: {danger_data['emoji']} {danger_data['name']}\n\n"
                    "<b>Отправить всем подписчикам?</b>"
                ),
                reply_markup=keyboard
            )
        except:
            bot.send_message(
                call.message.chat.id,
                f"📋 <b>ПРЕДПРОСМОТР СООБЩЕНИЯ:</b>\n\n{preview_text}\n\n"
                f"Уровень опасности: {danger_data['emoji']} {danger_data['name']}\n\n"
                "<b>Отправить всем подписчикам?</b>",
                reply_markup=keyboard
            )
    else:
        bot.send_message(
            call.message.chat.id,
            f"📋 <b>ПРЕДПРОСМОТР СООБЩЕНИЯ:</b>\n\n{preview_text}\n\n"
            f"Уровень опасности: {danger_data['emoji']} {danger_data['name']}\n\n"
            "<b>Отправить всем подписчиков?</b>",
            reply_markup=keyboard
        )


@bot.callback_query_handler(func=lambda call: call.data == 'admin_confirm_send_final')
def admin_send_broadcast(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    if call.from_user.id not in user_states:
        bot.answer_callback_query(call.id, "❌ Ошибка: данные не найдены", show_alert=True)
        return

    state = user_states[call.from_user.id]
    text = state.get('text', '')
    photo_id = state.get('photo_id')
    danger_key = state.get('danger', 'medium')

    subscribed_users = storage.get_subscribed_users()

    if not subscribed_users:
        bot.answer_callback_query(call.id, "❌ Нет активных подписчиков", show_alert=True)
        return

    message_text, _ = format_boost_message(text, danger_key, photo_id)

    sent_count = 0
    failed_count = 0
    total = len(subscribed_users)

    status_message = bot.send_message(
        call.message.chat.id,
        f"⏳ <b>НАЧИНАЮ РАССЫЛКУ...</b>\n\n"
        f"Количество получателей: {total}\n"
        f"Формат: {'фото + текст' if photo_id else 'только текст'}\n"
        f"Уровень опасности: {DANGER_LEVELS[danger_key]['emoji']} {DANGER_LEVELS[danger_key]['name']}"
    )

    for i, user in enumerate(subscribed_users):
        try:
            if photo_id:
                bot.send_photo(
                    chat_id=user['user_id'],
                    photo=photo_id,
                    caption=message_text
                )
            else:
                bot.send_message(
                    chat_id=user['user_id'],
                    text=message_text
                )
            sent_count += 1

            if (i + 1) % 5 == 0:
                try:
                    bot.edit_message_text(
                        f"⏳ <b>РАССЫЛКА В ПРОЦЕССЕ...</b>\n\n"
                        f"Отправлено: {sent_count}/{total}\n"
                        f"Ошибок: {failed_count}\n"
                        f"Уровень: {DANGER_LEVELS[danger_key]['emoji']}",
                        call.message.chat.id,
                        status_message.message_id
                    )
                except:
                    pass

            time.sleep(0.3)

        except Exception as e:
            logging.error(f"Ошибка отправки пользователю {user['user_id']}: {e}")
            failed_count += 1
            time.sleep(1)

    report = (
        f"✅ <b>РАССЫЛКА ЗАВЕРШЕНА!</b>\n\n"
        f"📤 <b>Отправлено успешно:</b> {sent_count}\n"
        f"❌ <b>Не отправлено:</b> {failed_count}\n"
        f"📊 <b>Всего получателей:</b> {total}\n"
        f"⚠️ <b>Уровень опасности:</b> {DANGER_LEVELS[danger_key]['emoji']} "
        f"{DANGER_LEVELS[danger_key]['name']}\n"
        f"🖼️ <b>Формат:</b> {'фото + текст' if photo_id else 'только текст'}\n\n"
        f"<i>Рассылка сохранена в истории</i>"
    )

    storage.add_broadcast(call.from_user.id, text, photo_id, danger_key, sent_count)

    try:
        bot.edit_message_text(
            report,
            call.message.chat.id,
            status_message.message_id
        )
    except:
        bot.send_message(
            call.message.chat.id,
            report
        )

    if call.from_user.id in user_states:
        del user_states[call.from_user.id]

    bot.answer_callback_query(call.id, "✅ Рассылка завершена")


@bot.callback_query_handler(func=lambda call: call.data in ['admin_cancel', 'admin_cancel_send'])
def admin_cancel_callback(call):
    if call.from_user.id != ADMIN_USER_ID:
        return

    if call.from_user.id in user_states:
        del user_states[call.from_user.id]

    try:
        bot.edit_message_text(
            "❌ Рассылка отменена.",
            call.message.chat.id,
            call.message.message_id
        )
    except:
        bot.send_message(
            call.message.chat.id,
            "❌ Рассылка отменена."
        )


# ========== ЗАПУСК БОТА ==========
def main():
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        handlers=[
            logging.FileHandler('bot.log', encoding='utf-8'),
            logging.StreamHandler()
        ]
    )

    logging.info("=" * 50)
    logging.info("🚀 ЗАПУСК БОТА STANDOFF 2 BOOST С СИСТЕМОЙ БАНОВ")
    logging.info("=" * 50)
    logging.info(f"🤖 Бот: @{BOT_USERNAME}")
    logging.info(f"👑 Админ: {ADMIN_USER_ID}")
    logging.info(f"💳 Карта: {CARD_PAYMENT_DETAILS['card_number']}")
    logging.info(f"🏦 Банк: {CARD_PAYMENT_DETAILS['bank']}")
    logging.info(f"👤 Получатель: {CARD_PAYMENT_DETAILS['card_holder']}")

    cryptobot_check = cryptobot.get_me()
    if cryptobot_check['success']:
        logging.info(f"✅ CryptoBot подключен! App ID: {cryptobot_check['app_id']}")
    else:
        logging.warning(f"⚠️ CryptoBot не подключен: {cryptobot_check.get('error')}")
        logging.info("💳 Будет работать только оплата картой")

    storage.load_from_file()
    logging.info(f"👥 Загружено пользователей: {len(storage.users)}")
    logging.info(f"💳 Загружено платежей картой: {len(storage.card_payments)}")
    logging.info(f"💰 Загружено крипто-платежей: {len(storage.payments)}")
    logging.info(f"🔨 Загружено банов: {len(storage.bans)}")
    logging.info(f"📋 Загружено логов: {len(storage.admin_logs)}")

    logging.info("🔄 Запуск бота...")

    while True:
        try:
            bot.polling(none_stop=True, timeout=30, interval=2)
        except Exception as e:
            logging.error(f"❌ Ошибка в работе бота: {e}")
            logging.info("🔄 Перезапуск через 10 секунд...")
            time.sleep(10)
            storage.save_to_file()


if __name__ == '__main__':
    main()