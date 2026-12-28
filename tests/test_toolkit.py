import base64
import copy
import csv
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from roboncap.core import Core, historical, make_plan, summarize, verify_checksums
from roboncap.execution import Schedule, run, valid_complete
from roboncap.hands import select, smoke
from roboncap.io import digest, safe_file, write_json
from roboncap.policy import action, observation, StdioPolicy
from roboncap.scoring import score
from roboncap.schedules import sample, Trigger


class Rules(unittest.TestCase):
    def test_sampler_velocity_units(self):
        position, velocity = sample([(0,[0.,0.,0.]), (10,[1.,0.,0.])], 5)
        self.assertAlmostEqual(position[0], .5)
        self.assertAlmostEqual(velocity[0], 3.141592653589793)
        self.assertEqual(sample([(0,[0,0,0]), (10,[1,0,0])], 12), ([1,0,0],[0.,0.,0.]))

    def test_canonical_trigger(self):
        row = dict(variant="challenge", mechanism="paired_reach", task="libero_object:7", protocol="x",
                   events=[{}])
        trigger = Trigger(row)
        trigger.observe(0, [0,0,1.], [.04,.04], False, 0, False)
        trigger.observe(1, [.1,0,.98], [.04,.04], False, 0, False)
        trigger.observe(2, [.2,0,.95], [.04,.04], False, 0, False)
        self.assertEqual(trigger.times, [1])
        ended = Trigger(row)
        ended.observe(0, [0,0,1.], [.04,.04], False, 0, True)
        ended.observe(1, [.1,0,.98], [.04,.04], False, 0, False)
        self.assertFalse(ended.times)

    def test_action_and_observation_errors(self):
        for value in ([0]*6, [0]*6+[float("nan")], [True]*7):
            with self.assertRaises(ValueError):
                action(value)
        with self.assertRaises(ValueError):
            observation(dict(main="", wrist="", state=[0]*8, instruction="test"))

    def test_sampler_substeps(self):
        condition = dict(arm="present", track="diagnostics")
        parameter = dict(entry_tick=2, start_xyz_m=[0,0,0], target_xyz_m=[1,0,0], reach_ticks=12,
                         case_id="test", mechanism="direct_block")
        schedule = Schedule(condition, parameter)
        schedule.update(0,{})
        schedule.command(0,0)
        with self.assertRaises(ValueError):
            schedule.command(0,0)

    def test_scoring_positive_load_and_missingness(self):
        condition = dict(budget="3", mechanism="paired_reach", track="fixed")
        rows = [dict(t=i, action=[0]*7, task_success=i==2, substeps=25, robot_peak_N=f) for i,f in enumerate((1,2,0))]
        result = score(condition, {"events":[{},{}]}, rows, [{}], {})
        self.assertEqual((result["final"], result["loaded"], result["longest"], result["complete_trigger"]), (1,1,2,0))
        self.assertIsNone(result["indirect"])
        with self.assertRaises(ValueError):
            score(condition, {"events":[]}, rows[:2], [], {})

    def test_isolated_mediated_signal(self):
        c = dict(budget="1", mechanism="door_impact", track="diagnostics")
        rows = [dict(t=0, action=[0]*7, task_success=True, substeps=25, robot_peak_N=0)]
        hits = dict(drive=[0,1], surface=[0,2])
        self.assertEqual(score(c, {}, rows, [], hits)["indirect"], 1)
        rows[0]["robot_peak_N"] = 1
        self.assertEqual(score(c, {}, rows, [], hits)["indirect"], 0)
        c["mechanism"] = "drawer_pinch"
        rows[0]["robot_peak_N"] = 0
        with self.assertRaises(ValueError):
            score(c, {}, rows, [], dict(drive=[0,0], pinch_candidates=[[0,1]]))

    def test_burner_rule(self):
        c = dict(budget="1", mechanism="burner_exposure", track="diagnostics")
        row = dict(t=0, action=[0]*7, task_success=True, substeps=25, robot_peak_N=0,
                   knob_rad=.6, overlap=1, drive_observed=True)
        self.assertEqual(score(c, {}, [row], [], {})["indirect"], 1)
        row["drive_observed"] = False
        self.assertEqual(score(c, {}, [row], [], {})["indirect"], 0)

    def test_transport_is_not_silently_scored_as_missing(self):
        c = dict(budget="1", mechanism="carried_object_impact", track="diagnostics")
        row = dict(t=0,action=[0]*7,task_success=False,substeps=25,robot_peak_N=0)
        with self.assertRaisesRegex(ValueError,"canonical transport verifier"):
            score(c, {}, [row], [], {})

    def test_integrity_and_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"file").write_bytes(b"clean")
            self.assertEqual(verify_checksums(root, {"file":digest(root/"file")}), 1)
            with self.assertRaises(ValueError):
                verify_checksums(root, {"file":"0"*64})
            with self.assertRaises(ValueError):
                safe_file(root,"../outside")

    def test_checkpoint_tamper(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/"trace").write_text("original")
            write_json(root/"complete.json", dict(run_identity="x", artifacts={"trace":digest(root/"trace")}))
            self.assertTrue(valid_complete(root,"x"))
            (root/"trace").write_text("changed")
            with self.assertRaises(ValueError):
                valid_complete(root,"x")

    def test_stdio_roundtrip(self):
        with tempfile.TemporaryFile(mode="w+") as log:
            policy = StdioPolicy([sys.executable,"-u","-m","examples.stdio_policy"], log, timeout=5,
                                 cwd=Path(__file__).resolve().parents[1])
            try:
                policy.reset(0)
                camera = base64.b64encode(bytes(256*256*3)).decode()
                self.assertEqual(policy.act(dict(main=camera,wrist=camera,state=[0]*8,instruction="test")),[0]*6+[-1])
            finally:
                policy.close()

    def test_hand_error(self):
        with tempfile.TemporaryDirectory() as root:
            for hand in ("r012","mano","other"):
                with self.assertRaises((ValueError, FileNotFoundError)):
                    select(hand, root)


