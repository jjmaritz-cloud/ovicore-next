import unittest
from fastapi import FastAPI, Header, HTTPException
from types import SimpleNamespace
from test_feed_silo_network import NetworkTest, TestClient
from app.feed_catalog.shed_inventory import ShedFeedCapacity,ShedFeedObservation,make_shed_feed_router

class ShedInventoryTest(unittest.TestCase):
    def setUp(self):
        self.fixture=NetworkTest();self.fixture.setUp();self.engine=self.fixture.engine
        ShedFeedCapacity.__table__.create(self.engine);ShedFeedObservation.__table__.create(self.engine)
        def db():
            with self.fixture.Session() as session: yield session
        def user(x_test_user:str=Header(default='admin')):
            if x_test_user=='none': raise HTTPException(401,'Unauthenticated')
            return SimpleNamespace(id=2 if x_test_user=='farm' else 1,company_id=2 if x_test_user=='other' else 1,is_global_admin=False,is_company_admin=x_test_user in ('admin','other'))
        app=FastAPI();app.include_router(make_shed_feed_router(db,user));self.client=TestClient(app);self.base='/api/feed-operations/shed-inventory';self.q='?company_id=1&farm_id=1'
    def tearDown(self): self.fixture.tearDown()
    def test_workflow(self):
        self.assertIsNone(self.client.get(self.base+self.q).json()['sheds'][0]['latest'])
        cap=self.base+'/1/capacity'+self.q;stock=self.base+'/1/stock'+self.q
        self.assertEqual(self.client.post(stock,json={'kind':'opening','stock_t':0}).status_code,409)
        self.assertEqual(self.client.put(cap,json={'capacity_t':24}).status_code,200)
        self.assertEqual(self.client.post(stock,json={'kind':'opening','stock_t':25}).status_code,422)
        self.assertEqual(self.client.post(stock,json={'kind':'opening','stock_t':0},headers={'x-test-user':'farm'}).status_code,201)
        self.assertEqual(self.client.post(stock,json={'kind':'opening','stock_t':1}).status_code,409)
        self.assertEqual(self.client.post(stock,json={'kind':'stocktake','stock_t':10}).status_code,201)
        self.assertEqual(self.client.put(cap,json={'capacity_t':9}).status_code,422)
        rows=self.client.get(self.base+'/1/history'+self.q).json();self.assertEqual([r['stock_t'] for r in rows],[10,0])
    def test_scope(self):
        self.assertEqual(self.client.get(self.base+self.q,headers={'x-test-user':'other'}).status_code,403)
        self.assertEqual(self.client.get(self.base+'?company_id=1&farm_id=2',headers={'x-test-user':'farm'}).status_code,403)
        self.assertEqual(self.client.put(self.base+'/1/capacity'+self.q,json={'capacity_t':24},headers={'x-test-user':'farm'}).status_code,403)
        self.assertEqual(self.client.put(self.base+'/3/capacity'+self.q,json={'capacity_t':24}).status_code,404)
        self.assertEqual(self.client.get(self.base+self.q,headers={'x-test-user':'none'}).status_code,401)
