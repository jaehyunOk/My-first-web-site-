"""2단계: 토큰 발급 → 계좌 확인 → 미국 주식 현재가 → (선택) 과거 1분봉 저장.

실행 (PC에서, 허용 IP 등록한 곳에서):
  python toss_api.py                  # 토큰·계좌·현재가·수수료 확인
  python toss_api.py candles 250      # 백테스트용 1분봉을 최근 250거래일치 data/에 저장
"""
import sys
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import dotenv_values

BASE = "https://openapi.tossinvest.com"
env = dotenv_values(Path(__file__).parent / ".env")
TICKERS = "NVDA TSLA AMD AAPL AMZN GOOGL PLTR SOFI INTC F BAC UBER MARA RIVN TQQQ SOXL".split()


def get_token():
    # shortcut: 실행할 때마다 새 토큰 발급. 토큰은 클라이언트당 1개만 유효해서 두 프로그램을 동시에 돌리면 서로 끊김 → 봇 만들 때 파일 캐시로 바꿀 것
    r = requests.post(f"{BASE}/oauth2/token", data={
        "grant_type": "client_credentials",
        "client_id": env["TOSS_CLIENT_ID"].strip(),
        "client_secret": env["TOSS_CLIENT_SECRET"].strip(),
    }, timeout=10)
    if r.status_code != 200:
        sys.exit(f"토큰 발급 실패 {r.status_code}: {r.text}\n(access_denied 면 허용 IP, invalid_client 면 키 값을 확인)")
    return r.json()["access_token"]


def get(token, path, account=False, **params):
    headers = {"Authorization": f"Bearer {token}"}
    if account:
        headers["X-Tossinvest-Account"] = env["TOSS_ACCOUNT"].strip()
    for _ in range(5):
        r = requests.get(f"{BASE}{path}", headers=headers, params=params, timeout=10)
        if r.status_code != 429:  # 초당 호출 한도 초과면 잠깐 쉬고 재시도
            break
        time.sleep(1)
    if r.status_code != 200:
        sys.exit(f"{path} 실패 {r.status_code}: {r.text}")
    return r.json()["result"]


def save_candles(token, days):
    """종목별 1분봉을 과거로 페이지를 넘기며 받아 data/{티커}_1m.csv 로 저장."""
    out = Path(__file__).parent / "data"
    out.mkdir(exist_ok=True)
    for t in TICKERS:
        rows, before, seen_days = [], None, set()
        while len(seen_days) <= days:
            params = {"symbol": t, "interval": "1m", "count": 200}
            if before:
                params["before"] = before
            res = get(token, "/api/v1/candles", **params)
            if not res["candles"]:
                break
            rows += res["candles"]
            seen_days |= {c["timestamp"][:10] for c in res["candles"]}
            before = res.get("nextBefore")
            if not before:
                break
            time.sleep(0.06)  # MARKET_DATA_CHART 한도(초당 20회) 아래로
        df = pd.DataFrame(rows).drop_duplicates("timestamp").sort_values("timestamp")
        df.to_csv(out / f"{t}_1m.csv", index=False)
        print(f"{t}: {len(df)}개 봉, {df.timestamp.iloc[0][:10]} ~ {df.timestamp.iloc[-1][:10]}")


if __name__ == "__main__":
    token = get_token()
    print("토큰 발급 OK")
    if not (env.get("TOSS_ACCOUNT") or "").strip().isdigit():
        print("계좌 목록 — 사용할 계좌의 accountSeq 숫자를 .env 의 TOSS_ACCOUNT 에 넣으세요:")
        print(get(token, "/api/v1/accounts"))
        sys.exit()
    for p in get(token, "/api/v1/prices", symbols=",".join(TICKERS)):
        print(f"  {p['symbol']:5} {p['lastPrice']} {p['currency']}")
    print("수수료:", get(token, "/api/v1/commissions", account=True))
    if sys.argv[1:2] == ["candles"]:
        save_candles(token, int(sys.argv[2]) if len(sys.argv) > 2 else 250)
