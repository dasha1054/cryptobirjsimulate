# ui.py
"""
Графический интерфейс симулятора криптобиржи.
Тёмная тема, свечной график с подсказками, стакан, панель ордеров, балансы.
"""

from __future__ import annotations
import sys
import random
from typing import Dict, List, Tuple, Optional
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QSplitter, QLabel, QComboBox, QPushButton, QTableWidget, QTableWidgetItem,
    QHeaderView, QTabWidget, QGroupBox, QLineEdit, QDoubleSpinBox,
    QAbstractSpinBox, QStatusBar, QSlider, QCheckBox, QStyleFactory,
    QAbstractItemView, QMessageBox, QFrame,
)
from PyQt5.QtCore import Qt, pyqtSignal, QTimer, QObject, QRectF, QEvent
from PyQt5.QtGui import QFont, QColor, QBrush, QPainter, QPicture
import pyqtgraph as pg

from models import (
    Order, Trade, OrderType, OrderSide, OrderStatus,
    INITIAL_PRICES, MIN_PRICE_STEPS, MIN_AMOUNT_STEPS,
)
from exchange import Exchange, Account
from market import MarketSimulator


# ---------- Мультиязычность ----------
class Translator:
    _current_lang = "en"
    _strings = {
        "en": {
            "window_title": "RUL Crypto Exchange Simulator",
            "pair": "Pair",
            "price": "Price",
            "change_24h": "24h Change",
            "high": "High",
            "low": "Low",
            "vol": "Vol",
            "orderbook": "Order Book",
            "price_col": "Price",
            "amount_col": "Amount",
            "place_order": "Place Order",
            "order_type": "Type",
            "trigger": "Trigger",
            "buy": "Buy",
            "sell": "Sell",
            "open_orders": "Open Orders",
            "id": "ID",
            "side": "Side",
            "type": "Type",
            "amount_filled": "Amount/Filled",
            "recent_trades": "Recent Trades",
            "time": "Time",
            "wallet": "Wallet",
            "currency": "Currency",
            "free": "Free",
            "locked": "Locked",
            "portfolio_value": "Portfolio Value",
            "trade_history": "Trade History",
            "order_history": "Order History",
            "status": "Status",
            "fee": "Fee",
            "timeframe": "Timeframe",
            "simulate_news": "⚡ Simulate News",
            "pause": "⏸ Pause",
            "resume": "▶ Resume",
            "speed": "Speed",
            "connected": "Connected (simulated)",
            "lang": "Language",
            "balance": "Balance",
        },
        "ru": {
            "window_title": "Симулятор криптобиржи RUL",
            "pair": "Пара",
            "price": "Цена",
            "change_24h": "Изм. за 24ч",
            "high": "Макс",
            "low": "Мин",
            "vol": "Объём",
            "orderbook": "Стакан",
            "price_col": "Цена",
            "amount_col": "Объём",
            "place_order": "Создать ордер",
            "order_type": "Тип",
            "trigger": "Триггер",
            "buy": "Купить",
            "sell": "Продать",
            "open_orders": "Активные ордера",
            "id": "ID",
            "side": "Сторона",
            "type": "Тип",
            "amount_filled": "Объём/Исп.",
            "recent_trades": "Последние сделки",
            "time": "Время",
            "wallet": "Кошелёк",
            "currency": "Валюта",
            "free": "Доступно",
            "locked": "Заблок.",
            "portfolio_value": "Стоимость портфеля",
            "trade_history": "История сделок",
            "order_history": "История ордеров",
            "status": "Статус",
            "fee": "Комиссия",
            "timeframe": "Таймфрейм",
            "simulate_news": "⚡ Новость",
            "pause": "⏸ Пауза",
            "resume": "▶ Продолжить",
            "speed": "Скорость",
            "connected": "Подключено (симуляция)",
            "lang": "Язык",
            "balance": "Баланс",
        }
    }

    @classmethod
    def set_lang(cls, lang: str) -> None:
        if lang in cls._strings:
            cls._current_lang = lang

    @classmethod
    def tr(cls, key: str) -> str:
        return cls._strings[cls._current_lang].get(key, key)


