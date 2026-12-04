# 영상(D) 실장 주별 배정 계획 — 박상훈(2026-12-04) 기준
# 사용: fetch.py 로 raw.json(마웨·오르비 + 전 팀 캘린더) 만든 뒤 실행 → plan.json
# 규칙: D미정만, 토요일 1건 위주, 마웨·오르비 먼저, 지역 T1(수원·평택·천안 등)→T2→T3, 하루 5건 미만 X, 수원·용인 16시대 예식 X(직원 몫)
import json,re,datetime,collections
d=json.load(open('raw.json')); NM=d['names']
OURS={'schedulemanager05@gmail.com':'마웨','orbiart01@gmail.com':'오르비'}
BAD=re.compile(r'\s*(예약변경|예약취소|취소|장소변경|날짜변경)')
def tm(t):
  m=re.match(r'\s*(\d{1,4})(시)?',t)
  if not m: return None
  s=m.group(1)
  if m.group(2) or len(s)<=2: h=int(s);mi=0
  else: h=int(s[:-2]);mi=int(s[-2:])
  if h>=24 or mi>=60: return None
  if h<8: h+=12
  return h+mi/60
T1='수원 망포 영통 광교 화성 동탄 병점 오산 용인 기흥 수지 평택 안성 천안'.split()
T2='성남 분당 판교 정자 안양 평촌 범계 군포 산본 의왕 과천 안산 시흥 강남 서초 양재 송파 잠실 문정 역삼 선릉 삼성 논현 청담 신사 반포 대치 강동 천호 하남 사당 동작 노량진 관악 구로 신도림 금천 가산 영등포 여의도 당산 문래 목동 강서 마곡 발산 화곡 광명'.split()
T3='서울 종로 중구 명동 을지로 시청 광화문 용산 마포 홍대 상암 신촌 서대문 은평 성북 성수 건대 광진 동대문 왕십리 중랑 노원 강북 충무로 서울역 인천 송도 계산 주안 부평 부천 김포 구리'.split()
def tier(t):
  b='.'.join(t.replace(' ','').split('.')[2:])
  for k,L in ((1,T1),(2,T2),(3,T3)):
    for w in sorted(L,key=len,reverse=True):
      if w in b: return k,w
  return 9,''
def venue(t):
  p=t.split('.')
  for seg in p[2:]:
    if re.search(r'(웨딩|컨벤션|호텔|홀|하우스|타워|보타닉|베뉴|빌라드|센터|가든|cn|CN|리버사이드|채플|아트|규수당|더|파티)',seg) and not re.search(r'\([MmSsDdIi]\)',seg): return seg
  return ''
DM=re.compile(r'\(([Dd])\)\s*미정(\([^)]*\))?')
ev=[]
cnt=collections.Counter()
for src in ('ours','others'):
  for e in d[src]:
    t=e['summary']
    if BAD.match(t): continue
    grp='ours' if e['cal'] in OURS else NM.get(e['cal'],'')[:2]
    tt=tm(t)
    if tt: cnt[(grp,e['date'])]+=1
    m=DM.search(t)
    if not m or not tt: continue
    k,w=tier(t)
    ev.append(dict(id=e['id'],cal=e['cal'],grp=grp,lab=OURS.get(e['cal'],NM.get(e['cal'],'')),date=e['date'],t=tt,title=t,tier=k,area=w,ven=venue(t),pi=bool(m.group(2) and '피' in m.group(2)) or '2부' in (m.group(2) or ''),desc=e['desc']))
busy={b['date'] for b in d['busy']}
ok=[]
for x in ev:
  if x['date']>'2027-06-30' or x['date']<'2027-01-01' or x['date'] in busy: continue
  if x['tier']==9: continue
  if '위드' in x['title'].split('.')[1] if len(x['title'].split('.'))>1 else False: x['wid']=True
  if cnt[(x['grp'],x['date'])]<5: continue
  cer=x['t']+1.5
  if x['area'] in('수원','망포','영통','광교','용인','기흥','수지') and 16<=cer<17: continue
  ok.append(x)
json.dump(ok,open('ok.json','w'),ensure_ascii=False)
wk=collections.defaultdict(list)
for x in ok:
  dt=datetime.date.fromisoformat(x['date']); x['wd']=dt.weekday()
  wk[(dt-datetime.timedelta(days=(dt.weekday()-5)%7)).isoformat()].append(x)
def score(x):
  cer=x['t']+1.5
  return (0 if x['wd']==5 else 1, 0 if x['grp']=='ours' else 1, x['tier'], 0 if 11.5<=cer<=16 else 1, abs(cer-13.5))
def gap(a,b):
  same= a['ven'] and a['ven']==b['ven']
  need=2.5 if same else (5 if ('천안' in(a['area'],b['area']) and a['area']!=b['area']) else 3.5)
  return need+(1 if a['pi'] else 0)
plan=[]
for w in sorted(wk):
  xs=sorted(wk[w],key=score)
  if not xs: continue
  a=xs[0]; pick=[a]
  if a['wd']==5:
    # 두탕: 그날 그 그룹 저녁(제목 3시 이후) D미정 3개 이상
    same=[y for y in ok if y['date']==a['date']]
    eve=[y for y in same if y['t']>=15 and y['grp']==a['grp']]
    if len(eve)>=3:
      cands=[y for y in same if y['id']!=a['id'] and (y['t']-a['t']>=gap(a,y) or a['t']-y['t']>=gap(y,a))]
      cands.sort(key=lambda y:(0 if y['grp']=='ours' else 1,y['tier'],-y['t']))
      if cands: pick.append(cands[0])
  plan.append(sorted(pick,key=lambda x:x['t']))
WD='월화수목금토일'
for p in plan:
  for x in p:
    print(x['date'],WD[x['wd']],f"{int(x['t'])}:{int(round(x['t']%1*60)):02d}",x['lab'],'T%d'%x['tier'],x['area'],'|',x['title'][:75], '(두탕)' if len(p)>1 else '')
json.dump(plan,open('plan.json','w'),ensure_ascii=False)
print(len(plan),'주',sum(len(p) for p in plan),'건')
