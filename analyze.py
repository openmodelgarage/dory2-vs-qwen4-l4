"""analyze.py: every number in the report, computed from the verified local backups (backups/g2/*) + mirrored attempts.jsonl."""
import json,glob,re,csv,os,datetime as d,statistics as st
from pathlib import Path
SPOT=27.54/3600; M=Path('vm/mirror/g2'); A=[json.loads(l) for l in open(M/'attempts.jsonl',encoding='utf8')]; I={json.loads(l)['run_id']:json.loads(l) for l in open(M/'integrity.jsonl')}
GPU={}
def gpu(rid):
    if rid not in GPU:
        off=I[rid]['offset']; GPU[rid]=sorted((d.datetime.strptime(r[0].strip()[:19],'%Y/%m/%d %H:%M:%S').replace(tzinfo=d.timezone.utc).timestamp()+off,int(r[1]),float(r[2]),float(r[3])) for f in glob.glob(f'backups/g2/{rid}/remote/logs/g2gpu_*.csv') for r in csv.reader(open(f)) if len(r)>=4 and r[1].strip().isdigit())
    return GPU[rid]
sp=lambda X: round(sum(int(t) for _,t in X)/sum(float(m) for m,_ in X)*1000,1) if X else None
rows=[]
for a in A:
    b=f"backups/g2/{a['run_id']}"
    if not os.path.exists(b+'/VERIFIED'): print('not home yet',a['run_id']); continue
    u=[x for x in gpu(a['run_id']) if a['t0']<=x[0]<=a['t1']]
    R=[json.loads(l) for l in open(b+'/run/proxy_logs/requests.jsonl',encoding='utf8')]; lab=f"{a['config']}-{a['ticket']}-a{a['attempt']}"
    sids=[]; [sids.append(r['sid']) for r in R if r['label']==lab and r['sid'] not in sids]; sid=sids[-1]; ok=[r for r in R if r['sid']==sid and r.get('status')==200]
    lg=sorted(glob.glob(b+f"/remote/logs/server_{a['config']}_*.log"),key=os.path.getmtime); s=''.join(open(f,errors='replace').read() for f in lg[-1:])
    P=re.findall(r'prompt eval time =\s*([\d.]+) ms /\s*(\d+) tokens',s); E=re.findall(r'(?<!prompt )eval time =\s*([\d.]+) ms /\s*(\d+) tokens',s)
    same=[x for x in A if x['run_id']==a['run_id']]; reused=a['server'].get('reused'); n0=same[0]['requests'] if (a['attempt']==2 and reused) else 0
    P,E=P[n0:n0+a['requests']],E[n0:n0+a['requests']]; loops=re.findall(r"'dory2.num_loops' = \S+ I (\d)",s)
    eng=None
    if a['config']=='qwen4':
        off=I[a['run_id']]['offset']; ex=[r for f in glob.glob(b+'/remote/logs/engram_*.csv') for r in csv.DictReader(open(f))]; w=[r for r in ex if a['t0']-5<=int(r['epoch'])+off<=a['t1']+5]
        if w: eng=dict(start=int(w[0]['engram_cached_mib']),end=int(w[-1]['engram_cached_mib']),disk=int(w[-1]['disk_read_mib'])-int(w[0]['disk_read_mib']),faults=int(w[-1]['major_faults'])-int(w[0]['major_faults']),rss=max(int(r['rss_mib']) for r in w))
    rows.append(dict(cfg=a['config'],t=a['ticket'],n=a['attempt'],passed=a['passed'],cat=a['failure_category'],hid=a['hidden'],reg=len(a['regressions']),out=a['output_tokens'],prompt=a['input_tokens'],unc=a['input_tokens']-a['cached_tokens'],req=a['requests'],tools=a['tool_calls'],badjson=a['tool_calls_bad_json'],inv=a['agent_tool_status']['invalid'],terr=a['agent_tool_status']['error'],wall=a['wall_time_s'],model_s=a['model_time_s'],load=a['server'].get('load_s'),dec=sp(E),pp=sp(P),maxp=a['max_prompt_tokens'],vram=max([x[1] for x in u] or [0]),util=round(st.mean([x[2] for x in u])) if u else None,gpu_s=round(a['stage_end']-a['stage_start'],1),factor=a.get('rate_factor',1),rs_real=a['gpu_rs'],rs_spot=round((a['stage_end']-a['stage_start'])*SPOT,2),loops=loops[-1] if loops else None,eng=eng,lines=a['lines_changed'],run=a['run_id'],unfinished=a['unfinished_replies'],kind=a['kind'],nE=len(E)))
json.dump(rows,open('g2/analysis.json','w'),indent=1)
if __name__=='__main__':
    for r in rows: print(r['cfg'],r['t'],r['n'],'PASS' if r['passed'] else r['cat'],r['hid'],'reg',r['reg'],'out',r['out'],'req',r['req'],'tools',r['tools'],r['badjson'],r['inv'],r['terr'],'wall',r['wall'],'dec',r['dec'],'pp',r['pp'],'maxp',r['maxp'],'vram',r['vram'],'load',r['load'],'spotRs',r['rs_spot'],'L',r['loops'],r['nE']==r['req'],r['eng'] or '')
    print(); 
    for c in ('qwen4','doryq8_k1','doryq8_k4','doryq8_k2'):
        X=[r for r in rows if r['cfg']==c]; 
        if not X: continue
        T={}; [T.setdefault(r['t'],[]).append(r) for r in X]; sol=[t for t,v in T.items() if v[-1]['passed']]
        print(c,'solved',len(sol),'/',len(T),'first',sum(v[0]['passed'] for v in T.values()),'wall min',round(sum(r['wall'] for r in X)/60,1),'out',sum(r['out'] for r in X),'spot Rs',round(sum(r['rs_spot'] for r in X),2),'per solved',round(sum(r['rs_spot'] for r in X)/max(1,len(sol)),2),'successful attempts only',round(sum(r['rs_spot'] for r in X if r['passed'])/max(1,len(sol)),2),'tools',sum(r['tools'] for r in X),'bad',sum(r['badjson']+r['inv'] for r in X))
