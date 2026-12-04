import base64
from fastapi import HTTPException
from test_business import client, login, another_farmer, expert_login
from app import main
from app.core import settings

PHOTO='data:image/png;base64,'+'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jR3sAAAAASUVORK5CYII='
OBS='测试视觉观察：下部叶片发黄，叶脉仍绿，未见明显虫体。'

def prepare(c,h,name='流程地块'):
    land=c.post('/api/records/lands',headers=h,json={'title':name,'data':{'crop':'番茄','latitude':30.27,'longitude':120.15}}).json()
    growth=c.post('/api/records/growth',headers=h,json={'title':name+'批次','data':{'plot_id':land['id'],'plot':name,'crop':'番茄','sow_date':'2026-08-01','stage':'开花结果期','note':'观察下部叶片'}}).json()
    assert 'id' in growth
    env=c.post('/api/records/environment',headers=h,json={'title':name+'测量','data':{'plot_id':land['id'],'plot':name,'temperature':26,'humidity':68,'soil':45,'source':'人工记录'}})
    assert env.status_code==200
    return land,growth,env.json()

def enable(monkeypatch,captured,fail_weather=False):
    monkeypatch.setattr(settings,'qwen_api_key','test-placeholder')
    async def weather(**kwargs):
        if fail_weather: raise HTTPException(502,'测试天气服务不可用')
        return {'source':'测试天气','latitude':kwargs['latitude'],'longitude':kwargs['longitude'],'current':{'temperature_2m':25},'cached':False}
    async def observe(image,question,crop):
        assert image==PHOTO
        return OBS
    async def model(state):
        captured.append(state)
        return {'answer':'测试模型：先现场巡检并记录叶片范围。','review':'待人工确认','steps':['读取地块','查看照片','等待人工确认']}
    monkeypatch.setattr(main,'weather',weather)
    monkeypatch.setattr(main,'vision_observe',observe)
    monkeypatch.setattr(main.workflow,'ainvoke',model)

def analyze(c,h,land,growth):
    return c.post('/api/ai/analyze',headers=h,json={'kind':'diagnosis','question':'叶片发黄如何检查？','plot_id':land['id'],'growth_id':growth['id'],'image':PHOTO})

def test_complete_plot_flow(client,monkeypatch):
    h=login(client);land,growth,env=prepare(client,h);captured=[];enable(monkeypatch,captured)
    r=analyze(client,h,land,growth);assert r.status_code==200
    job=r.json();assert job['status']=='待专家确认' and job['result']['photo_id']
    assert 'answer' not in job['result'] and 'observation' not in job['result']
    cid = job['id']
    path = f"/api/expert/reviews/{cid}"
    expert = expert_login(client)
    assert client.get('/api/expert/auth/me',headers=expert).json()['role']=='expert'
    assert client.get('/api/files',headers=expert).status_code==403
    assert client.get('/api/expert/reviews',headers=h).status_code==403
    assert client.post('/api/auth/login',json={'username':'reviewer','password':'review-pass-123'}).status_code==403
    queued = next(item for item in client.get('/api/expert/reviews',headers=expert).json() if item['id']==cid)
    assert {r['id'] for r in queued['result']['records']}=={growth['id'],env['id']}
    assert captured[0]['crop']=='番茄' and captured[0]['image']==PHOTO
    assert captured[0]['observation']==OBS and queued['result']['observation']==OBS
    assert queued['result']['weather']['latitude']==30.27
    assert client.get(path+'/photo',headers=expert).content==base64.b64decode(PHOTO.split(',')[1])
    other=another_farmer(client)
    outside=expert_login(client,'outside','其他乡镇')
    approval={'decision':'approve','comment':'请现场核对叶背和根区。'}
    assert client.get('/api/expert/reviews',headers=outside).json()==[]
    assert client.get(path+'/photo',headers=outside).status_code==404
    assert client.post(path,headers=outside,json=approval).status_code==404
    assert client.get(f"/api/plots/{land['id']}/flow",headers=other).status_code==404
    assert client.get(f"/api/files/{job['result']['photo_id']}",headers=other).status_code==404
    assert client.post(f"/api/ai/jobs/{job['id']}/confirm",headers=other,json={}).status_code==404
    assert client.post(f"/api/ai/jobs/{cid}/confirm",headers=h,json={}).status_code==409
    assert client.post(path,headers=h,json=approval).status_code==403
    assert client.post(path,headers=expert,json={**approval,'comment':'   '}).status_code==422
    assert client.post(path,headers=expert,json=approval).status_code==200
    assert client.post(path,headers=expert,json=approval).status_code==409
    assert client.get('/api/expert/reviews',headers=expert).json()==[]
    read_path=f'/api/ai/jobs/{cid}'
    assert client.get(read_path,headers=other).status_code==404
    returned=client.get(read_path,headers=h).json()
    assert returned['status']=='专家已确认' and returned['result']['answer']==queued['result']['answer']
    assert returned['result']['expert_review']['comment']==approval['comment']
    assert any(item['key']==f'ai-{cid}' and item['status']=='专家已确认' for item in client.get('/api/notifications',headers=h).json())
    confirmed=client.post(f"/api/ai/jobs/{job['id']}/confirm",headers=h,json={'title':'叶片现场巡检','assignee':'张师傅','date':'2026-10-02','note':'检查叶背和根区'});assert confirmed.status_code==200
    assert client.post(f"/api/ai/jobs/{job['id']}/confirm",headers=h,json={}).status_code==409
    flow=client.get(f"/api/plots/{land['id']}/flow",headers=h).json();task=flow['tasks'][0]
    assert task['data']['ai_job_id']==job['id'] and task['data']['growth_id']==growth['id'] and task['data']['assignee']=='张师傅'
    body={'title':task['title'],'status':'已完成','version':task['version'],'data':{**task['data'],'note':''}}
    assert client.put(f"/api/records/tasks/{task['id']}",headers=h,json=body).status_code==422
    body['data']['note']='检查后未发现虫体，清理排水沟，三天后复查。'
    assert client.put(f"/api/records/tasks/{task['id']}",headers=h,json=body).status_code==200
    assert client.put(f"/api/records/tasks/{task['id']}",headers=h,json=body).status_code==409
    assert client.get(f"/api/plots/{land['id']}/flow",headers=h).json()['tasks'][0]['status']=='已完成'
    assert client.delete(f"/api/records/lands/{land['id']}",headers=h).status_code==409
    assert client.delete(f"/api/records/growth/{growth['id']}",headers=h).status_code==409

