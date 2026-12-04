"""라운지 명단 검증: 민트색 행 vs 캘린더 예약서 (앨범x·데이터형·앨범1권·DVD단독·해외·연락 메모)"""
import os, sys, re, json
sys.path.insert(0, '/Users/craw/afm-2th-weekday/video-sheet')
import videosheet as V
S = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'private', 'lounge') + '/'
IDS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'private', 'ids.json')))
D1, D2 = sys.argv[1], sys.argv[2]   # 2026-11-07 2026-11-09
mint = [m for m in json.load(open(S + 'mint.json')) if D1 <= m['date'] < D2]
_, cal = V.services()
evs = []
for cid in ('schedulemanager05@gmail.com', 'orbiart01@gmail.com', 'psk1397@gmail.com'):
    for e in cal.events().list(calendarId=cid, singleEvents=True, maxResults=250, timeMin=D1 + 'T00:00:00+09:00',
                               timeMax=D2 + 'T00:00:00+09:00').execute().get('items', []):
        t = e.get('summary', '')
        if re.match(r'\s*(예약|장소|날짜)?(변경|취소)', t) or not re.search(r'\.(마웨|오르비)\.', t): continue
        evs.append(dict(t=t, b=V.html_text(e.get('description', '') or ''), d=e['start'].get('date') or e['start'].get('dateTime', '')[:10]))
ALB = re.compile(r'앨범\s*x|앨범\s*X|앨범\s*제외|앨범\s*미포함|앨범\s*없|데이터\s*형|데이터형|앨범\s*1\s*권|1권|원본만|해외|미국|캐나다|호주|일본 거주|외국')
res = []
for m in mint:
    e = [x for x in evs if x['d'] == m['date'] and m['bride'] in x['t']] or [x for x in evs if x['d'] == m['date'] and m['bride'] in x['b']]
    if not e:
        res.append(dict(m, flags=['캘린더 일정 못 찾음'])); continue
    e = e[0]; t, b = e['t'], e['b']
    flags = []
    if not re.search(r'\((M|m|S)\)|\(m\)', t): flags.append('스냅 없음(DVD 단독?)')
    for src, txt in (('제목', t), ('예약서', b)):
        for mm in ALB.finditer(txt):
            ctx = txt[max(0, mm.start() - 15):mm.end() + 15].replace('\n', ' ')
            if '미니앨범' in ctx and '제외' in ctx and src == '예약서' and not re.search(r'(?<!미니)앨범\s*제외', ctx): ctx = '(미니앨범만 제외) ' + ctx
            flags.append(f'{src}: …{ctx}…')
    prod = re.search(r'(프리미엄|베이직|심플)', (re.search(r'촬영 종류[^\n]*:\s*([^\n]*)', b) or [None, ''])[1] or b)
    contact = [l.strip() for l in b.split('\n') + t.split('/') if re.search(r'연락\s*(X|x|금지|말|하지)|에게\s*연락|께\s*연락|으로\s*연락', l)]
    res.append(dict(m, title=t, prod=prod.group(1) if prod else '', flags=flags, contact=contact[:2]))
json.dump(res, open(S + 'lounge_check.json', 'w'), ensure_ascii=False, indent=1)
for r in res:
    print(('⚠ ' if r['flags'] else '  ') + f"{r['row']} {r['co'][:2]} {r['bride']} 시트앨범:{r['album']} 상품:{r.get('prod','')}", r['flags'][:3], r.get('contact') or '')
