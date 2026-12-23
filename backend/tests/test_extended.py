from test_health import c,auth
from app.extended import classify
from datetime import datetime,timezone,timedelta

def test_overlap():
    a=datetime.now(timezone.utc); b=lambda n:a+timedelta(hours=n)
    t=classify([(a,b(8),'unverified'),(a,b(6),'task'),(b(2),b(5),'client'),(b(3),b(4),'break')]); assert sum(t.values())==28800 and t['break']==3600 and t['client']==7200

def test_workflow():
    h=auth('employee'); m=auth('manager'); eid=c.get('/api/v1/me',headers=h).json()['id']
    p=dict(employee_id=eid,title='Demo task',deadline='2027-01-01',subtasks=['Review'])
    assert c.post('/api/v1/tasks',headers=h,json=p).status_code==403
    r=c.post('/api/v1/tasks',headers=m,json=p); assert r.status_code in (200, 201); rid=r.json()['id']
    assert c.patch(f'/api/v1/tasks/{rid}',headers=h,json=dict(progress=100,deliverable='Demo',completed_subtasks=['Review'])).status_code==200
    assert c.post(f'/api/v1/review/{rid}',headers=m,json=dict(approved=True,remarks='Accepted',quality=90)).status_code==200
    end=datetime.now(timezone.utc); start=end-timedelta(minutes=10)
    r=c.post('/api/v1/evidence',headers=h,json=dict(start=start.isoformat(),end=end.isoformat(),category='task',description='Demo evidence')); assert r.status_code==200
    assert c.post('/api/v1/review/'+str(r.json()['id']),headers=m,json=dict(approved=True,remarks='Accepted')).status_code==200
    assert c.post('/api/v1/portal',headers=h,json=dict(source='Workbook',action='Create record',reference='D1')).status_code in (200, 201)
    assert c.get('/api/v1/analytics',headers=h).json()[0]['completed']==1
    assert c.get('/api/v1/reports/pdf',headers=h).content.startswith(b'%PDF')
    assert c.get('/api/v1/reports/xlsx',headers=h).content.startswith(b'PK')
    assert c.options('/api/v1/auth/login',headers={'Origin':'http://127.0.0.1:5174','Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type'}).status_code==200
