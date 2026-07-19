# exchange.py
"""
Ядро биржи: стаканы, матчинг, исполнение ордеров, обновление балансов,
обработка стоп-лосс / тейк-профит триггеров.
Встроенный маркет-мейкер гарантирует постоянную ликвидность.
"""

from __future__ import annotations
import time
import random
from typing import Dict, List, Optional, Tuple
from PyQt5.QtCore import QObject, pyqtSignal
from models import (
    Order, Trade, OrderType, OrderSide, OrderStatus, Account,
    MAKER_FEE, TAKER_FEE, INITIAL_PRICES,
)


class OrderBook:
    """Стакан для одной торговой пары с виртуальной ликвидностью."""

    def __init__(self, pair: str, base_currency: str, quote_currency: str = "RUL") -> None:
        self.pair = pair
        self.base = base_currency
        self.quote = quote_currency
        self.virtual_bids: Dict[float, float] = {}
        self.virtual_asks: Dict[float, float] = {}
        self.user_orders: Dict[int, Order] = {}
        self.orders_history: Dict[int, Order] = {}
        self.trades: List[Trade] = []
        self.triggered_orders: List[Order] = []
        self.last_price: float = INITIAL_PRICES[pair]
        self._order_id_counter = 0
        self._trade_id_counter = 0

    def _next_order_id(self) -> int:
        self._order_id_counter += 1
        return self._order_id_counter

    def _next_trade_id(self) -> int:
        self._trade_id_counter += 1
        return self._trade_id_counter

    def maintain_liquidity(self, mid_price: float) -> None:
        """
        Маркет-мейкер: пересоздаёт виртуальные уровни стакана с большими объёмами,
        чтобы гарантировать исполнение рыночных ордеров.
        """
        # Параметры спреда зависят от пары
        spread_pct = {"BTC/RUL": 0.0001, "ETH/RUL": 0.0002, "SOL/RUL": 0.0005}[self.pair]
        half_spread = mid_price * spread_pct / 2
        # Глубина 10 уровней с каждой стороны, шаг = спред/10
        step = mid_price * spread_pct / 5  # шаг в 20% от спреда, даст 5 шагов на полуспред
        depth = 10
        self.virtual_bids.clear()
        self.virtual_asks.clear()
        # Генерируем объемы: достаточно большие, чтобы перекрыть запросы до ~10 BTC, 100 ETH, 1000 SOL
        base_vol_bid = random.uniform(5.0, 15.0) if self.pair == "BTC/RUL" else \
                       random.uniform(50.0, 150.0) if self.pair == "ETH/RUL" else \
                       random.uniform(500.0, 1500.0)
        base_vol_ask = random.uniform(5.0, 15.0) if self.pair == "BTC/RUL" else \
                        random.uniform(50.0, 150.0) if self.pair == "ETH/RUL" else \
                        random.uniform(500.0, 1500.0)
        for i in range(depth):
            price_bid = round(mid_price - half_spread - i * step, 2)
            price_ask = round(mid_price + half_spread + i * step, 2)
            if price_bid <= 0 or price_ask <= 0:
                continue
            # Объем убывает с удалением
            self.virtual_bids[price_bid] = base_vol_bid * (1.0 - i / (depth + 1))
            self.virtual_asks[price_ask] = base_vol_ask * (1.0 - i / (depth + 1))

    def get_combined_levels(self) -> Tuple[Dict[float, float], Dict[float, float]]:
        combined_bids = dict(self.virtual_bids)
        combined_asks = dict(self.virtual_asks)
        for order in self.user_orders.values():
            if order.side == OrderSide.BUY:
                combined_bids[order.price] = combined_bids.get(order.price, 0.0) + (order.amount - order.filled)
            else:
                combined_asks[order.price] = combined_asks.get(order.price, 0.0) + (order.amount - order.filled)
        combined_bids = {p: v for p, v in combined_bids.items() if v > 0}
        combined_asks = {p: v for p, v in combined_asks.items() if v > 0}
        return combined_bids, combined_asks

    def place_order(self, order: Order, account: Account) -> List[Trade]:
        trades: List[Trade] = []
        if order.type == OrderType.MARKET:
            trades = self._execute_taker(order, account)
        elif order.type == OrderType.LIMIT:
            # Проверяем пересечение с противоположными уровнями
            if order.side == OrderSide.BUY and order.price >= self._best_ask():
                trades = self._execute_taker(order, account)
            elif order.side == OrderSide.SELL and order.price <= self._best_bid():
                trades = self._execute_taker(order, account)
            else:
                self._add_limit_order(order, account)
        else:  # стоп-лосс / тейк-профит: не блокируем средства, только записываем
            order.status = OrderStatus.TRIGGERED
            self.triggered_orders.append(order)
        self.orders_history[order.id] = order
        return trades

    def _best_bid(self) -> float:
        bids, _ = self.get_combined_levels()
        return max(bids.keys()) if bids else 0.0

    def _best_ask(self) -> float:
        _, asks = self.get_combined_levels()
        return min(asks.keys()) if asks else float('inf')

    def _add_limit_order(self, order: Order, account: Account) -> None:
        self.user_orders[order.id] = order

    def _execute_taker(self, order: Order, account: Account) -> List[Trade]:
        trades: List[Trade] = []
        remaining = order.amount
        side = order.side
        # Гарантируем наличие ликвидности (вызов maintain_liquidity должен быть перед этим)
        if side == OrderSide.BUY:
            _, levels = self.get_combined_levels()
            sorted_levels = sorted(levels.items(), key=lambda x: x[0])
        else:
            levels, _ = self.get_combined_levels()
            sorted_levels = sorted(levels.items(), key=lambda x: x[0], reverse=True)

        for price, volume in sorted_levels:
            if remaining <= 0:
                break
            if side == OrderSide.BUY and order.type == OrderType.LIMIT and price > order.price:
                break
            if side == OrderSide.SELL and order.type == OrderType.LIMIT and price < order.price:
                break
            exec_amount = min(remaining, volume)
            if exec_amount <= 0:
                continue
            fee = exec_amount * price * TAKER_FEE
            trade = Trade(
                id=self._next_trade_id(),
                order_id=order.id,
                pair=self.pair,
                side=side,
                price=price,
                amount=exec_amount,
                fee=fee,
                fee_currency="RUL",
            )
            trades.append(trade)
            self.trades.append(trade)
            self._reduce_level(side, price, exec_amount)
            order.filled += exec_amount
            remaining -= exec_amount
            if side == OrderSide.BUY:
                account.apply_trade("RUL", exec_amount * price + fee, self.base, exec_amount)
            else:
                account.apply_trade(self.base, exec_amount, "RUL", exec_amount * price - fee)
            self.last_price = price

        if order.filled >= order.amount - 1e-12:
            order.status = OrderStatus.FILLED
        else:
            if order.type == OrderType.MARKET:
                # Частичное исполнение: остаток отбрасываем, разблокировка излишков будет в Exchange
                order.status = OrderStatus.FILLED
            else:
                # Лимитный ордер не полностью исполнен, остаётся активным
                order.status = OrderStatus.ACTIVE
                self.user_orders[order.id] = order
        return trades

    def _reduce_level(self, side: OrderSide, price: float, amount: float) -> None:
        target = "ask" if side == OrderSide.BUY else "bid"
        if target == "ask" and price in self.virtual_asks:
            if self.virtual_asks[price] >= amount:
                self.virtual_asks[price] -= amount
                if self.virtual_asks[price] <= 0:
                    del self.virtual_asks[price]
                return
            else:
                amount -= self.virtual_asks[price]
                del self.virtual_asks[price]
        elif target == "bid" and price in self.virtual_bids:
            if self.virtual_bids[price] >= amount:
                self.virtual_bids[price] -= amount
                if self.virtual_bids[price] <= 0:
                    del self.virtual_bids[price]
                return
            else:
                amount -= self.virtual_bids[price]
                del self.virtual_bids[price]
        # Остаток с пользовательских ордеров
        for o in list(self.user_orders.values()):
            if o.price == price and o.side != side:
                exec_vol = min(amount, o.amount - o.filled)
                if exec_vol > 0:
                    o.filled += exec_vol
                    amount -= exec_vol
                    if o.filled >= o.amount - 1e-12:
                        o.status = OrderStatus.FILLED
                        del self.user_orders[o.id]
                if amount <= 0:
                    break

    def cancel_order(self, order_id: int, account: Account) -> bool:
        if order_id in self.user_orders:
            order = self.user_orders.pop(order_id)
            order.status = OrderStatus.CANCELLED
            if order.side == OrderSide.BUY:
                account.unlock("RUL", (order.amount - order.filled) * order.price)
            else:
                account.unlock(self.base, order.amount - order.filled)
            self.orders_history[order.id] = order
            return True
        for o in self.triggered_orders:
            if o.id == order_id:
                o.status = OrderStatus.CANCELLED
                self.triggered_orders.remove(o)
                # Средства для стоп-ордеров не были заблокированы, просто удаляем
                self.orders_history[o.id] = o
                return True
        return False

    def check_triggers(self, last_price: float) -> List[Order]:
        activated = []
        for order in self.triggered_orders[:]:
            trigger = False
            if order.type == OrderType.STOP_LOSS:
                if order.side == OrderSide.SELL and last_price <= order.trigger_price:
                    trigger = True
                elif order.side == OrderSide.BUY and last_price >= order.trigger_price:
                    trigger = True
            elif order.type == OrderType.TAKE_PROFIT:
                if order.side == OrderSide.SELL and last_price >= order.trigger_price:
                    trigger = True
                elif order.side == OrderSide.BUY and last_price <= order.trigger_price:
                    trigger = True
            if trigger:
                self.triggered_orders.remove(order)
                order.status = OrderStatus.ACTIVE
                order.type = OrderType.MARKET
                activated.append(order)
        return activated