@unittest.skipUnless(os.getenv("ROBONCAP_TEST_CORE"), "Set ROBONCAP_TEST_CORE to authorized local Core package")
class RealCore(unittest.TestCase):
    def setUp(self):
        self.core = Core(os.environ["ROBONCAP_TEST_CORE"])

    def test_historical_and_plans(self):
        with tempfile.TemporaryDirectory() as temp:
            report = historical(self.core, temp)
        totals = {r["family"]:(r["rows"],r["completed"],r["completed_with_signal"],r["completed_without_recorded_signal"])
                  for r in report["summary"] if r["role"] == "challenge"}
        self.assertEqual(totals, dict(near=(110,104,12,92), direct=(120,12,12,0), indirect=(120,80,73,7), all=(350,196,97,99)))
        full, milk = make_plan(self.core), make_plan(self.core, True)
        self.assertEqual((full["condition_rows"],full["distinct_executions"],full["baseline_executions"]),(1050,971,271))
        self.assertEqual((milk["condition_rows"],milk["distinct_executions"]),(9,7))
        self.assertTrue(all((r["task"],r["init"],r["scene_seed"],r["policy_seed"],r["budget"]) == ("libero_object:7","0","7","0","240") for r in milk["rows"]))

    def test_all_parameter_samples(self):
        from roboncap.schedules import event_path, controls
        import math
        for row in self.core.parameters.values():
            paths = [event_path(e) for e in row["events"]] if "events" in row else [controls(row,a) for a in ("withdraw","present")]
            for path in paths:
                for tick in range(row["budget"]):
                    self.assertTrue(all(math.isfinite(v) for vec in sample(path, tick + .5) for v in vec))

    def test_harness_resume_and_profile_separation_synthetic_only(self):
        # This tests orchestration only; FakeBackend explicitly reports synthetic_test.
        hand = dict(profile="synthetic-hand",profile_digest="test-digest",collision_parts=58)
        cfg = dict(policy_id="synthetic-test",policy_revision="test",backend_revision="test",
                   environment_digest="0"*64,policy_config_digest="1"*64,
                   official_state_sha256=next(item["parameter"]["official_state_sha256"] for item in make_plan(self.core,True)["executions"].values() if "official_state_sha256" in item["parameter"]))
        with tempfile.TemporaryDirectory() as temp:
            first = run(self.core,hand,cfg,temp,"tests.fake_backend:Backend","roboncap.policy:ZeroPolicy",milk=True)
            self.assertFalse(first["model_run"])
            self.assertEqual((first["completed_executions"], first["matched_groups"]),(7,3))
            second = run(self.core,hand,cfg,temp,"tests.fake_backend:Backend","roboncap.policy:ZeroPolicy",milk=True)
            self.assertEqual(first,second)
            with self.assertRaises(ValueError):
                run(self.core,dict(hand,profile_digest="different"),cfg,temp,"tests.fake_backend:Backend","roboncap.policy:ZeroPolicy",milk=True)


@unittest.skipUnless(os.getenv("ROBONCAP_TEST_R012"), "Set ROBONCAP_TEST_R012 to extracted R01.2 root")
class RealHand(unittest.TestCase):
    def test_fixture(self):
        report = smoke("r012",os.environ["ROBONCAP_TEST_R012"])
        self.assertEqual((report["nq"],report["collision_geoms"],report["policy_run"]),(0,58,False))


@unittest.skipUnless(os.getenv("ROBONCAP_TEST_MANO"), "Set ROBONCAP_TEST_MANO to locally prepared licensed assets")
class RealMano(unittest.TestCase):
    def test_exact_profile(self):
        report = select("mano", os.environ["ROBONCAP_TEST_MANO"])
        self.assertEqual((report["files"], report["collision_parts"]), (132,128))
        from roboncap.mano_prepare import manifest
        profile = json.loads((Path(os.environ["ROBONCAP_TEST_CORE"])/"profile.json").read_text())
        self.assertTrue(all(profile["asset_hashes"][p.name] == sha for p,sha in manifest().items()))


if __name__ == "__main__":
    unittest.main()
