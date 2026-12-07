from datetime import date
import unittest
from fastapi import HTTPException
import test_bmp_action_centre_stage4 as fixture
from app import models, schemas


class BroilerBMPTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.ActionCentreTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.db = self.fixture.db
        self.api = self.fixture.api
        self.api["LAYER_BMP_TYPES"]["broilers"] = (models.BroilerPlacementPlan, "Broilers", "broiler")
        self.api["BMP_MODULES"]["Broilers"] = "enable_broilers"
        for cid, fid in [(1, 11), (2, 12)]:
            self.db.get(models.Company, cid).enable_broilers = True
            self.db.add(models.BroilerFarm(id=fid, company_id=cid, farm_name="Broiler farm", farm_type="broiler", active=True))
            self.db.add(models.BroilerShed(id=fid, company_id=cid, farm_id=fid, shed_name="Broiler shed", shed_type="Broiler", active=True, floor_area_m2=100))
            self.db.add(models.BroilerPlacementPlan(id=fid, company_id=cid, farm_id=fid, shed_id=fid, cycle_code=f"B-{fid}", status="Placed", placement_date=date(2026,11,21), hatch_date=date(2026,11,21)))
        self.db.add(models.UserFarmAccess(user_id=2, farm_id=11))
        self.db.add(models.BMPVersion(id=11, company_id=1, family_key="broiler", version=1, production_type="Broilers", name="Broiler BMP", status="Approved", tasks=[dict(title="Feed check", category="nutrition", age_day=7)], created_by="Admin"))
        self.db.commit()

    def assign(self, user=None, version=11):
        return self.api["layer_bmp_assign"]("broilers", 11, 1, schemas.LayerBMPAssignmentIn(version_id=version, expected_version_id=None, reason="Test assignment"), user or self.fixture.admin, self.db)

    def test_assign_and_complete(self):
        self.assign()
        centre = self.fixture.centre(self.fixture.farm)
        task = next(t for t in centre["items"] if t["kind"] == "broilers")
        self.assertEqual(task["flock_code"], "B-11")
        self.assertEqual(task["due_date"], "2026-11-28")
        self.assertEqual(task["id"], next(t for t in self.fixture.centre(self.fixture.farm)["items"] if t["kind"] == "broilers")["id"])
        self.api["bmp_complete_layer"]("broilers", 11, 1, schemas.BMPActivityCompletionIn(activity_id=task["id"], actual_date=date(2026,11,28), confirmed=True, comments="Done"), self.fixture.farm, self.db)
        self.assertFalse(any(t["kind"] == "broilers" for t in self.fixture.centre(self.fixture.farm)["items"]))
        self.assertEqual(self.db.get(models.BroilerPlacementPlan,11).bmp_activity_state["records"][0]["status"], "completed")

    def test_scope_and_wrong_programme(self):
        with self.assertRaises(HTTPException): self.assign(self.fixture.farm)
        with self.assertRaises(HTTPException): self.assign(version=1)
        self.assign()
        self.assertFalse(any(t["kind"] == "broilers" for t in self.fixture.centre(self.fixture.glob,2)["items"]))
        with self.assertRaises(HTTPException): self.api["layer_bmp_target"] (self.db,self.fixture.other,1,"broilers",11,admin_only=False)

    def test_planned_not_activated(self):
        plan = self.db.get(models.BroilerPlacementPlan,11)
        plan.status = "Planned"; self.db.commit()
        self.assign()
        self.assertIsNone(plan.bmp_activity_state)
        self.assertFalse(any(t["kind"] == "broilers" for t in self.fixture.centre(self.fixture.farm)["items"]))
        plan.status = "Placed"; self.db.commit()
        self.assertTrue(any(t["kind"] == "broilers" for t in self.fixture.centre(self.fixture.farm)["items"]))
