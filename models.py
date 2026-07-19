# models.py
"""
Модели данных для симулятора криптобиржи.
Включает заявки, сделки, тики, свечи, аккаунт и стакан.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple
import time

# ---------- Константы ----------
MAKER_FEE = 0.001  # 0.1%
TAKER_FEE = 0.002  # 0.2%
# Начальные цены для пар (в рюлях)
INITIAL_PRICES = {
    "BTC/RUL": 5_000_000.0,
    "ETH/RUL": 300_000.0,
    "SOL/RUL": 20_000.0,
}
# Годовая волатильность (будет использоваться для генератора, но теперь модель ОУ)
VOLATILITIES = {
    "BTC/RUL": 0.5,   # базовая (не используется напрямую в новой модели)
    "ETH/RUL": 0.7,
    "SOL/RUL": 0.9,
}
# Минимальные шаги цены и объёма
MIN_PRICE_STEPS = {
    "BTC/RUL": 100.0,
    "ETH/RUL": 10.0,
    "SOL/RUL": 1.0,
}
MIN_AMOUNT_STEPS = {
    "BTC/RUL": 0.001,
    "ETH/RUL": 0.01,
    "SOL/RUL": 0.1,
}


class OrderType(Enum):
    LIMIT = "limit"
    MARKET = "market"
    STOP_LOSS = "stop_loss"
    TAKE_PROFIT = "take_profit"


class OrderSide(Enum):
    BUY = "buy"
    SELL = "sell"


class OrderStatus(Enum):
    ACTIVE = "active"
    FILLED = "filled"
    CANCELLED = "cancelled"
    TRIGGERED = "triggered"  # для стоп-заявок, ожидающих активации


@dataclass
class Tick:
    timestamp: float
    bid: float
    ask: float
    last: float


@dataclass
class Candle:
    timestamp: float  # время открытия
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class Order:
    id: int
    pair: str
    side: OrderSide
    type: OrderType
    price: float  # 0 для market
    amount: float
    trigger_price: float = 0.0
    filled: float = 0.0
    status: OrderStatus = OrderStatus.ACTIVE
    timestamp: float = field(default_factory=time.time)


@dataclass
class Trade:
    id: int
    order_id: int
    pair: str
    side: OrderSide
    price: float
    amount: float
    fee: float
    fee_currency: str
    timestamp: float = field(default_factory=time.time)


class Account:
    """Хранит балансы пользователя: свободные и заблокированные."""

    def __init__(self, initial_rul: float = 1_000_000.0) -> None:
        self.balances: Dict[str, Dict[str, float]] = {
            "RUL": {"free": initial_rul, "locked": 0.0},
            "BTC": {"free": 0.0, "locked": 0.0},
            "ETH": {"free": 0.0, "locked": 0.0},
            "SOL": {"free": 0.0, "locked": 0.0},
        }

    def lock(self, currency: str, amount: float) -> bool:
        """Блокирует средства. Возвращает False при нехватке."""
        if amount <= 0:
            return True
        bal = self.balances[currency]
        if bal["free"] < amount:
            return False
        bal["free"] -= amount
        bal["locked"] += amount
        return True

    def unlock(self, currency: str, amount: float) -> None:
        """Разблокирует средства."""
        if amount <= 0:
            return
        bal = self.balances[currency]
        bal["locked"] -= amount
        bal["free"] += amount

    def apply_trade(
        self,
        paid_currency: str,
        paid_amount: float,
        received_currency: str,
        received_amount: float,
    ) -> None:
        """Списывает paid_amount и зачисляет received_amount."""
        self.balances[paid_currency]["locked"] -= paid_amount
        self.balances[received_currency]["free"] += received_amount

    def total_value(self, last_prices: Dict[str, float]) -> float:
        """Оценочная стоимость портфеля в RUL по last-ценам."""
        value = self.balances["RUL"]["free"] + self.balances["RUL"]["locked"]
        for base, quote_price in last_prices.items():
            cur = base.split("/")[0]  # BTC, ETH, SOL
            amount = self.balances[cur]["free"] + self.balances[cur]["locked"]
            value += amount * quote_price
        return value