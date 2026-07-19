# market.py
"""
Генератор тиков на основе процесса Орнштейна-Уленбека (возврат к среднему)
с пуассоновскими скачками для новостей. Гарантирует, что цена не падает ниже 1% от начальной.
"""

from __future__ import annotations
import time
import random
import numpy as np
from typing import Dict, List, Optional
from PyQt5.QtCore import QThread, pyqtSignal, QMutex, QWaitCondition
from models import Tick, Candle, INITIAL_PRICES


class MarketSimulator(QThread):
    tick_updated = pyqtSignal(str, Tick)
    candle_updated = pyqtSignal(str, Candle)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.pairs = ["BTC/RUL", "ETH/RUL", "SOL/RUL"]
        # Долгосрочные средние (логарифмы)
        self.log_means = {p: np.log(INITIAL_PRICES[p]) for p in self.pairs}
        # Текущие логарифмические цены
        self.log_prices = {p: np.log(INITIAL_PRICES[p]) for p in self.pairs}
        # Параметры ОУ: скорость возврата theta (в день), волатильность sigma (в день)
        self.theta = {"BTC/RUL": 0.3, "ETH/RUL": 0.4, "SOL/RUL": 0.5}  # 1/день
        self.sigma = {"BTC/RUL": 0.02, "ETH/RUL": 0.03, "SOL/RUL": 0.04}  # в день
        # Ограничение снизу: 1% от начальной цены
        self.min_log_prices = {p: np.log(INITIAL_PRICES[p] * 0.01) for p in self.pairs}
        # Для новостей: накопленный шок (экспоненциально затухает)
        self.news_shocks = {p: 0.0 for p in self.pairs}  # логарифмический сдвиг
        self.news_decay = 0.9  # затухание за тик (1 сек ~ 10 тиков, полный период ~30 сек)
        self._speed = 1.0
        self._paused = False
        self._mutex = QMutex()
        self._cond = QWaitCondition()
        self._current_candles: Dict[str, Candle] = {}
        self._candle_interval = 60.0
        self._last_candle_ts: Dict[str, float] = {}
        self._dt_base = 0.1  # 10 тиков в секунду в реальном времени симуляции

    def run(self) -> None:
        self._init_candles()
        while not self.isInterruptionRequested():
            self._mutex.lock()
            if self._paused:
                self._cond.wait(self._mutex)
            self._mutex.unlock()
            if self.isInterruptionRequested():
                break

            # Шаг по времени в днях (1 день = 86400 сек, у нас dt_base сек * speed)
            dt_real = self._dt_base / self._speed
            dt_days = dt_real / 86400.0

            for pair in self.pairs:
                # Процесс ОУ: d(log S) = theta * (mean - log S) dt + sigma dW
                log_s = self.log_prices[pair]
                drift = self.theta[pair] * (self.log_means[pair] - log_s) * dt_days
                vol = self.sigma[pair] * np.random.normal(0, np.sqrt(dt_days))
                # Применяем шок новости (если есть)
                shock = self.news_shocks[pair]
                self.news_shocks[pair] *= self.news_decay  # затухание
                log_s_new = log_s + drift + vol + shock
                # Ограничение снизу
                log_s_new = max(log_s_new, self.min_log_prices[pair])
                # Ограничение сверху (не обязательно, но для реализма: не выше 10x от начальной)
                log_s_new = min(log_s_new, np.log(INITIAL_PRICES[pair] * 10))
                self.log_prices[pair] = log_s_new
                mid = np.exp(log_s_new)

                # Спред в зависимости от пары
                spread_pct = {"BTC/RUL": 0.0001, "ETH/RUL": 0.0002, "SOL/RUL": 0.0005}[pair]
                spread = mid * spread_pct
                noise = spread * 0.1
                bid = mid - spread/2 + random.uniform(-noise, noise)
                ask = mid + spread/2 + random.uniform(-noise, noise)
                bid = max(bid, 0.01)
                ask = max(ask, bid + 0.01)
                last = bid + (ask - bid) * random.random()
                tick = Tick(time.time(), bid, ask, last)
                self.tick_updated.emit(pair, tick)
                self._update_candle(pair, tick)

            sleep_time = self._dt_base / self._speed
            time.sleep(sleep_time)

    def _init_candles(self) -> None:
        now = time.time()
        for pair in self.pairs:
            price = float(np.exp(self.log_prices[pair]))
            self._current_candles[pair] = Candle(now, price, price, price, price, 0.0)
            self._last_candle_ts[pair] = now

    def _update_candle(self, pair: str, tick: Tick) -> None:
        now = tick.timestamp
        candle = self._current_candles[pair]
        if now - self._last_candle_ts[pair] >= self._candle_interval:
            self.candle_updated.emit(pair, candle)
            price = tick.last
            self._current_candles[pair] = Candle(now, price, price, price, price, 0.0)
            self._last_candle_ts[pair] = now
        else:
            candle.high = max(candle.high, tick.last)
            candle.low = min(candle.low, tick.last)
            candle.close = tick.last
            candle.volume += random.uniform(0.1, 0.5)  # небольшой объём каждый тик

    def set_speed(self, speed: float) -> None:
        self._speed = max(0.1, min(10.0, speed))

    def pause(self, paused: bool) -> None:
        self._mutex.lock()
        self._paused = paused
        if not paused:
            self._cond.wakeAll()
        self._mutex.unlock()

    def jump_price(self, pair: str, percent: float) -> None:
        """Резкий скачок цены (новость)."""
        # Добавляем логарифмический шок
        shock = np.log(1 + percent / 100.0)
        self.news_shocks[pair] += shock
        # Дополнительно увеличиваем волатильность на время, меняя sigma (можно временно)
        # Просто оставим шок, он сам затухнет

    def stop_simulation(self) -> None:
        self.requestInterruption()
        self._mutex.lock()
        self._paused = False
        self._cond.wakeAll()
        self._mutex.unlock()
        self.wait()