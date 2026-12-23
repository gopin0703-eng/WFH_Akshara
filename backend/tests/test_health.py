import os,tempfile
os.environ['DATABASE_URL']='sqlite:///'+tempfile.mktemp(suffix='.db')
from app.main import app,Base,engine
from app.seed import seed
from fastapi.testclient import TestClient
Base.metadata.create_all(engine); seed(); c=TestClient(app)
def auth(role):
    r=c.post('/api/v1/auth/login',json={'email':role+'@akshara.example','password':'DemoOnly!2026'}); assert r.status_code==200; return {'Authorization':'Bearer '+r.json()['access_token']}
def test_health(): assert c.get('/health').json()['monitoring']==False
def test_auth():
    assert c.get('/api/v1/employees').status_code==401
    assert c.post('/api/v1/auth/login',json={'email':'employee@akshara.example','password':'wrong'}).status_code==401
    assert len(c.get('/api/v1/employees',headers=auth('employee')).json())==1
    assert len(c.get('/api/v1/employees',headers=auth('manager')).json())>=10
    assert len(c.get('/api/v1/employees',headers=auth('management')).json())>=53

def test_sessions():
    h=auth('employee')
    for action in ['start','break','resume','end']: assert c.post('/api/v1/sessions/'+action,headers=h).status_code==200
    assert c.post('/api/v1/sessions/end',headers=h).status_code==409
    assert c.get('/api/v1/dashboard',headers=h).json()['status']=='stopped'
def test_admin():
    p=dict(name='New Demo',email='new@example.test',password='DemoOnly!2026',department='Support')
    assert c.post('/api/v1/employees',headers=auth('employee'),json=p).status_code==403
    r=c.post('/api/v1/employees',headers=auth('admin'),json=p); assert r.status_code==201
    assert c.patch('/api/v1/employees/'+str(r.json()['id']),headers=auth('admin'),json={'active':False}).status_code==200
    assert c.post('/api/v1/auth/login',json={'email':p['email'],'password':p['password']}).status_code==401

def test_mock():
    h=auth('employee'); p=dict(source='ERP',external_id='test-1',description='Synthetic transaction')
    assert c.post('/api/v1/mock-events',headers=h,json=p).status_code==201
    assert c.post('/api/v1/mock-events',headers=h,json=p).status_code==409
    assert len(c.get('/api/v1/mock-events',headers=h).json())>=1
