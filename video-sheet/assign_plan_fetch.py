import json
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
cal=build('calendar','v3',credentials=Credentials.from_authorized_user_file('/Users/craw/afm-2th-weekday/video-sheet/token.json'))
ids=[x['id'] for x in cal.calendarList().list().execute()['items'] if 'holiday' not in x['id']]
A,B='2026-12-26T00:00:00+09:00','2027-07-01T00:00:00+09:00'
def get(cid,q=None):
  out=[];tok=None
  while True:
    kw=dict(calendarId=cid,singleEvents=True,maxResults=2500,timeMin=A,timeMax=B,pageToken=tok)
    if q: kw['q']=q
    r=cal.events().list(**kw).execute()
    out+=[dict(cal=cid,id=e['id'],summary=e.get('summary',''),date=e['start'].get('date',e['start'].get('dateTime',''))[:10],desc=(e.get('description') or '')[:2500]) for e in r.get('items',[])]
    tok=r.get('nextPageToken')
    if not tok: return out
ours=[];busy=[]
for cid in ['schedulemanager05@gmail.com','orbiart01@gmail.com']: ours+=get(cid)
for cid in ids: busy+=get(cid,'박상훈')
json.dump(dict(ours=ours,busy=busy),open('raw.json','w'),ensure_ascii=False)
print(len(ours),len(busy)); 
for b in busy: print(b['date'],b['summary'][:70])