def test_plot_mismatch_and_rejection(client,monkeypatch):
    h=login(client);a,g,_=prepare(client,h,'地块甲');b,bg,_=prepare(client,h,'地块乙');captured=[];enable(monkeypatch,captured)
    assert analyze(client,h,a,bg).status_code==422
    r=analyze(client,h,a,g).json()
    assert client.post(f"/api/ai/jobs/{r['id']}/reject",headers=h,json={}).status_code==409
    expert=expert_login(client)
    queued=client.get('/api/expert/reviews',headers=expert).json()[0]
    assert all(x['data']['plot_id']==a['id'] for x in queued['result']['records'])
    rejected=client.post(f"/api/expert/reviews/{r['id']}",headers=expert,json={'decision':'reject','comment':'请补充清晰的叶背照片。'})
    assert rejected.status_code==200
    returned=client.get(f"/api/ai/jobs/{r['id']}",headers=h).json()
    assert returned['status']=='专家已驳回' and 'answer' not in returned['result']
    assert returned['result']['expert_review']['comment']=='请补充清晰的叶背照片。'
    assert client.post(f"/api/ai/jobs/{r['id']}/confirm",headers=h,json={}).status_code==409
    assert client.get(f"/api/plots/{a['id']}/flow",headers=h).json()['tasks']==[]
    assert client.post('/api/records/tasks',headers=h,json={'title':'伪造','data':{'type':'巡检','ai_job_id':r['id']}}).status_code==422

def test_weather_failure_preserved_and_invalid_image(client,monkeypatch):
    h=login(client);land,g,_=prepare(client,h);captured=[];enable(monkeypatch,captured,True)
    r=analyze(client,h,land,g);assert r.status_code==200
    assert client.get('/api/expert/reviews',headers=expert_login(client)).json()[0]['result']['weather']['unavailable'] is True
    assert client.post('/api/ai/analyze',headers=h,json={'kind':'diagnosis','question':'检查叶片','plot_id':land['id'],'growth_id':g['id'],'image':'data:image/png;base64,aGVsbG8='}).status_code==422

def test_photo_diagnosis_without_plot(client,monkeypatch):
    # AI 助手页的照片诊断可以不关联地块：先视觉观察，再用观察结果检索知识库
    h=login(client);captured=[];enable(monkeypatch,captured)
    r=client.post('/api/ai/analyze',headers=h,json={'kind':'diagnosis','question':'叶片发黄是什么原因？','crop':'番茄','image':PHOTO})
    assert r.status_code==200
    job=r.json()
    assert job['status']=='待专家确认'
    expert=expert_login(client)
    assert client.get('/api/expert/reviews',headers=expert).json()[0]['result']['observation']==OBS
    assert captured[0]['observation']==OBS and captured[0]['image']==PHOTO
    assert client.post(f"/api/expert/reviews/{job['id']}",headers=expert,json={'decision':'approve','comment':'先补充田间观察记录。'}).status_code==200
    assert client.post(f"/api/ai/jobs/{job['id']}/confirm",headers=h,json={}).status_code==409
    assert client.post('/api/ai/analyze',headers=h,json={'kind':'diagnosis','question':'没有照片'}).status_code==422

def test_photo_diagnosis_enters_review_with_or_without_plot():
    from app.ai import needs_review
    assert needs_review({'kind':'diagnosis','context':[]})=='review'
    assert needs_review({'kind':'diagnosis','context':[{'selected_land':{'id':1}}]})=='review'
    assert needs_review({'kind':'chat','context':[]})=='done'
