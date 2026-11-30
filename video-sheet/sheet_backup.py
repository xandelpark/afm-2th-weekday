"""웨딩자동화시트 · 영상일정관리 시트를 xlsx 로 저장 (매일 08:00 · 20:00, launchd com.craw.sheetbackup).

  ~/시트저장용/YYYY-MM/웨딩자동화시트_YYYYMMDD_HHMM.xlsx
지우지 않는다 — 쌓이기만 한다.
"""
import datetime as dt
import os
import sys

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import videosheet as v  # noqa: E402  (spreadsheets 범위 토큰 재사용)

OUT = os.path.expanduser("~/시트저장용")
SHEETS = {
    "웨딩자동화시트": "1y-cPaQkFrpc7F-1iiIDY3XY4nBvoju--jkjxlY1BO4Q",
    "영상일정관리": v.SPREADSHEET_ID,
}


def main():
    now = dt.datetime.now()
    folder = os.path.join(OUT, now.strftime("%Y-%m"))
    os.makedirs(folder, exist_ok=True)
    token = v.creds().token
    lines, ok = [], True
    for name, sid in SHEETS.items():
        path = os.path.join(folder, f"{name}_{now:%Y%m%d_%H%M}.xlsx")
        try:
            r = requests.get(f"https://docs.google.com/spreadsheets/d/{sid}/export?format=xlsx",
                             headers={"Authorization": "Bearer " + token}, timeout=300)
            r.raise_for_status()
            if not r.content.startswith(b"PK") or len(r.content) < 10_000:
                raise RuntimeError(f"xlsx 아님 ({len(r.content)} bytes)")
            with open(path, "wb") as f:
                f.write(r.content)
            lines.append(f"{name} {len(r.content) // 1024}KB → {path}")
        except Exception as e:  # 하나 실패해도 나머지는 저장
            ok = False
            lines.append(f"{name} 실패: {e!r}")
    text = f"[시트저장] {now:%Y-%m-%d %H:%M}\n" + "\n".join(lines)
    print(text)
    os.makedirs(v.LOG_DIR, exist_ok=True)
    with open(os.path.join(v.LOG_DIR, "sheet_backup.log"), "a") as f:
        f.write(text + "\n")
    if not ok:
        v.notify("시트저장 실패 — 로그 확인")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
