"""Standalone API tests with isolated SQLite, never connect to configured DB.
Run in a fresh process with DATABASE_URL=sqlite:// (installer sets this).
"""
import asyncio
import json
from urllib.parse import urlsplit
import unittest
from types import SimpleNamespace
from fastapi import FastAPI, HTTPException, Header
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.db import Base
from app.models import Company, BroilerFarm, BroilerShed, AppUser, UserFarmAccess
from app.feed_catalog.silos import TABLES, make_silo_router, acyclic


class Response:
    def __init__(self, status, body):
        self.status_code = status
        self.text = body.decode('utf-8')
    def json(self): return json.loads(self.text)


class TestClient:
    """Minimal in-process ASGI client; no external HTTP client dependency."""
    def __init__(self, app): self.app = app
    def close(self): pass
    def get(self, url, **kwargs): return self.request('GET', url, **kwargs)
    def post(self, url, **kwargs): return self.request('POST', url, **kwargs)
    def put(self, url, **kwargs): return self.request('PUT', url, **kwargs)
    def request(self, method, url, json=None, headers=None):
        payload = b'' if json is None else __import__('json').dumps(json).encode()
        u = urlsplit(url)
        async def run():
            messages = []
            sent = False
            async def receive():
                nonlocal sent
                if not sent:
                    sent = True
                    return {'type':'http.request','body':payload,'more_body':False}
                return {'type':'http.disconnect'}
            async def send(message): messages.append(message)
            hdr = [(b'host',b'testserver'),(b'content-type',b'application/json')]
            hdr.extend((k.lower().encode(),v.encode()) for k,v in (headers or {}).items())
            await self.app({'type':'http','asgi':{'version':'3.0','spec_version':'2.4'},'http_version':'1.1','method':method,'scheme':'http','path':u.path,'raw_path':u.path.encode(),'query_string':u.query.encode(),'root_path':'','headers':hdr,'client':('127.0.0.1',1234),'server':('testserver',80)},receive,send)
            return Response(next(m['status'] for m in messages if m['type']=='http.response.start'),b''.join(m.get('body',b'') for m in messages if m['type']=='http.response.body'))
        return asyncio.run(run())


class NetworkTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
        @event.listens_for(self.engine, 'connect')
        def fk(conn, _): conn.execute('PRAGMA foreign_keys=ON')
        Base.metadata.create_all(self.engine, tables=[Company.__table__, BroilerFarm.__table__, BroilerShed.__table__, AppUser.__table__, UserFarmAccess.__table__, *TABLES])
        self.Session = sessionmaker(bind=self.engine, autoflush=False)
        with self.Session() as db:
            db.add_all([Company(id=1,company_name='A'),Company(id=2,company_name='B')]);db.flush()
            db.add_all([BroilerFarm(id=1,company_id=1,farm_name='A1'),BroilerFarm(id=2,company_id=1,farm_name='A2'),BroilerFarm(id=3,company_id=2,farm_name='B1')]);db.flush()
            db.add_all([BroilerShed(id=i,company_id=c,farm_id=f,shed_name=f'Shed {i}',floor_area_m2=100) for i,c,f in [(1,1,1),(2,1,1),(3,1,2),(4,2,3)]]);db.flush()
            db.add(AppUser(id=2,company_id=1,email='test@example.invalid',full_name='Farm user'));db.flush()
            db.add(UserFarmAccess(user_id=2,farm_id=1));db.commit()
        def get_db():
            with self.Session() as db: yield db
        def user(x_test_user: str = Header(default='admin')):
            if x_test_user=='none': raise HTTPException(401,'Unauthenticated')
            return SimpleNamespace(id=2 if x_test_user=='farm' else 1,company_id=2 if x_test_user=='other' else 1,is_global_admin=x_test_user=='global',is_company_admin=x_test_user in ('admin','other'))
        app=FastAPI();app.include_router(make_silo_router(get_db,user));self.client=TestClient(app)
        self.base='/api/feed-operations/silos';self.q='?company_id=1&farm_id=1'
    def tearDown(self): self.client.close();self.engine.dispose()
    def body(self,code='S1',**kw):
        return dict(code=code,name=code,capacity_t=24,usable_t=22,reserve_t=2,measurement='Manual',**kw)
    def post(self,code='S1',**kw): return self.client.post(self.base+self.q,json=self.body(code,**kw))
    def add(self,code,**kw):
        r=self.post(code,**kw);self.assertEqual(r.status_code,201,r.text);return r.json()
    def edit(self,s,**kw):
        return self.client.put(f'{self.base}/{s["id"]}{self.q}',json=self.body(s['code'],revision=s['revision'],**kw))
    def test_many_to_many_and_bulk(self):
        a=self.add('S1',shed_ids=[1,2]);b=self.add('S2',shed_ids=[1]);c=self.add('BULK',target_ids=[a['id'],b['id']]);
        result=self.client.get(self.base+self.q).json();self.assertEqual(len(result['silos']),3);self.assertEqual(c['target_ids'],[a['id'],b['id']]);self.assertEqual(a['shed_ids'],[1,2]);self.assertEqual(b['shed_ids'],[1])
    def test_cycle_and_rollback(self):
        a=self.add('A');b=self.add('B',target_ids=[a['id']]);c=self.add('C',target_ids=[b['id']]);
        self.assertEqual(self.edit(a,target_ids=[c['id']]).status_code,422)
        self.assertEqual(self.edit(a,target_ids=[a['id']]).status_code,422)
        rows=self.client.get(self.base+self.q).json()['silos'];self.assertEqual(rows[0]['revision'],1);self.assertEqual(rows[0]['target_ids'],[])
    def test_scope_and_permissions(self):
        self.assertEqual(self.client.get(self.base+self.q,headers={'x-test-user':'none'}).status_code,401)
        self.assertEqual(self.client.get(self.base+self.q,headers={'x-test-user':'other'}).status_code,403)
        self.assertEqual(self.client.get(self.base+'?company_id=1&farm_id=2',headers={'x-test-user':'farm'}).status_code,403)
        self.assertEqual(self.client.get(self.base+self.q,headers={'x-test-user':'farm'}).status_code,200)
        self.assertEqual(self.client.post(self.base+self.q,json=self.body(),headers={'x-test-user':'farm'}).status_code,403)
        self.assertEqual(self.client.get(self.base+'?farm_id=1',headers={'x-test-user':'global'}).status_code,400)
        self.assertEqual(self.client.get(self.base+'?company_id=1&farm_id=3').status_code,404)
    def test_cross_farm_and_company_connections(self):
        for shed in (3,4): self.assertEqual(self.post(shed_ids=[shed]).status_code,422)
        for cid,fid,user in ((1,2,'admin'),(2,3,'global')):
            r=self.client.post(f'{self.base}?company_id={cid}&farm_id={fid}',json=self.body('OTHER'),headers={'x-test-user':user});self.assertEqual(r.status_code,201,r.text)
            self.assertEqual(self.post(target_ids=[r.json()['id']]).status_code,422)
    def test_validation_history_and_revision(self):
        s=self.add('S1');self.assertEqual(self.post('s1').status_code,409)
        self.assertEqual(self.post('S2',shed_ids=[1,1]).status_code,422)
        invalid=self.body('S3');invalid['reserve_t']=25;self.assertEqual(self.client.post(self.base+self.q,json=invalid).status_code,422)
        r=self.edit(s,shed_ids=[1],active=False);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['revision'],2)
        self.assertEqual(self.edit(s).status_code,409)
        h=self.client.get(f'{self.base}/{s["id"]}/history{self.q}').json();self.assertEqual([x['revision'] for x in h],[2,1]);self.assertEqual(h[0]['snapshot']['shed_ids'],[1]);self.assertEqual(h[1]['snapshot']['shed_ids'],[])
        self.assertEqual(self.post('S2',target_ids=[s['id']]).status_code,422)
    def test_long_graph(self):
        self.assertTrue(acyclic([(i,i+1) for i in range(2000)]));self.assertFalse(acyclic([(1,2),(2,3),(3,1)]))

if __name__=='__main__': unittest.main()
