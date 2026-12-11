"""1단계 점검: 파이썬, 라이브러리, .env 가 제대로 준비됐는지 확인한다. 키 값은 출력하지 않는다."""
import sys

print("파이썬 버전:", sys.version.split()[0])
assert sys.version_info >= (3, 10), "파이썬 3.10 이상이 필요합니다."

import requests  # noqa: F401  (설치 여부만 확인)
from dotenv import dotenv_values

env = dotenv_values(".env")
for key in ("TOSS_CLIENT_ID", "TOSS_CLIENT_SECRET", "TOSS_ACCOUNT"):
    value = env.get(key) or ""
    ok = value and not value.startswith("여기에")
    print(f"{key}: {'OK (' + str(len(value)) + '자)' if ok else '비어 있음 — .env 를 채우세요'}")
