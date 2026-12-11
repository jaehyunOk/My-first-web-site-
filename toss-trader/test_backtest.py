"""백테스트 매매 로직 자체 점검: python test_backtest.py"""
import pandas as pd

from backtest import find_trade


def make_day(rows):
    idx = pd.date_range("2026-01-05 09:30", periods=len(rows), freq="5min", tz="America/New_York")
    return pd.DataFrame(rows, columns=["Open", "High", "Low", "Close", "Volume"], index=idx)


# 레인지(첫 봉) 고가 101, 저가 99 → 돌파 후 2R(=105) 익절
up = make_day([[100, 101, 99, 100.5, 1000], [100.5, 102, 100.4, 101.8, 1000], [101.8, 105.5, 101.7, 105, 1000],
               [105, 105, 104, 104, 1000], [104, 104, 103, 103, 1000]])
_, entry, exit_ = find_trade(up, 1, None, "or_low", "2R")
assert (entry, exit_) == (101, 105), (entry, exit_)

# 돌파 후 레인지 저가(99) 이탈 → 손절
down = make_day([[100, 101, 99, 100.5, 1000], [100.5, 102, 100.4, 101.8, 1000], [101.8, 101.9, 98, 98.5, 1000],
                 [98.5, 99, 98, 98, 1000], [98, 98, 97, 97, 1000]])
_, entry, exit_ = find_trade(down, 1, None, "or_low", "EOD")
assert (entry, exit_) == (101, 99), (entry, exit_)

# 레인지가 음봉이면 매매 안 함
flat = make_day([[100, 101, 99, 99.5, 1000]] + [[99.5, 102, 99, 101, 1000]] * 4)
assert find_trade(flat, 1, None, "or_low", "EOD") is None
print("OK")