# ---------- Японские свечи (с подсказками при наведении) ----------
class CandlestickItem(pg.GraphicsObject):
    # Сигнал: индекс, O, H, L, C
    candleHovered = pyqtSignal(int, float, float, float, float)

    def __init__(self, data: List[Tuple[float, float, float, float, float]] = None) -> None:
        super().__init__()
        self.data = data if data else []
        self.picture = QPicture()
        self.w_scale = 0.4   # ширина свечи = 0.8 (2 * w_scale)
        self.setAcceptHoverEvents(True)
        self.generatePicture()

    def set_data(self, data: List[Tuple[float, float, float, float, float]]) -> None:
        self.data = data
        self.generatePicture()
        self.informViewBoundsChanged()

    def generatePicture(self) -> None:
        self.picture = QPicture()
        if not self.data:
            return
        p = QPainter(self.picture)
        p.setPen(pg.mkPen(color='w', width=1))
        w = self.w_scale
        for (x, o, h, l, c) in self.data:
            if h == l:
                continue
            color = pg.mkColor('#26a69a') if c >= o else pg.mkColor('#ef5350')
            p.setBrush(pg.mkBrush(color))
            p.setPen(pg.mkPen(color))
            p.drawLine(pg.QtCore.QPointF(x, l), pg.QtCore.QPointF(x, h))
            rect = pg.QtCore.QRectF(x - w, min(o, c), 2 * w, abs(c - o))
            p.drawRect(rect)
        p.end()

    def paint(self, p, *args):
        if self.picture:
            p.drawPicture(0, 0, self.picture)

    def boundingRect(self):
        if self.picture is None:
            return QRectF()
        return QRectF(self.picture.boundingRect())

    def hoverEvent(self, ev):
        if ev.type() == QEvent.GraphicsSceneHoverLeave:
            self.candleHovered.emit(-1, 0, 0, 0, 0)
            return
        if not self.data:
            return
        pos = self.mapFromScene(ev.scenePos())
        x = pos.x()
        idx = int(round(x))
        if 0 <= idx < len(self.data):
            _, o, h, l, c = self.data[idx]
            self.candleHovered.emit(idx, o, h, l, c)


# Тёмная тема
DARK_QSS = """
QMainWindow {
    background-color: #131722;
    color: #d1d4dc;
}
QWidget {
    background-color: #131722;
    color: #d1d4dc;
    font-family: "Segoe UI", "Arial";
    font-size: 12px;
}
QGroupBox {
    border: 1px solid #2a2e39;
    border-radius: 4px;
    margin-top: 8px;
    padding-top: 10px;
    font-weight: bold;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
}
QTableWidget {
    background-color: #1e222d;
    alternate-background-color: #262b38;
    gridline-color: #2a2e39;
    selection-background-color: #3a3f4b;
    border: 1px solid #2a2e39;
}
QHeaderView::section {
    background-color: #1e222d;
    color: #787b86;
    border: none;
    padding: 4px;
    font-weight: bold;
}
QLineEdit, QDoubleSpinBox, QComboBox {
    background-color: #1e222d;
    border: 1px solid #2a2e39;
    border-radius: 3px;
    padding: 5px;
    color: #d1d4dc;
}
QComboBox::drop-down {
    border: none;
}
QComboBox QAbstractItemView {
    background-color: #1e222d;
    color: #d1d4dc;
    selection-background-color: #3a3f4b;
}
QPushButton {
    background-color: #2a2e39;
    border: 1px solid #3a3f4b;
    border-radius: 3px;
    padding: 6px 12px;
    color: #d1d4dc;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #3a3f4b;
}
QPushButton#buyButton {
    background-color: #26a69a;
    color: white;
    border: none;
}
QPushButton#buyButton:hover {
    background-color: #2ec4b6;
}
QPushButton#sellButton {
    background-color: #ef5350;
    color: white;
    border: none;
}
QPushButton#sellButton:hover {
    background-color: #f44336;
}
QSlider::groove:horizontal {
    height: 6px;
    background: #2a2e39;
    border-radius: 3px;
}
QSlider::handle:horizontal {
    background: #5b6073;
    width: 14px;
    margin: -4px 0;
    border-radius: 7px;
}
QTabWidget::pane {
    border: 1px solid #2a2e39;
    background: #1e222d;
}
QTabBar::tab {
    background: #131722;
    color: #787b86;
    padding: 6px 15px;
    border: 1px solid #2a2e39;
    border-bottom: none;
}
QTabBar::tab:selected {
    background: #1e222d;
    color: #d1d4dc;
    border-bottom: 2px solid #f0b90b;
}
QStatusBar {
    background: #1e222d;
    color: #787b86;
}
"""


