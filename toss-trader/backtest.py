"""ORB(오프닝 레인지 돌파) 단타 전략 백테스트.

실행: python backtest.py
데이터: 야후 파이낸스 5분봉(최근 60일 한도). 처음 실행할 때 data/ 폴더에 저장해 두고 재사용한다.
shortcut: 5분봉 60일치만 사용함. 결과를 믿으려면 더 긴 1분봉 데이터(예: 토스 API 캔들)로 다시 검증해야 함.
"""
import itertools
from pathlib import Path

import pandas as pd
import yfinance as yf

TICKERS = "NVDA TSLA AMD AAPL AMZN GOOGL PLTR SOFI INTC F BAC UBER MARA RIVN TQQQ SOXL".split()
CAPITAL_KRW = 500_000
MAX_POSITIONS = 2            # 동시 보유 최대 종목 수
MAX_ORDER_KRW = 250_000      # 1회 최대 주문 금액
DAILY_LOSS_LIMIT_KRW = 15_000  # 하루 손실이 이만큼 나면 그날 신규 진입 중단
COST_PER_SIDE = 0.001 + 0.0005  # 수수료 0.1%(토스 확인 필요) + 슬리피지 0.05%, 매수·매도 각각
BAR_MIN = 5
DATA = Path(__file__).parent / "data"


def load():
    DATA.mkdir(exist_ok=True)
    f5, fd, ffx = DATA / "bars5m.pkl", DATA / "daily.pkl", DATA / "usdkrw.pkl"
    if not f5.exists():
        yf.download(TICKERS, period="60d", interval="5m", group_by="ticker", progress=False).to_pickle(f5)
        yf.download(TICKERS, period="6mo", interval="1d", group_by="ticker", progress=False).to_pickle(fd)
        yf.download("KRW=X", period="5d", progress=False).to_pickle(ffx)
    fx = float(pd.read_pickle(ffx)["Close"].iloc[-1].squeeze())
    return pd.read_pickle(f5), pd.read_pickle(fd), fx


def atr14(daily):
    """종목별 14일 ATR. 당일 값은 쓰지 않도록 하루 밀어서 반환."""
    out = {}
    for t in TICKERS:
        d = daily[t].dropna()
        prev = d["Close"].shift()
        tr = pd.concat([d["High"] - d["Low"], (d["High"] - prev).abs(), (d["Low"] - prev).abs()], axis=1).max(axis=1)
        out[t] = tr.rolling(14).mean().shift()
    return pd.DataFrame(out)


def find_trade(day, or_bars, atr, stop_mode, exit_mode):
    """한 종목의 하루치 5분봉에서 매수 1회를 시뮬레이션. 거래 없으면 None.

    반환: (진입시각, 진입가, 청산가)
    """
    if len(day) <= or_bars + 1:
        return None
    rng = day.iloc[:or_bars]
    or_high, or_low = rng["High"].max(), rng["Low"].min()
    if rng["Close"].iloc[-1] <= rng["Open"].iloc[0]:  # 레인지 구간이 양봉이 아니면 패스
        return None
    tp = (day["High"] + day["Low"] + day["Close"]) / 3
    vwap = (tp * day["Volume"]).cumsum() / day["Volume"].cumsum()

    last = len(day) - 1  # 마지막 봉(15:55 시작) 직전인 15:50 봉 종가에서 강제 청산
    exit_i = last - 1
    for i in range(or_bars, exit_i):
        bar = day.iloc[i]
        if bar["High"] <= or_high or day["Close"].iloc[i - 1] <= vwap.iloc[i - 1]:
            continue
        entry = max(or_high, bar["Open"])
        stop = or_low if stop_mode == "or_low" else max(or_low, entry - stop_mode * atr)
        risk = entry - stop
        if risk <= 0:
            return None
        target = entry + 2 * risk if exit_mode == "2R" else None
        if bar["Close"] < stop:  # 진입한 봉에서 바로 손절선 아래로 마감
            return day.index[i], entry, stop
        for j in range(i + 1, exit_i + 1):
            b = day.iloc[j]
            if b["Low"] <= stop:  # 같은 봉에서 손절·익절이 둘 다 닿으면 손절로 처리(보수적)
                return day.index[i], entry, min(stop, b["Open"])
            if target and b["High"] >= target:
                return day.index[i], entry, max(target, b["Open"])
        return day.index[i], entry, day["Close"].iloc[exit_i]
    return None


def run(bars, atr, fx, or_min, stop_mode, exit_mode):
    or_bars = or_min // BAR_MIN
    trades = []
    for date in sorted(set(bars.index.date)):
        signals = []
        for t in TICKERS:
            day = bars[t][bars.index.date == date].dropna()
            a = atr[t].get(pd.Timestamp(date), float("nan"))
            if day.empty or (stop_mode != "or_low" and pd.isna(a)):
                continue
            tr = find_trade(day, or_bars, a, stop_mode, exit_mode)
            if tr:
                signals.append((tr[0], t, tr[1], tr[2]))
        realized, open_n = 0.0, 0
        # shortcut: 동시 보유는 '먼저 신호 난 순서대로 최대 2개'로 근사(청산 후 재진입 슬롯은 고려 안 함)
        for when, t, entry, exit_ in sorted(signals):
            if open_n >= MAX_POSITIONS or realized <= -DAILY_LOSS_LIMIT_KRW:
                break
            qty = int(MAX_ORDER_KRW / fx // (entry * (1 + COST_PER_SIDE)))
            if qty == 0:  # 1주도 못 사는 비싼 종목
                continue
            pnl = qty * (exit_ * (1 - COST_PER_SIDE) - entry * (1 + COST_PER_SIDE)) * fx
            realized += pnl
            open_n += 1
            trades.append({"date": date, "ticker": t, "qty": qty, "entry": entry, "exit": exit_, "pnl_krw": pnl})
    return pd.DataFrame(trades)


def summary(tr):
    if tr.empty:
        return {"trades": 0}
    daily = tr.groupby("date")["pnl_krw"].sum()
    equity = CAPITAL_KRW + daily.cumsum()
    return {
        "trades": len(tr),
        "win%": round(100 * (tr["pnl_krw"] > 0).mean(), 1),
        "total_krw": round(tr["pnl_krw"].sum()),
        "return%": round(100 * tr["pnl_krw"].sum() / CAPITAL_KRW, 2),
        "maxDD_krw": round((equity - equity.cummax()).min()),
        "avg_win": round(tr.loc[tr.pnl_krw > 0, "pnl_krw"].mean() or 0),
        "avg_loss": round(tr.loc[tr.pnl_krw <= 0, "pnl_krw"].mean() or 0),
    }


if __name__ == "__main__":
    bars, daily, fx = load()
    bars.index = bars.index.tz_convert("America/New_York")
    atr = atr14(daily)
    atr.index = atr.index.tz_localize(None)
    days = len(set(bars.index.date))
    print(f"기간: {bars.index[0].date()} ~ {bars.index[-1].date()} ({days}거래일), 환율 {fx:.0f}원\n")
    rows = []
    for or_min, stop_mode, exit_mode in itertools.product([5, 15, 30], ["or_low", 0.1, 0.25], ["2R", "EOD"]):
        s = summary(run(bars, atr, fx, or_min, stop_mode, exit_mode))
        rows.append({"OR(분)": or_min, "손절": stop_mode, "청산": exit_mode, **s})
    print(pd.DataFrame(rows).sort_values("total_krw", ascending=False).to_string(index=False))
