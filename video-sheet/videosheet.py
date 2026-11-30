"""영상일정관리(이지연) 시트 자동 채우기.

마리안웨딩·오르비아트 캘린더에서 영상 촬영자 (D) 가 붙은 본식만 골라
날짜별로 미리 만들어 둔 빈 줄의 C~I 열을 채운다.
편집자(K)는 직원 작가(STAFF)가 찍은 건만 그 사람으로 채우고,
나머지 편집자·현재상태(J)·발송 쪽(L~O)은 건드리지 않는다.

  python videosheet.py auth              # 구글 승인 1회 (시트 + 캘린더 읽기)
  python videosheet.py run [--dry]       # 지난 채움 이후 ~ 어제까지 채우고, 직전 2주 변경 점검
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN_PATH = os.path.join(HERE, "token.json")
CLIENT_PATH = os.path.join(HERE, "client_secret.json")
LOG_DIR = os.path.join(HERE, "logs")
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/calendar.readonly",
]
SPREADSHEET_ID = "1JOMcwejeub5rUc62bes0DuaHeVEzuqmEore-cgqGFtw"
SHEET = "Sheet1"
SHEET_GID = 454626065
CALENDARS = [("orbiart01@gmail.com", "오르비"), ("schedulemanager05@gmail.com", "마리안웨딩")]
CHECK_DAYS = 14  # 이미 채운 줄 중 캘린더와 다시 맞춰 볼 기간
# 직원 작가 — 자기가 찍은 건 자기가 편집한다. 그 외 편집자는 사장님이 정한다.
STAFF = {"노시진", "유진환", "이지연", "배지현", "김희채", "박혜지", "김재형"}
# 편집 배정 — 빈 편집자(K) 칸을 남기지 않고 다 채운다. 한 주(월~일, 예식 날짜 기준) 안에서
# 자기 촬영분 포함 이지연 : 노시진 : 유진환 = 2 : 1 : 1 이 되게 (2026-11-30 사장님).
EDIT_RATIO = {"이지연": 2, "노시진": 1, "유진환": 1}
# 노시진은 오르비아트 위주, 유진환은 마리안웨딩 위주, 이지연은 남는 걸로 골고루 (2026-11-30)
# 단 개수 비율(2:1:1)이 업체보다 먼저 — 그 업체 칸이 모자라면 다른 업체 칸을 줘서라도 개수를 맞춘다.
EDIT_PREFER = {"노시진": "오르비", "유진환": "마리안웨딩"}
# 초상권 금지 신부는 신부이름(D) 칸을 사장님이 쓰던 연한 빨강으로 칠한다. 문제없는 사람은 그대로.
NO_PHOTO_BG = {"red": 0.95686275, "green": 0.8, "blue": 0.8}  # #F4CCCC
NO_PHOTO_NEG = re.compile(r"비동의|미동의|거부|금지|보호|원치|원하지|않|동의\s*[xX×]|[xX×]")


# ---------- 구글 연결 ----------

def creds():
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow

    c = None
    if os.path.exists(TOKEN_PATH):
        c = Credentials.from_authorized_user_file(TOKEN_PATH, SCOPES)
    if c and c.valid:
        return c
    if c and c.expired and c.refresh_token:
        c.refresh(Request())
    else:
        flow = InstalledAppFlow.from_client_secrets_file(CLIENT_PATH, SCOPES)
        c = flow.run_local_server(port=0, prompt="consent", open_browser=False,
                                   authorization_prompt_message="AUTH_URL {url}")
    with open(TOKEN_PATH, "w") as f:
        f.write(c.to_json())
    os.chmod(TOKEN_PATH, 0o600)
    return c


def services():
    from googleapiclient.discovery import build
    c = creds()
    return (build("sheets", "v4", credentials=c, cache_discovery=False),
            build("calendar", "v3", credentials=c, cache_discovery=False))


# ---------- 캘린더 ----------

def html_text(s):
    s = re.sub(r"</td>\s*<td[^>]*>", " : ", s or "")
    s = re.sub(r"<br\s*/?>|</p>|</tr>|</div>", "\n", s)
    s = re.sub(r"</?[a-zA-Z][^<>]*>", "", s)  # 진짜 태그만 (본문의 '<<<<<' 는 남긴다)
    return html.unescape(s).replace("\xa0", " ")


def field(text, label):
    """'라벨 : 값' 한 줄이거나, 라벨 다음 줄에 값이 오는 두 양식 모두 읽는다."""
    m = re.search(rf"{label}[ \t]*:[ \t]*([^\n]*)", text)
    if m and m.group(1).strip():
        return m.group(1).strip()
    m = re.search(rf"{label}[ \t]{{2,}}([^\n]+)", text)  # '라벨  값' (콜론 없이 칸 띄움)
    if m:
        return m.group(1).strip()
    m = re.search(rf"(?m)^[ \t]*{label}[ \t]*\n+[ \t]*([^\n]+)", text)
    return m.group(1).strip() if m else ""


def clean_phone(raw):
    """번호만 뽑는다. '->' 로 고쳐 적었으면 고친 번호를 쓴다."""
    nums = re.findall(r"01[0-9][\s\-.]?\d{3,4}[\s\-.]?\d{4}", raw)
    if not nums:
        return raw.strip()
    return nums[-1] if "->" in raw else nums[0]


def time_key(t):
    m = re.match(r"(\d+)", t or "")
    if not m:
        return 9999
    n = m.group(1)
    if "시" in t.split("(")[0] or len(n) <= 2:
        h, mi = int(n), 0
    else:
        h, mi = int(n[:-2]), int(n[-2:])
    if h < 9:
        h += 12
    return h * 60 + mi


def title_parts(title):
    segs = [x.strip() for x in title.split(".")]
    i = 2
    while i < len(segs) and (segs[i].startswith("(") or segs[i] == "테스트"):
        i += 1
    name = segs[i + 1] if i + 1 < len(segs) else ""
    d = re.search(r"\([dD]\)\s*([가-힣]{2,4})", title)
    return segs[0], name, d.group(1) if d else ""


# 완곡한 말도 잡는다(2026-11-30 사장님: "사진이 안 올라갔으면 좋겠어요" 같은 것도).
# 한 문장 안에 '어디에 올리는지' 말 + '싫다' 말이 같이 있으면 금지로 본다.
NO_PHOTO_WHERE = re.compile(
    r"홈페이지|홈폐이지|홈피|sns|인스타|블로그|유튜브|카페|포트폴리오|포토폴리오|포폴|홍보|광고|마케팅|"
    r"온라인|게시|업로드|올라|올리|공개|(사진|영상|촬영본|촬영물|얼굴)\S{0,4}\s?노출", re.I)
NO_PHOTO_NO = re.compile(
    r"원치|원하지|희망하지|않|말아|말았|안\s?올|안\s?해|안\s?하|안\s?됐|안\s?되|[xX×]|금지|비공개|모자이크|"
    r"부담|싫|자제|삼가|미리\s?말씀|동의\s?(하지|안|x)|비동의|미동의|거부")


def no_photo(title, text):
    """초상권 금지면 (True, 근거). 제목의 '초상권' 표기가 1순위, 없으면 예약서 본문에서
    '초상권 … 비동의/미동의/거부/보호' 또는 완곡한 말('홈페이지·SNS에 안 올라갔으면',
    '포트폴리오 용도 원치 않음', '얼굴 모자이크' 등)을 찾는다. 그냥 '초상권 동의합니다' 는 아님."""
    if "초상권" in title:
        return True, "제목"
    for m in re.finditer(r"초상권", text):
        near = text[m.start():m.start() + 40].split("\n")[0]
        if NO_PHOTO_NEG.search(near):
            return True, "본문: " + " ".join(near.split())
    for sent in re.split(r"[.!?\n]|ㅠ+|ㅜ+|\s-\s|\*|•|=====", text):
        if "팔로우" in sent or "얼굴 선호" in sent:
            continue
        if NO_PHOTO_WHERE.search(sent) and NO_PHOTO_NO.search(sent):
            return True, "본문: " + " ".join(sent.split())[:80]
    return False, ""


# 신부이름(D) 칸 메모 — 예약서의 촬영·편집 요청사항만 (2026-11-30 사장님).
NOTE_TAG = "[예약서 요청사항]"  # 내가 단 메모 표시. 이 표시 없는 메모(사람이 단 것)는 건드리지 않는다.
NOTE_DROP = re.compile(
    r"현금영수증|추천인|짝[꿍궁]|후기\s?(이벤트|할인|작성|참여)|후기이벤트|이벤트\s?참여|반값|https?://|"
    r"^\d{6}\s?\S+$|^\d{8}\s?\S+$|예약금|잔금|입금|카드결제|^_{3,}|^[-=]{3,}$|^없음$|^x$|"
    r"계약후기|다렉|얼리|패키지|당일\s?\d|^(심플|베이직|프리미엄|DVD|디비디)\s?\d|"
    # 편집자가 보는 시트라 상담 내부 메모·연락 기록·돈·앨범은 뺀다
    r"갑질|네거티브|진상|예민|까칠|까다|블랙|컴플|무례|부재|전화|통화|콜백|문자|연락|번호|"
    r"01[016789][\s\-.]?\d{3,4}[\s\-.]?\d{4}|"
    r"할인|\d+\s?만원|=\s?\d+\s*$|\d+\s?=\s?\d+|금액|결제|계약금|^[-+]\d+$|"
    r"앨범|주소|예약자|\d{4,8}\s?[가-힣]{2,4}\]?\)?\s*(입니다\.?)?$|"
    r"^\*?신부요청\s*:?$|^\(당일 상황에 따라\)$|"
    r"^(안녕하세요|감사합니다|잘\s?부탁드[려립]니다)[\s.!~^ㅎ]*$")
# '채널톡 - 1102 ✔️ …', '★★카톡 요청★★' 같은 상담 기록 머리는 떼고 내용만 남긴다
NOTE_CHAT = re.compile(
    r"^[★\s]*(\d[\d./]*\s*)?(채널톡|카톡\s?요청(사항)?|식순\s?있음|요청사항)?[★\s\-:]*[\d./]*\s*(✔️|✔)?[★\s\-:]*")
NOTE_LABEL = re.compile(r"^(\d\)\s*)?(기타\s*)?특이사항\s*(및\s*요구사항)?\s*:?\s*|^\*?특이사항\s*:\s*")
PRICE_LINE = re.compile(r"=====금액|(심플|베이직|프리미엄|반값)\s?\d+.*[-+=]|^\s*(심플|베이직|프리미엄)\s?\d+\s*/")


def request_note(label, text):
    """예약서에서 촬영·편집 요청만 뽑아 메모 글로. 없으면 ''."""
    if label == "마리안웨딩":
        body = text.split("2. 옵션 작성 항목", 1)[1] if "2. 옵션 작성 항목" in text else ""
    else:
        body = re.split(r"메이크업샵\s*IN/OUT시간[^\n]*\n", text, maxsplit=1)
        body = body[1] if len(body) > 1 else ""
    out = []
    for line in body.split("\n"):
        if PRICE_LINE.search(line):
            break
        line = NOTE_LABEL.sub("", " ".join(line.split()))
        line = NOTE_CHAT.sub("", line).strip()
        if not line or NOTE_DROP.search(line) or not re.search(r"[가-힣a-zA-Z]{2}", line):
            continue
        if line not in out:
            out.append(line)
    return "\n".join(out)[:3000]


def wanted(title):
    t = title.strip()
    if re.match(r"(예약변경|날짜변경|예약취소)", t):
        return False
    if not re.search(r"\([dD]\)", t):
        return False
    return not t.endswith(".m")  # 야외·데이트 제외


def fetch(cal, start, end):
    """[start, end] (날짜 포함) 사이의 본식 (D) 건."""
    out = []
    for cid, label in CALENDARS:
        token = None
        while True:
            r = cal.events().list(
                calendarId=cid, singleEvents=True, maxResults=250, pageToken=token,
                timeMin=f"{start}T00:00:00+09:00",
                timeMax=f"{end + dt.timedelta(days=1)}T00:00:00+09:00").execute()
            for e in r.get("items", []):
                title = e.get("summary", "")
                if e.get("status") == "cancelled" or not wanted(title):
                    continue
                day = (e["start"].get("date") or e["start"].get("dateTime", ""))[:10]
                text = html_text(e.get("description", ""))
                t, tname, d = title_parts(title)
                bride = field(text, "신부님 성함") or tname
                if label == "오르비":
                    raw_phone = field(text, "신부님 연락처")
                    email = field(text, "이메일")
                else:
                    after = text.split("신부님 성함", 1)[-1]
                    raw_phone = field(after, "전화 번호")
                    email = field(text, "이메일주소")
                found = re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", email or text)  # 칸이 없으면 본문 첫 메일
                email = found[0] if found else ""
                phone = clean_phone(raw_phone)
                note = raw_phone.replace(phone, "").strip(" -<>")
                nophoto, why = no_photo(title, text)
                out.append(dict(date=day, cal=label, title=title, time=t, d=d,
                                bride=bride, phone=phone, email=email, note=note,
                                nophoto=nophoto, nophoto_why=why,
                                request=request_note(label, text)))
            token = r.get("nextPageToken")
            if not token:
                break
    out.sort(key=lambda e: (e["date"], 0 if e["cal"] == "오르비" else 1, time_key(e["time"])))
    return out


# ---------- 시트 ----------

def read_sheet(sh):
    v = sh.spreadsheets().values().get(
        spreadsheetId=SPREADSHEET_ID, range=f"{SHEET}!A1:O").execute()["values"]
    rows = []
    for i, r in enumerate(v):
        r = r + [""] * (15 - len(r))
        rows.append((i + 1, r))
    return rows


def norm(s):
    return re.sub(r"[\s:]", "", s or "")


def same_person(sheet_name, bride):
    a = norm(sheet_name)
    parts = [p for p in re.split(r"[()/]", norm(bride)) if p]
    return bool(a) and any(p in a or a in p for p in parts)


def is_blank(r):
    return not any(str(x).strip() for x in r[2:12])


def insert_rows(sh, after_row, n):
    """after_row 바로 아래에 n 줄 넣고 날짜·요일(A:B)과 체크박스(M) 를 위 줄에서 복사."""
    req = [{"insertDimension": {"range": {"sheetId": SHEET_GID, "dimension": "ROWS",
                                          "startIndex": after_row, "endIndex": after_row + n},
                                "inheritFromBefore": True}}]
    for c0, c1 in ((0, 2), (12, 13)):
        req.append({"copyPaste": {
            "source": {"sheetId": SHEET_GID, "startRowIndex": after_row - 1, "endRowIndex": after_row,
                       "startColumnIndex": c0, "endColumnIndex": c1},
            "destination": {"sheetId": SHEET_GID, "startRowIndex": after_row,
                            "endRowIndex": after_row + n, "startColumnIndex": c0, "endColumnIndex": c1},
            "pasteType": "PASTE_NORMAL"}})
    sh.spreadsheets().batchUpdate(spreadsheetId=SPREADSHEET_ID, body={"requests": req}).execute()


def paint_no_photo(sh, row_numbers):
    """신부이름(D) 칸만 연한 빨강. 칠하기만 하고 지우지는 않는다."""
    req = [{"repeatCell": {
        "range": {"sheetId": SHEET_GID, "startRowIndex": rn - 1, "endRowIndex": rn,
                  "startColumnIndex": 3, "endColumnIndex": 4},
        "cell": {"userEnteredFormat": {"backgroundColor": NO_PHOTO_BG}},
        "fields": "userEnteredFormat.backgroundColor"}} for rn in sorted(set(row_numbers))]
    if req:
        sh.spreadsheets().batchUpdate(spreadsheetId=SPREADSHEET_ID, body={"requests": req}).execute()


def d_cells(sh, first, last):
    """D 칸의 배경색과 메모."""
    r = sh.spreadsheets().get(
        spreadsheetId=SPREADSHEET_ID, ranges=[f"{SHEET}!D{first}:D{last}"],
        fields="sheets.data.rowData.values(userEnteredFormat.backgroundColor,note)").execute()
    out = {}
    for i, row in enumerate(r["sheets"][0]["data"][0].get("rowData", [])):
        v = (row.get("values") or [{}])[0]
        out[first + i] = (v.get("userEnteredFormat", {}).get("backgroundColor"), v.get("note", ""))
    return out


def note_text(e):
    head = [NOTE_TAG]
    if e["nophoto"]:
        head.append("※ 초상권 금지 — " + ("캘린더 제목" if e["nophoto_why"] == "제목" else e["nophoto_why"]))
    return "\n".join(head + ([e["request"]] if e["request"] else []))


def write_notes(sh, notes):
    req = [{"repeatCell": {
        "range": {"sheetId": SHEET_GID, "startRowIndex": rn - 1, "endRowIndex": rn,
                  "startColumnIndex": 3, "endColumnIndex": 4},
        "cell": {"note": t}, "fields": "note"}} for rn, t in notes]
    for i in range(0, len(req), 200):
        sh.spreadsheets().batchUpdate(spreadsheetId=SPREADSHEET_ID,
                                      body={"requests": req[i:i + 200]}).execute()


def is_painted(bg):
    return bool(bg) and abs(bg.get("red", 0) - 0.957) < 0.02 and abs(bg.get("green", 0) - 0.8) < 0.02 \
        and abs(bg.get("blue", 0) - 0.8) < 0.02


def paint_pass(sh, rows, events, since, dry=False):
    """since 이후 시트에 있는 신부 중 초상권 금지인데 아직 안 칠한 칸을 칠한다."""
    rows_in = [(rn, r) for rn, r in rows if r[0] >= str(since) and r[3].strip()
               and re.match(r"\d{4}-\d{2}-\d{2}", r[0])]
    if not rows_in:
        return []
    cells = d_cells(sh, rows_in[0][0], rows_in[-1][0])
    todo, lines, notes, skipped = [], [], [], []
    for rn, r in rows_in:
        m = [e for e in events if e["date"] == r[0] and same_person(r[3], e["bride"])]
        if not m:
            continue
        e = m[0]
        bg, old = cells.get(rn, (None, ""))
        if e["nophoto"] and not is_painted(bg):
            todo.append(rn)
            lines.append(f"  {r[0]} {r[3]}(행 {rn}) — {e['nophoto_why']}")
        if e["request"] or e["nophoto"]:
            new = note_text(e)
            if old and not old.startswith(NOTE_TAG):
                skipped.append(f"  {r[0]} {r[3]}(행 {rn}) — 사람이 단 메모가 있어 그대로 둠")
            elif old != new:
                notes.append((rn, new))
    if not dry:
        if todo:
            paint_no_photo(sh, todo)
        if notes:
            write_notes(sh, notes)
    lines.append(f"요청사항 메모: {len(notes)}건 달거나 고침" + (" (미리보기)" if dry else ""))
    return lines + skipped


def assign_editors(sh, rows, monday, dry=False):
    """monday 주의 빈 편집자(K) 칸을 전부 채운다. 매번 비율보다 가장 모자란 사람에게."""
    days = {str(monday + dt.timedelta(days=i)) for i in range(7)}
    week = [(rn, r) for rn, r in rows if r[0] in days and r[3].strip()]
    W = sum(EDIT_RATIO.values())
    who = lambda k: next((n for n in EDIT_RATIO if norm(k).startswith(n)), None)
    have = {n: sum(1 for _, r in week if who(r[10]) == n) for n in EDIT_RATIO}
    cnt = dict(have)
    blank = [rn for rn, r in week if not r[10].strip()]
    by = dict(week)
    # 1) 몇 개씩 줄지: 매번 비율보다 가장 모자란 사람
    order = []
    for _ in blank:
        tot = sum(cnt.values()) + 1
        n = max(EDIT_RATIO, key=lambda n: (tot * EDIT_RATIO[n] / W - cnt[n], EDIT_RATIO[n]))
        cnt[n] += 1
        order.append(n)
    # 2) 어느 칸을 줄지: 선호 업체가 있는 사람은 그 업체 칸에서 고르게 먼저 고른다
    free, picks = list(blank), []
    for n, cal_label in EDIT_PREFER.items():
        k = order.count(n)
        pool = [rn for rn in free if by[rn][2] == cal_label]
        pool = [pool[int(i * len(pool) / k)] for i in range(min(k, len(pool)))] if k else []
        if k > len(pool):  # 그 업체 칸이 모자라면 다른 업체 칸에서
            pool += [rn for rn in free if rn not in pool][:k - len(pool)]
        for rn in pool:
            free.remove(rn)
            picks.append((rn, n))
        order = [x for x in order if x != n]
    picks += list(zip(free, order))
    picks.sort()
    if picks and not dry:
        sh.spreadsheets().values().batchUpdate(spreadsheetId=SPREADSHEET_ID, body={
            "valueInputOption": "RAW",
            "data": [{"range": f"{SHEET}!K{rn}", "values": [[n]]} for rn, n in picks]}).execute()
    lines = [f"편집 배정 {monday}~{monday + dt.timedelta(days=6)}: 빈칸 {len(blank)} 다 채움 → "
             + ", ".join(f"{n} {have[n]}→{cnt[n]}" for n in EDIT_RATIO) + (" (미리보기)" if dry else "")]
    lines += [f"  {by[rn][0]} {by[rn][3]}(행 {rn}, 촬영 {by[rn][6]}) → {n}" for rn, n in picks]
    return lines


# ---------- 실행 ----------

def run(dry=False, today=None):
    today = today or dt.date.today()
    yesterday = today - dt.timedelta(days=1)
    sh, cal = services()
    rows = read_sheet(sh)
    filled_dates = [r[0] for _, r in rows if r[3].strip() and re.match(r"\d{4}-\d{2}-\d{2}", r[0])]
    last = max(d for d in filled_dates if d <= str(yesterday))
    start = max(dt.date.fromisoformat(last) + dt.timedelta(days=1), today - dt.timedelta(days=35))
    check_from = start - dt.timedelta(days=CHECK_DAYS)
    report = [f"[영상시트] {today} 실행 — 채울 기간 {start} ~ {yesterday}"]

    events = fetch(cal, check_from, yesterday)
    by_date = defaultdict(list)
    for e in events:
        by_date[e["date"]].append(e)

    # 1) 직전 기간 점검 — 고치지 않고 알리기만
    changes = []
    d = check_from
    while d < start:
        ds = str(d)
        sheet_rows = [(rn, r) for rn, r in rows if r[0] == ds and r[3].strip()]
        cal_rows = by_date.get(ds, [])
        for rn, r in sheet_rows:
            m = [e for e in cal_rows if same_person(r[3], e["bride"])]
            if not m:
                changes.append(f"  {ds} {r[3]}(행 {rn}) — 캘린더에 (D) 본식으로 없음 (취소·변경?)")
            elif m[0]["d"] and norm(m[0]["d"]) not in norm(r[6]):
                changes.append(f"  {ds} {r[3]}(행 {rn}) — 영상작가 시트 '{r[6]}' → 캘린더 '{m[0]['d']}'")
        for e in cal_rows:
            if not any(same_person(r[3], e["bride"]) for _, r in sheet_rows):
                changes.append(f"  {ds} {e['bride']} ({e['cal']}, {e['d']}) — 캘린더에만 있음")
        d += dt.timedelta(days=1)
    report.append(f"직전 {CHECK_DAYS}일 점검: " + ("바뀐 것 없음" if not changes else f"{len(changes)}건 (시트는 안 고침)"))
    report += changes

    # 2) 새로 채우기
    writes, notes, added = [], [], 0
    for ds in sorted(k for k in by_date if k >= str(start)):
        todo = [e for e in by_date[ds]
                if not any(same_person(r[3], e["bride"]) for _, r in rows if r[0] == ds)]
        if not todo:
            continue
        free = [rn for rn, r in rows if r[0] == ds and is_blank(r)]
        if len(free) < len(todo):
            need = len(todo) - len(free)
            last_rn = max((rn for rn, r in rows if r[0] == ds), default=None)
            if last_rn is None:
                report.append(f"  ! {ds} 날짜 줄이 시트에 없어 {len(todo)}건을 못 넣음")
                continue
            if not dry:
                insert_rows(sh, last_rn, need)
                rows = read_sheet(sh)
                free = [rn for rn, r in rows if r[0] == ds and is_blank(r)]
            report.append(f"  {ds} 빈 줄이 모자라 {need}줄 추가")
        for rn, e in zip(free, todo):
            writes.append({"range": f"{SHEET}!C{rn}:I{rn}",
                           "values": [[e["cal"], e["bride"], e["phone"], e["email"], e["d"], "ㅇ", "ㅇ"]]})
            if e["d"] in STAFF:
                writes.append({"range": f"{SHEET}!K{rn}", "values": [[e["d"]]]})
            added += 1
            if e["note"]:
                notes.append(f"  {ds} {e['bride']} — 번호 메모: {e['note']}")
            if not e["email"]:
                notes.append(f"  {ds} {e['bride']} — 메일 없음")
    if writes and not dry:
        sh.spreadsheets().values().batchUpdate(
            spreadsheetId=SPREADSHEET_ID,
            body={"valueInputOption": "RAW", "data": writes}).execute()
    report.append(f"새로 채움: {added}건" + (" (미리보기, 안 씀)" if dry else ""))

    # 3) 초상권 금지 신부이름 빨강 — 새로 채운 줄 + 직전 점검 기간
    painted = paint_pass(sh, read_sheet(sh) if writes and not dry else rows, events, check_from, dry)
    report.append("초상권 금지 칠함 · 요청사항 메모:")
    report += painted

    # 4) 편집 배정 — 이번에 새로 채운 주 중 일요일까지 끝난 주
    rows = read_sheet(sh) if not dry else rows
    mondays = sorted({dt.date.fromisoformat(e["date"]) - dt.timedelta(days=dt.date.fromisoformat(e["date"]).weekday())
                      for ds in by_date if ds >= str(start) for e in by_date[ds]})
    for mon in mondays:
        if mon + dt.timedelta(days=6) <= yesterday:
            report += assign_editors(sh, rows, mon, dry)
    if notes:
        report.append("확인 필요:")
        report += notes
    return "\n".join(report), added, len(changes)


def notify(msg):
    subprocess.run(["osascript", "-e", f'display notification "{msg}" with title "영상시트"'],
                   check=False)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["auth", "run", "paint", "editors"])
    p.add_argument("--dry", action="store_true")
    p.add_argument("--since", help="paint: 이 날짜부터 칠하기 (YYYY-MM-DD)")
    a = p.parse_args()
    if a.cmd == "editors":  # 한 주 편집 배정: editors --since 그 주 월요일
        sh, _ = services()
        d = dt.date.fromisoformat(a.since)
        print("\n".join(assign_editors(sh, read_sheet(sh), d - dt.timedelta(days=d.weekday()), a.dry)))
        return
    if a.cmd == "paint":  # 지난 줄 한꺼번에 칠하기
        sh, cal = services()
        since = dt.date.fromisoformat(a.since)
        lines = paint_pass(sh, read_sheet(sh), fetch(cal, since, dt.date.today()), since, a.dry)
        print("\n".join(lines))
        return
    if a.cmd == "auth":
        services()
        print("승인 완료")
        return
    os.makedirs(LOG_DIR, exist_ok=True)
    try:
        text, added, changed = run(dry=a.dry)
    except Exception as e:  # 실패도 로그와 알림으로 남긴다
        text, added, changed = f"[영상시트] 실패: {e!r}", -1, 0
    print(text)
    with open(os.path.join(LOG_DIR, f"{dt.date.today()}.log"), "a") as f:
        f.write(text + "\n\n")
    if not a.dry:
        notify("실패 — 로그 확인" if added < 0 else f"{added}건 채움 · 점검 {changed}건")


if __name__ == "__main__":
    sys.exit(main())
