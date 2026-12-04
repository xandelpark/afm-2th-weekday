import os, sys, re, json, copy as cp
sys.path.insert(0, '/Users/craw/afm-2th-weekday/video-sheet'); sys.path.insert(0, '/Users/craw/afm-2th-weekday/album-ship')
import videosheet as V, sheets, openpyxl
from openpyxl.styles import PatternFill
S = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'private', 'lounge') + '/'
IDS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'private', 'ids.json')))
TAB, PREV = sys.argv[1], sys.argv[2]          # 1107-1108 1031-1101
res = json.load(open(S + 'lounge_check.json'))
_, cal = V.services()
evs = []
for cid in ('schedulemanager05@gmail.com', 'orbiart01@gmail.com', 'psk1397@gmail.com'):
    d1 = min(r['date'] for r in res); d2 = max(r['date'] for r in res)
    for e in cal.events().list(calendarId=cid, singleEvents=True, maxResults=250, timeMin=d1 + 'T00:00:00+09:00', timeMax=d2 + 'T23:59:59+09:00').execute().get('items', []):
        evs.append(dict(t=e.get('summary', ''), b=V.html_text(e.get('description', '') or ''), d=e['start'].get('date') or e['start'].get('dateTime', '')[:10]))


def ph(s):
    d = re.sub(r'\D', '', s or ''); m = re.search(r'01[016789]\d{7,8}', d)
    if not m: return ''
    n = m.group(0); return f'{n[:3]}-{n[3:-4]}-{n[-4:]}'


def nxt(b, lab):
    L = [l.strip() for l in b.split('\n') if l.strip()]
    for i, l in enumerate(L):
        if l.startswith(lab):
            v = l[len(lab):].strip(' :')
            return v if v else (L[i + 1] if i + 1 < len(L) else '')
    return ''


rows = []
for r in sorted(res, key=lambda r: (r['date'], r['row'])):
    e = [x for x in evs if x['d'] == r['date'] and x['t'] == r['title']][0]; b = e['b']
    if r['co'] == '오르비':
        bp, gp = ph(nxt(b, '신부님 연락처')), ph(nxt(b, '신랑님 연락처'))
    else:
        p = re.findall(r'전화 번호\s*:\s*([^\n]*)', b); bp, gp = ph(p[0] if p else ''), ph(p[1] if len(p) > 1 else '')
    note = ''
    c = ' '.join(r.get('contact') or [])
    if '신랑' in c: note = '신부분께 연락X, 신랑분께 연락'
    elif '신부' in c: note = '신랑분께 연락X, 신부분께 연락'
    rows.append(dict(co='오르비' if r['co'] == '오르비' else '마리안웨딩', d=r['date'][2:].replace('-', ''), bride=r['bride'], bp=bp, groom=r['groom'], gp=gp,
                     note=note, alb=r['album'], place=r['place'].strip()))
for x in rows:
    assert x['bp'] and x['gp'], x
vals = [[f'{i} ', x['co'], x['d'], x['bride'], x['bp'], x['groom'], x['gp'], x['note'], '', x['alb'], x['place']] for i, x in enumerate(rows, 1)]

cfg = sheets.load_config(); svc = sheets.service(cfg); L = IDS['lounge']
meta = svc.spreadsheets().get(spreadsheetId=L).execute()
ids = {s['properties']['title']: s['properties']['sheetId'] for s in meta['sheets']}
assert TAB not in ids, 'tab exists'
r = svc.spreadsheets().batchUpdate(spreadsheetId=L, body={'requests': [{'duplicateSheet': {'sourceSheetId': ids[PREV], 'insertSheetIndex': 0, 'newSheetName': TAB}}]}).execute()
gid = r['replies'][0]['duplicateSheet']['properties']['sheetId']
svc.spreadsheets().values().clear(spreadsheetId=L, range=f"'{TAB}'!A2:K200").execute()
WHITE = {'red': 1, 'green': 1, 'blue': 1}; PUR = {'red': 0xE2 / 255, 'green': 0xD1 / 255, 'blue': 0xF4 / 255}
reqs = [{'repeatCell': {'range': {'sheetId': gid, 'startRowIndex': 1, 'endRowIndex': 200, 'startColumnIndex': 0, 'endColumnIndex': 11},
                        'cell': {'userEnteredFormat': {'backgroundColor': WHITE}}, 'fields': 'userEnteredFormat.backgroundColor'}}]
for i, x in enumerate(rows, 1):
    if x['co'] == '오르비':
        reqs.append({'repeatCell': {'range': {'sheetId': gid, 'startRowIndex': i, 'endRowIndex': i + 1, 'startColumnIndex': 0, 'endColumnIndex': 11},
                                    'cell': {'userEnteredFormat': {'backgroundColor': PUR}}, 'fields': 'userEnteredFormat.backgroundColor'}})
svc.spreadsheets().batchUpdate(spreadsheetId=L, body={'requests': reqs}).execute()
svc.spreadsheets().values().update(spreadsheetId=L, range=f"'{TAB}'!A2", valueInputOption='RAW', body={'values': vals}).execute()

wb = openpyxl.load_workbook(f'/Users/craw/Downloads/라운지명단_{PREV}.xlsx'); ws = wb.active
tmpl = [cp.copy(c._style) for c in ws[2]]
ws.delete_rows(2, ws.max_row)
for i, v in enumerate(vals, 2):
    for j, val in enumerate(v, 1):
        c = ws.cell(i, j, int(val) if j == 1 else (val or None)); c._style = cp.copy(tmpl[j - 1])
        if v[1] == '오르비': c.fill = PatternFill('solid', fgColor='E2D1F4')
wb.save(f'/Users/craw/Downloads/라운지명단_{TAB}.xlsx')
print(len(vals), sum(1 for x in rows if x['co'] == '오르비'))
for v in vals: print(v)