# ---------- Виджет тикера ----------
class TickerWidget(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(5, 2, 5, 2)

        self.lang_combo = QComboBox()
        self.lang_combo.addItems(["English", "Русский"])
        self.lang_combo.setFixedWidth(80)
        layout.addWidget(QLabel(Translator.tr("lang") + ":"))
        layout.addWidget(self.lang_combo)

        self.pair_combo = QComboBox()
        self.pair_combo.addItems(["BTC/RUL", "ETH/RUL", "SOL/RUL"])
        self.pair_combo.setFixedWidth(120)
        layout.addWidget(QLabel(Translator.tr("pair") + ":"))
        layout.addWidget(self.pair_combo)

        self.price_label = QLabel("0.00")
        self.price_label.setFont(QFont("Arial", 18, QFont.Bold))
        self.price_label.setStyleSheet("color: #f0b90b;")
        layout.addWidget(self.price_label)

        self.change_label = QLabel("0.00%")
        self.change_label.setFont(QFont("Arial", 12))
        layout.addWidget(self.change_label)

        layout.addSpacing(20)
        layout.addWidget(QLabel(Translator.tr("high") + ":"))
        self.high_label = QLabel("0.00")
        layout.addWidget(self.high_label)

        layout.addWidget(QLabel(Translator.tr("low") + ":"))
        self.low_label = QLabel("0.00")
        layout.addWidget(self.low_label)

        layout.addWidget(QLabel(Translator.tr("vol") + ":"))
        self.vol_label = QLabel("0.00")
        layout.addWidget(self.vol_label)

        layout.addStretch()


# ---------- Стакан ----------
class OrderBookWidget(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.bid_table = QTableWidget(0, 2)
        self.bid_table.setHorizontalHeaderLabels([Translator.tr("price_col"), Translator.tr("amount_col")])
        self.bid_table.horizontalHeader().setStretchLastSection(True)
        self.bid_table.verticalHeader().hide()
        self.bid_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.bid_table.setSelectionMode(QAbstractItemView.NoSelection)
        layout.addWidget(self.bid_table)

        self.ask_table = QTableWidget(0, 2)
        self.ask_table.setHorizontalHeaderLabels([Translator.tr("price_col"), Translator.tr("amount_col")])
        self.ask_table.horizontalHeader().setStretchLastSection(True)
        self.ask_table.verticalHeader().hide()
        self.ask_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.ask_table.setSelectionMode(QAbstractItemView.NoSelection)
        layout.addWidget(self.ask_table)

    def update_levels(self, bids: List[Tuple[float, float]], asks: List[Tuple[float, float]]) -> None:
        self._fill_table(self.bid_table, bids, is_bid=True)
        self._fill_table(self.ask_table, asks, is_bid=False)

    def _fill_table(self, table: QTableWidget, levels: List[Tuple[float, float]], is_bid: bool) -> None:
        table.setRowCount(len(levels))
        max_vol = max((v for _, v in levels), default=1.0)
        for row, (price, volume) in enumerate(levels):
            price_item = QTableWidgetItem(f"{price:,.2f}")
            vol_item = QTableWidgetItem(f"{volume:.4f}")
            if is_bid:
                intensity = int(50 + 100 * (volume / max_vol))
                color = QColor(38, 166, 154, intensity)
                price_item.setForeground(QBrush(QColor("#26a69a")))
            else:
                intensity = int(50 + 100 * (volume / max_vol))
                color = QColor(239, 83, 80, intensity)
                price_item.setForeground(QBrush(QColor("#ef5350")))
            price_item.setBackground(QBrush(color))
            vol_item.setBackground(QBrush(color))
            table.setItem(row, 0, price_item)
            table.setItem(row, 1, vol_item)


# ---------- Панель создания ордера ----------
class OrderPanel(QGroupBox):
    order_placed = pyqtSignal(str, str, str, float, float, float)

    def __init__(self, parent=None) -> None:
        super().__init__(Translator.tr("place_order"), parent)
        layout = QVBoxLayout(self)

        self.type_combo = QComboBox()
        self.type_combo.addItems(["Limit", "Market", "Stop-Loss", "Take-Profit"])
        layout.addWidget(QLabel(Translator.tr("order_type") + ":"))
        layout.addWidget(self.type_combo)

        self.price_input = QDoubleSpinBox()
        self.price_input.setDecimals(2)
        self.price_input.setRange(0, 1e9)
        self.price_input.setSingleStep(100)
        self.price_input.setPrefix("Price: ")
        layout.addWidget(self.price_input)

        self.trigger_input = QDoubleSpinBox()
        self.trigger_input.setDecimals(2)
        self.trigger_input.setRange(0, 1e9)
        self.trigger_input.setPrefix("Trigger: ")
        self.trigger_input.setVisible(False)
        layout.addWidget(self.trigger_input)

        self.amount_input = QDoubleSpinBox()
        self.amount_input.setDecimals(6)
        self.amount_input.setRange(0, 1e6)
        self.amount_input.setSingleStep(0.01)
        self.amount_input.setPrefix("Amount: ")
        layout.addWidget(self.amount_input)

        btn_layout = QHBoxLayout()
        self.buy_btn = QPushButton(Translator.tr("buy"))
        self.buy_btn.setObjectName("buyButton")
        self.sell_btn = QPushButton(Translator.tr("sell"))
        self.sell_btn.setObjectName("sellButton")
        btn_layout.addWidget(self.buy_btn)
        btn_layout.addWidget(self.sell_btn)
        layout.addLayout(btn_layout)

        self.type_combo.currentTextChanged.connect(self._on_type_changed)
        self.buy_btn.clicked.connect(lambda: self._emit_order("buy"))
        self.sell_btn.clicked.connect(lambda: self._emit_order("sell"))

    def _on_type_changed(self, text: str) -> None:
        if text in ("Stop-Loss", "Take-Profit"):
            self.trigger_input.setVisible(True)
            self.price_input.setVisible(True)
        elif text == "Market":
            self.trigger_input.setVisible(False)
            self.price_input.setVisible(False)
        else:
            self.trigger_input.setVisible(False)
            self.price_input.setVisible(True)

    def _emit_order(self, side: str) -> None:
        order_type = self.type_combo.currentText()
        price = self.price_input.value() if order_type != "Market" else 0.0
        trigger = self.trigger_input.value() if order_type in ("Stop-Loss", "Take-Profit") else 0.0
        amount = self.amount_input.value()
        if amount <= 0:
            return
        main_window = self.window()
        pair = main_window.ticker.pair_combo.currentText()
        self.order_placed.emit(pair, order_type, side, price, amount, trigger)


# ---------- Основное окно ----------
class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(Translator.tr("window_title"))
        self.setMinimumSize(1400, 900)

        # Стартовый баланс 10 миллионов рюлей
        self.account = Account(initial_rul=10_000_000.0)
        self.exchange = Exchange(self.account)
        self.market_sim = MarketSimulator()
        self.exchange.init_liquidity()

        self.candle_data: Dict[str, List[Tuple[float, float, float, float, float]]] = {
            pair: [] for pair in self.exchange.books
        }
        self.current_pair = "BTC/RUL"
        self.timeframe = "1m"
        self._tf_seconds = {"1m": 60, "5m": 300, "15m": 900}

        self._init_ui()
        self._apply_style()
        self._connect_signals()

        self.market_sim.start()

        self._ui_timer = QTimer()
        self._ui_timer.timeout.connect(self._update_ui)
        self._ui_timer.start(200)

        self.ticker.lang_combo.currentTextChanged.connect(self._on_lang_changed)

    def _init_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(4, 4, 4, 4)
        main_layout.setSpacing(4)

        self.ticker = TickerWidget()
        self.ticker.pair_combo.currentTextChanged.connect(self._on_pair_changed)
        main_layout.addWidget(self.ticker)

        splitter = QSplitter(Qt.Horizontal)

        self.orderbook_widget = OrderBookWidget()
        splitter.addWidget(self.orderbook_widget)

        center_widget = QWidget()
        center_layout = QVBoxLayout(center_widget)
        center_layout.setContentsMargins(0, 0, 0, 0)

        graph_controls = QHBoxLayout()
        self.tf_combo = QComboBox()
        self.tf_combo.addItems(["1m", "5m", "15m"])
        self.tf_combo.currentTextChanged.connect(self._on_tf_changed)
        graph_controls.addWidget(QLabel(Translator.tr("timeframe") + ":"))
        graph_controls.addWidget(self.tf_combo)

        self.news_btn = QPushButton(Translator.tr("simulate_news"))
        self.news_btn.clicked.connect(self._simulate_news)
        graph_controls.addWidget(self.news_btn)

        graph_controls.addStretch()
        self.pause_btn = QPushButton(Translator.tr("pause"))
        self.pause_btn.setCheckable(True)
        self.pause_btn.toggled.connect(self._toggle_pause)
        graph_controls.addWidget(self.pause_btn)

        self.speed_slider = QSlider(Qt.Horizontal)
        self.speed_slider.setRange(1, 100)
        self.speed_slider.setValue(10)
        self.speed_slider.valueChanged.connect(self._speed_changed)
        graph_controls.addWidget(QLabel(Translator.tr("speed") + ":"))
        graph_controls.addWidget(self.speed_slider)
        self.speed_label = QLabel("1.0x")
        graph_controls.addWidget(self.speed_label)

        center_layout.addLayout(graph_controls)

        self.graph_widget = pg.PlotWidget()
        self.graph_widget.setBackground('#131722')
        self.graph_widget.showGrid(x=True, y=True, alpha=0.3)
        self.candle_item = CandlestickItem()
        self.graph_widget.addItem(self.candle_item)
        center_layout.addWidget(self.graph_widget, stretch=1)

        splitter.addWidget(center_widget)

        # Правая панель
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)

        # Компактный баланс
        self.balance_group = QGroupBox(Translator.tr("balance"))
        bal_layout = QVBoxLayout()
        self.bal_rul_label = QLabel("RUL: 0.00")
        self.bal_btc_label = QLabel("BTC: 0.00")
        self.bal_eth_label = QLabel("ETH: 0.00")
        self.bal_sol_label = QLabel("SOL: 0.00")
        for lbl in (self.bal_rul_label, self.bal_btc_label, self.bal_eth_label, self.bal_sol_label):
            lbl.setFont(QFont("Arial", 10))
            bal_layout.addWidget(lbl)
        self.balance_group.setLayout(bal_layout)
        right_layout.addWidget(self.balance_group)

        self.order_panel = OrderPanel(right_panel)
        right_layout.addWidget(self.order_panel)

        self.open_orders_table = QTableWidget(0, 5)
        self.open_orders_table.setHorizontalHeaderLabels([
            Translator.tr("id"), Translator.tr("side"), Translator.tr("type"),
            Translator.tr("price"), Translator.tr("amount_filled")
        ])
        self.open_orders_table.horizontalHeader().setStretchLastSection(True)
        self.open_orders_table.verticalHeader().hide()
        self.open_orders_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right_layout.addWidget(QLabel(Translator.tr("open_orders")))
        right_layout.addWidget(self.open_orders_table)

        self.trades_table = QTableWidget(0, 4)
        self.trades_table.setHorizontalHeaderLabels([
            Translator.tr("price"), Translator.tr("amount"), Translator.tr("side"), Translator.tr("time")
        ])
        self.trades_table.horizontalHeader().setStretchLastSection(True)
        self.trades_table.verticalHeader().hide()
        self.trades_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        right_layout.addWidget(QLabel(Translator.tr("recent_trades")))
        right_layout.addWidget(self.trades_table)

        splitter.addWidget(right_panel)
        splitter.setSizes([200, 800, 350])
        main_layout.addWidget(splitter, stretch=1)

        self.tabs = QTabWidget()
        self._init_balance_tab()
        self._init_trade_history_tab()
        self._init_order_history_tab()
        main_layout.addWidget(self.tabs)

        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self._default_status_msg = f"{Translator.tr('connected')} | Speed: 1.0x | Pair: {self.current_pair}"
        self.status_bar.showMessage(self._default_status_msg)

    def _init_balance_tab(self) -> None:
        self.balance_table = QTableWidget(0, 3)
        self.balance_table.setHorizontalHeaderLabels([
            Translator.tr("currency"), Translator.tr("free"), Translator.tr("locked")
        ])
        self.balance_table.horizontalHeader().setStretchLastSection(True)
        self.balance_table.verticalHeader().hide()
        self.balance_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.total_value_label = QLabel(Translator.tr("portfolio_value") + ": 0.00 RUL")
        self.total_value_label.setFont(QFont("Arial", 14, QFont.Bold))
        self.total_value_label.setAlignment(Qt.AlignRight)
        layout = QVBoxLayout()
        layout.addWidget(self.total_value_label)
        layout.addWidget(self.balance_table)
        tab = QWidget()
        tab.setLayout(layout)
        self.tabs.addTab(tab, Translator.tr("wallet"))

    def _init_trade_history_tab(self) -> None:
        self.trade_history_table = QTableWidget(0, 6)
        self.trade_history_table.setHorizontalHeaderLabels([
            Translator.tr("time"), Translator.tr("pair"), Translator.tr("side"),
            Translator.tr("price"), Translator.tr("amount"), Translator.tr("fee")
        ])
        self.trade_history_table.horizontalHeader().setStretchLastSection(True)
        self.trade_history_table.verticalHeader().hide()
        self.trade_history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(self.trade_history_table)
        self.tabs.addTab(tab, Translator.tr("trade_history"))

    def _init_order_history_tab(self) -> None:
        self.order_history_table = QTableWidget(0, 7)
        self.order_history_table.setHorizontalHeaderLabels([
            Translator.tr("id"), Translator.tr("pair"), Translator.tr("side"),
            Translator.tr("type"), Translator.tr("price"), Translator.tr("amount"),
            Translator.tr("status")
        ])
        self.order_history_table.horizontalHeader().setStretchLastSection(True)
        self.order_history_table.verticalHeader().hide()
        self.order_history_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.addWidget(self.order_history_table)
        self.tabs.addTab(tab, Translator.tr("order_history"))

    def _apply_style(self) -> None:
        self.setStyleSheet(DARK_QSS)

    def _connect_signals(self) -> None:
        self.market_sim.tick_updated.connect(self._on_new_tick)
        self.market_sim.candle_updated.connect(self._on_new_candle)
        self.exchange.order_updated.connect(self._refresh_orders)
        self.exchange.trade_added.connect(self._on_new_trade)
        self.exchange.balance_changed.connect(self._refresh_balances)
        self.exchange.orderbook_changed.connect(self._refresh_orderbook)
        self.exchange.log_message.connect(self.status_bar.showMessage)
        self.order_panel.order_placed.connect(self._place_order)
        self.candle_item.candleHovered.connect(self._on_candle_hover)

    def _on_lang_changed(self, text: str) -> None:
        lang = "ru" if text == "Русский" else "en"
        Translator.set_lang(lang)
        self.retranslate_ui()

    def retranslate_ui(self) -> None:
        self.setWindowTitle(Translator.tr("window_title"))
        self.balance_group.setTitle(Translator.tr("balance"))
        self.order_panel.setTitle(Translator.tr("place_order"))
        self.order_panel.buy_btn.setText(Translator.tr("buy"))
        self.order_panel.sell_btn.setText(Translator.tr("sell"))
        self.news_btn.setText(Translator.tr("simulate_news"))
        self.pause_btn.setText(Translator.tr("pause") if not self.pause_btn.isChecked() else Translator.tr("resume"))
        self.open_orders_table.setHorizontalHeaderLabels([
            Translator.tr("id"), Translator.tr("side"), Translator.tr("type"),
            Translator.tr("price"), Translator.tr("amount_filled")
        ])
        self.trades_table.setHorizontalHeaderLabels([
            Translator.tr("price"), Translator.tr("amount"), Translator.tr("side"), Translator.tr("time")
        ])
        self.balance_table.setHorizontalHeaderLabels([
            Translator.tr("currency"), Translator.tr("free"), Translator.tr("locked")
        ])
        self.trade_history_table.setHorizontalHeaderLabels([
            Translator.tr("time"), Translator.tr("pair"), Translator.tr("side"),
            Translator.tr("price"), Translator.tr("amount"), Translator.tr("fee")
        ])
        self.order_history_table.setHorizontalHeaderLabels([
            Translator.tr("id"), Translator.tr("pair"), Translator.tr("side"),
            Translator.tr("type"), Translator.tr("price"), Translator.tr("amount"),
            Translator.tr("status")
        ])
        self.total_value_label.setText(Translator.tr("portfolio_value") + ": ...")
        self.tabs.setTabText(0, Translator.tr("wallet"))
        self.tabs.setTabText(1, Translator.tr("trade_history"))
        self.tabs.setTabText(2, Translator.tr("order_history"))
        self.orderbook_widget.bid_table.setHorizontalHeaderLabels(
            [Translator.tr("price_col"), Translator.tr("amount_col")])
        self.orderbook_widget.ask_table.setHorizontalHeaderLabels(
            [Translator.tr("price_col"), Translator.tr("amount_col")])
        self._default_status_msg = f"{Translator.tr('connected')} | Speed: {self.speed_slider.value()/10:.1f}x | Pair: {self.current_pair}"
        self.status_bar.showMessage(self._default_status_msg)

    def _on_pair_changed(self, pair: str) -> None:
        self.current_pair = pair
        self._update_graph()
        self._refresh_orderbook(pair)
        self._refresh_orders(pair)
        self._refresh_ticker(pair)
        self._default_status_msg = f"{Translator.tr('connected')} | Speed: {self.speed_slider.value()/10:.1f}x | Pair: {pair}"
        self.status_bar.showMessage(self._default_status_msg)

    def _on_tf_changed(self, tf: str) -> None:
        self.timeframe = tf
        self._update_graph()

    def _speed_changed(self, val: int) -> None:
        speed = val / 10.0
        self.market_sim.set_speed(speed)
        self.speed_label.setText(f"{speed:.1f}x")
        self._default_status_msg = f"{Translator.tr('connected')} | Speed: {speed:.1f}x | Pair: {self.current_pair}"
        self.status_bar.showMessage(self._default_status_msg)

    def _toggle_pause(self, checked: bool) -> None:
        self.market_sim.pause(checked)
        self.pause_btn.setText(Translator.tr("resume") if checked else Translator.tr("pause"))

    def _simulate_news(self) -> None:
        shock = random.uniform(-8, 8)
        self.market_sim.jump_price(self.current_pair, shock)
        self.status_bar.showMessage(f"News: {shock:.1f}% on {self.current_pair}", 5000)

    def _on_new_tick(self, pair: str, tick) -> None:
        if pair == self.current_pair:
            self.ticker.price_label.setText(f"{tick.last:,.2f}")
            stats = self.exchange.daily_stats[pair]
            self.ticker.high_label.setText(f"{stats['high']:,.2f}")
            self.ticker.low_label.setText(f"{stats['low']:,.2f}")
            self.ticker.vol_label.setText(f"{stats['volume']:,.2f}")
            open_price = stats["open"]
            if open_price:
                change = (tick.last - open_price) / open_price * 100
                self.ticker.change_label.setText(f"{change:+.2f}%")
                if change >= 0:
                    self.ticker.change_label.setStyleSheet("color: #26a69a;")
                else:
                    self.ticker.change_label.setStyleSheet("color: #ef5350;")
        self.exchange.process_tick(pair, tick)

    def _on_new_candle(self, pair: str, candle: Candle) -> None:
        self.candle_data[pair].append((candle.timestamp, candle.open, candle.high, candle.low, candle.close))
        if len(self.candle_data[pair]) > 1000:
            self.candle_data[pair] = self.candle_data[pair][-1000:]
        if pair == self.current_pair:
            self._update_graph()

    def _update_graph(self) -> None:
        pair = self.current_pair
        raw = self.candle_data.get(pair, [])
        if not raw:
            return
        tf_sec = self._tf_seconds[self.timeframe]
        candles = []
        bucket_start = None
        bucket = None
        for t, o, h, l, c in raw:
            bucket_time = t - (t % tf_sec)
            if bucket_start is None or bucket_time != bucket_start:
                if bucket:
                    candles.append((bucket_start, bucket[0], bucket[1], bucket[2], bucket[3]))
                bucket_start = bucket_time
                bucket = [o, h, l, c]
            else:
                bucket[1] = max(bucket[1], h)
                bucket[2] = min(bucket[2], l)
                bucket[3] = c
        if bucket:
            candles.append((bucket_start, bucket[0], bucket[1], bucket[2], bucket[3]))

        # Преобразуем временные метки в целочисленные индексы (0, 1, 2, ...)
        indexed_candles = []
        for i, (ts, o, hi, lo, cl) in enumerate(candles):
            indexed_candles.append((float(i), o, hi, lo, cl))
        self.candle_item.set_data(indexed_candles)
        self.graph_widget.autoRange()

    def _on_candle_hover(self, idx: int, o: float, h: float, l: float, c: float) -> None:
        if idx < 0:
            self.status_bar.showMessage(self._default_status_msg)
            return
        self.status_bar.showMessage(f"O: {o:,.2f}  H: {h:,.2f}  L: {l:,.2f}  C: {c:,.2f}")

    def _refresh_orderbook(self, pair: str) -> None:
        if pair != self.current_pair:
            return
        bids, asks = self.exchange.get_orderbook_snapshot(pair)
        self.orderbook_widget.update_levels(bids, asks)

    def _refresh_orders(self, pair: str) -> None:
        if pair != self.current_pair:
            return
        orders = self.exchange.get_user_orders(pair)
        self.open_orders_table.setRowCount(len(orders))
        for i, o in enumerate(orders):
            self.open_orders_table.setItem(i, 0, QTableWidgetItem(str(o.id)))
            self.open_orders_table.setItem(i, 1, QTableWidgetItem(o.side.value))
            self.open_orders_table.setItem(i, 2, QTableWidgetItem(o.type.value))
            price_str = f"{o.price:,.2f}" if o.price else "Market"
            self.open_orders_table.setItem(i, 3, QTableWidgetItem(price_str))
            self.open_orders_table.setItem(i, 4, QTableWidgetItem(f"{o.filled:.4f}/{o.amount:.4f}"))
        self._refresh_order_history(pair)

    def _refresh_order_history(self, pair: str) -> None:
        all_orders = self.exchange.get_order_history(pair)
        self.order_history_table.setRowCount(len(all_orders))
        for i, o in enumerate(all_orders):
            self.order_history_table.setItem(i, 0, QTableWidgetItem(str(o.id)))
            self.order_history_table.setItem(i, 1, QTableWidgetItem(o.pair))
            self.order_history_table.setItem(i, 2, QTableWidgetItem(o.side.value))
            self.order_history_table.setItem(i, 3, QTableWidgetItem(o.type.value))
            self.order_history_table.setItem(i, 4, QTableWidgetItem(f"{o.price:,.2f}" if o.price else "Market"))
            self.order_history_table.setItem(i, 5, QTableWidgetItem(f"{o.amount:.4f}"))
            self.order_history_table.setItem(i, 6, QTableWidgetItem(o.status.value))

    def _on_new_trade(self, pair: str, trade: Trade) -> None:
        if pair == self.current_pair:
            self._update_recent_trades(pair)
        self._refresh_trade_history(pair)

    def _update_recent_trades(self, pair: str) -> None:
        trades = self.exchange.get_trade_history(pair)[-20:]
        self.trades_table.setRowCount(len(trades))
        for i, t in enumerate(reversed(trades)):
            self.trades_table.setItem(i, 0, QTableWidgetItem(f"{t.price:,.2f}"))
            self.trades_table.setItem(i, 1, QTableWidgetItem(f"{t.amount:.4f}"))
            side_item = QTableWidgetItem(t.side.value)
            if t.side == OrderSide.BUY:
                side_item.setForeground(QBrush(QColor("#26a69a")))
            else:
                side_item.setForeground(QBrush(QColor("#ef5350")))
            self.trades_table.setItem(i, 2, side_item)
            self.trades_table.setItem(i, 3, QTableWidgetItem(f"{t.timestamp:.0f}"))

    def _refresh_trade_history(self, pair: str) -> None:
        if self.tabs.currentIndex() == 1:
            trades = self.exchange.get_trade_history(pair)
            self.trade_history_table.setRowCount(len(trades))
            for i, t in enumerate(reversed(trades)):
                self.trade_history_table.setItem(i, 0, QTableWidgetItem(f"{t.timestamp:.0f}"))
                self.trade_history_table.setItem(i, 1, QTableWidgetItem(t.pair))
                self.trade_history_table.setItem(i, 2, QTableWidgetItem(t.side.value))
                self.trade_history_table.setItem(i, 3, QTableWidgetItem(f"{t.price:,.2f}"))
                self.trade_history_table.setItem(i, 4, QTableWidgetItem(f"{t.amount:.4f}"))
                self.trade_history_table.setItem(i, 5, QTableWidgetItem(f"{t.fee:.2f}"))

    def _refresh_balances(self) -> None:
        acc = self.account
        # Обновляем компактный баланс
        self.bal_rul_label.setText(f"RUL: {acc.balances['RUL']['free']:,.2f} (lock: {acc.balances['RUL']['locked']:,.2f})")
        self.bal_btc_label.setText(f"BTC: {acc.balances['BTC']['free']:.4f} (lock: {acc.balances['BTC']['locked']:.4f})")
        self.bal_eth_label.setText(f"ETH: {acc.balances['ETH']['free']:.4f} (lock: {acc.balances['ETH']['locked']:.4f})")
        self.bal_sol_label.setText(f"SOL: {acc.balances['SOL']['free']:.1f} (lock: {acc.balances['SOL']['locked']:.1f})")
        # Детальная таблица во вкладке Wallet
        currencies = ["RUL", "BTC", "ETH", "SOL"]
        self.balance_table.setRowCount(len(currencies))
        for i, cur in enumerate(currencies):
            self.balance_table.setItem(i, 0, QTableWidgetItem(cur))
            self.balance_table.setItem(i, 1, QTableWidgetItem(f"{acc.balances[cur]['free']:.4f}"))
            self.balance_table.setItem(i, 2, QTableWidgetItem(f"{acc.balances[cur]['locked']:.4f}"))
        last_prices = {}
        for pair, book in self.exchange.books.items():
            last_prices[pair] = book.last_price
        total = acc.total_value(last_prices)
        self.total_value_label.setText(f"{Translator.tr('portfolio_value')}: {total:,.2f} RUL")

    def _place_order(self, pair: str, order_type: str, side: str, price: float, amount: float, trigger: float) -> None:
        try:
            ot = OrderType(order_type.lower().replace("-", "_"))
            os = OrderSide(side)
            order = self.exchange.place_order(pair, ot, os, amount, price, trigger)
            if order is None:
                QMessageBox.warning(self, "Error", "Insufficient funds or invalid order.")
        except Exception as e:
            QMessageBox.warning(self, "Order Error", str(e))

    def _update_ui(self) -> None:
        pair = self.current_pair
        self._refresh_orderbook(pair)
        self._refresh_ticker(pair)

    def _refresh_ticker(self, pair: str) -> None:
        book = self.exchange.books[pair]
        self.ticker.price_label.setText(f"{book.last_price:,.2f}")
        stats = self.exchange.daily_stats[pair]
        self.ticker.high_label.setText(f"{stats['high']:,.2f}")
        self.ticker.low_label.setText(f"{stats['low']:,.2f}")
        self.ticker.vol_label.setText(f"{stats['volume']:,.2f}")
        open_price = stats["open"]
        if open_price:
            change = (book.last_price - open_price) / open_price * 100
            self.ticker.change_label.setText(f"{change:+.2f}%")
            self.ticker.change_label.setStyleSheet(
                "color: #26a69a;" if change >= 0 else "color: #ef5350;"
            )

    def closeEvent(self, event) -> None:
        self.market_sim.stop_simulation()
        event.accept()