class Exchange(QObject):
    order_updated = pyqtSignal(str)
    trade_added = pyqtSignal(str, Trade)
    balance_changed = pyqtSignal()
    orderbook_changed = pyqtSignal(str)
    log_message = pyqtSignal(str)  # для отладки

    def __init__(self, account: Account) -> None:
        super().__init__()
        self.account = account
        self.books: Dict[str, OrderBook] = {
            "BTC/RUL": OrderBook("BTC/RUL", "BTC"),
            "ETH/RUL": OrderBook("ETH/RUL", "ETH"),
            "SOL/RUL": OrderBook("SOL/RUL", "SOL"),
        }
        self.daily_stats: Dict[str, Dict[str, float]] = {}
        for pair, price in INITIAL_PRICES.items():
            self.daily_stats[pair] = {
                "open": price,
                "high": price,
                "low": price,
                "volume": 0.0,
                "prev_close": price,
            }

    def init_liquidity(self) -> None:
        for pair, book in self.books.items():
            book.maintain_liquidity(book.last_price)

    def place_order(
        self,
        pair: str,
        order_type: OrderType,
        side: OrderSide,
        amount: float,
        price: float = 0.0,
        trigger_price: float = 0.0,
    ) -> Optional[Order]:
        book = self.books[pair]
        order = Order(
            id=book._next_order_id(),
            pair=pair,
            side=side,
            type=order_type,
            price=price,
            amount=amount,
            trigger_price=trigger_price,
        )
        # Логика блокировки средств
        if order_type in (OrderType.MARKET, OrderType.LIMIT):
            if side == OrderSide.BUY:
                required_rul = amount * (price if order_type == OrderType.LIMIT else book._best_ask() or book.last_price)
                # Для рыночного добавляем запас 5%
                if order_type == OrderType.MARKET:
                    required_rul *= 1.05
                if not self.account.lock("RUL", required_rul):
                    self.log_message.emit(f"Недостаточно RUL для ордера {order.id}")
                    return None
            else:  # SELL
                if not self.account.lock(book.base, amount):
                    self.log_message.emit(f"Недостаточно {book.base} для ордера {order.id}")
                    return None
        # Стоп-ордера: средства не блокируем
        # Размещение
        trades = book.place_order(order, self.account)
        # Возврат излишка для рыночных ордеров buy
        if order_type == OrderType.MARKET and side == OrderSide.BUY and trades:
            spent = sum(t.price * t.amount + t.fee for t in trades)
            # required_rul - запас, разблокируем разницу
            self.account.unlock("RUL", required_rul - spent)
        for trade in trades:
            self.trade_added.emit(pair, trade)
        self.order_updated.emit(pair)
        self.balance_changed.emit()
        self.orderbook_changed.emit(pair)
        self.log_message.emit(f"Ордер {order.id} размещён, сделок: {len(trades)}")
        return order

    def cancel_order(self, pair: str, order_id: int) -> bool:
        book = self.books[pair]
        success = book.cancel_order(order_id, self.account)
        if success:
            self.order_updated.emit(pair)
            self.balance_changed.emit()
            self.orderbook_changed.emit(pair)
            self.log_message.emit(f"Ордер {order_id} отменён")
        return success

    def process_tick(self, pair: str, tick: Tick) -> None:
        book = self.books[pair]
        book.last_price = tick.last
        # Поддержание ликвидности (каждый тик)
        mid = (tick.bid + tick.ask) / 2
        book.maintain_liquidity(mid)
        # Проверка триггеров
        activated = book.check_triggers(tick.last)
        for order in activated:
            self._activate_triggered_order(pair, order)
        # Обновление статистики
        self._update_daily_stats(pair, tick.last, 0.0)
        self.orderbook_changed.emit(pair)

    def _activate_triggered_order(self, pair: str, order: Order) -> None:
        """Активирует стоп/тейк-профит: блокирует средства и исполняет как рыночный."""
        book = self.books[pair]
        # Блокируем средства
        if order.side == OrderSide.BUY:
            # Для рыночного ордера нужна оценка стоимости
            est_price = book._best_ask() if book._best_ask() != float('inf') else book.last_price
            required = order.amount * est_price * 1.05
            if not self.account.lock("RUL", required):
                self.log_message.emit(f"Активация ордера {order.id} не удалась: недостаточно RUL")
                order.status = OrderStatus.CANCELLED
                book.orders_history[order.id] = order
                return
            trades = book._execute_taker(order, self.account)
            # Возврат излишка
            if trades:
                spent = sum(t.price * t.amount + t.fee for t in trades)
                self.account.unlock("RUL", required - spent)
        else:
            if not self.account.lock(book.base, order.amount):
                self.log_message.emit(f"Активация ордера {order.id} не удалась: недостаточно {book.base}")
                order.status = OrderStatus.CANCELLED
                book.orders_history[order.id] = order
                return
            trades = book._execute_taker(order, self.account)
        for trade in trades:
            self.trade_added.emit(pair, trade)
        self.order_updated.emit(pair)
        self.balance_changed.emit()
        self.orderbook_changed.emit(pair)
        self.log_message.emit(f"Стоп-ордер {order.id} активирован, сделок: {len(trades)}")

    def _update_daily_stats(self, pair: str, price: float, volume: float) -> None:
        stats = self.daily_stats[pair]
        stats["high"] = max(stats["high"], price)
        stats["low"] = min(stats["low"], price)
        stats["volume"] += volume

    def get_user_orders(self, pair: str) -> List[Order]:
        book = self.books[pair]
        return list(book.user_orders.values()) + book.triggered_orders

    def get_order_history(self, pair: str) -> List[Order]:
        book = self.books[pair]
        return list(book.orders_history.values())

    def get_trade_history(self, pair: str) -> List[Trade]:
        return self.books[pair].trades

    def get_orderbook_snapshot(self, pair: str) -> Tuple[List[Tuple[float, float]], List[Tuple[float, float]]]:
        book = self.books[pair]
        bids, asks = book.get_combined_levels()
        sorted_bids = sorted(bids.items(), key=lambda x: x[0], reverse=True)[:20]
        sorted_asks = sorted(asks.items(), key=lambda x: x[0])[:20]
        return sorted_bids, sorted_asks