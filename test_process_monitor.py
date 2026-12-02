import json
import os
from pathlib import Path
import shutil
import subprocess
import unittest

import coding_agent
import process_monitor as pm


class FakeClock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def rows(**cpu):
    return {pid: {"name": name, "ppid": 1, "cpu_seconds": seconds, "memory_bytes": 2 ** 20 * pid,
                  "threads": 2, "started": started}
            for pid, (name, seconds, started) in cpu.items()}


class SamplerTests(unittest.TestCase):
    def test_first_sample_has_unknown_cpu_then_share_of_whole_computer(self):
        clock, data = FakeClock(), {}
        sampler = pm.ProcessSampler(lambda: data["rows"], clock, cores=4)
        data["rows"] = {10: {"name": "app.exe", "ppid": 1, "cpu_seconds": 5.0, "memory_bytes": 100, "threads": 3, "started": 1}}
        first = sampler.sample()
        self.assertFalse(first["measured"])
        self.assertIsNone(first["processes"][0]["cpu"])
        clock.now += 2
        data["rows"] = {10: {**data["rows"][10], "cpu_seconds": 7.0}}
        second = sampler.sample()
        self.assertTrue(second["measured"])
        self.assertEqual(second["processes"][0]["cpu"], 25.0)  # 2 s of CPU over 2 s on 4 cores
        json.dumps(second, allow_nan=False)

    def test_reused_process_id_or_missing_times_stay_unknown(self):
        clock, data = FakeClock(), {}
        sampler = pm.ProcessSampler(lambda: data["rows"], clock, cores=1)
        data["rows"] = {7: {"name": "a", "ppid": 0, "cpu_seconds": 1.0, "memory_bytes": 1, "threads": 1, "started": 1},
                        8: {"name": "b", "ppid": 0, "cpu_seconds": None, "memory_bytes": None, "threads": None, "started": None}}
        sampler.sample()
        clock.now += 1
        data["rows"] = {7: {**data["rows"][7], "started": 2, "cpu_seconds": 3.0}, 8: data["rows"][8]}
        cpu = {row["pid"]: row["cpu"] for row in sampler.sample()["processes"]}
        self.assertEqual(cpu, {7: None, 8: None})

    def test_reads_this_computer_without_private_details(self):
        snapshot = pm.ProcessSampler().sample()
        mine = [row for row in snapshot["processes"] if row["pid"] == os.getpid()]
        self.assertEqual(len(mine), 1)
        self.assertEqual(set(mine[0]), {"pid", "ppid", "name", "cpu", "memory_bytes", "threads"})
        self.assertNotIn("/", mine[0]["name"])
        self.assertNotIn("\\", mine[0]["name"])


class SummaryTests(unittest.TestCase):
    snapshot = {"processes": [
        {"pid": 1, "ppid": 0, "name": "chrome.exe", "cpu": 3.0, "memory_bytes": 300 * 2 ** 20, "threads": 10},
        {"pid": 2, "ppid": 1, "name": "Chrome.exe", "cpu": 1.5, "memory_bytes": 200 * 2 ** 20, "threads": 5},
        {"pid": 3, "ppid": 0, "name": "ollama.exe", "cpu": 40.0, "memory_bytes": 3 * 2 ** 30, "threads": 30},
        {"pid": 4, "ppid": 0, "name": "idle", "cpu": None, "memory_bytes": None, "threads": None}]}

    def test_groups_one_app_regardless_of_case_and_exe(self):
        groups = {g["name"].lower(): g for g in pm.group_by_app(self.snapshot["processes"])}
        self.assertEqual(groups["chrome"]["count"], 2)
        self.assertEqual(groups["chrome"]["cpu"], 4.5)
        self.assertEqual(groups["chrome"]["memory_bytes"], 500 * 2 ** 20)
        self.assertIsNone(groups["idle"]["cpu"])

    def test_top_apps_sorts_filters_and_validates(self):
        self.assertEqual([g["name"] for g in pm.top_apps(self.snapshot, "cpu", 2)], ["ollama", "chrome"])
        self.assertEqual([g["name"] for g in pm.top_apps(self.snapshot, "memory", 5, "CHROME")], ["chrome"])
        self.assertEqual([g["name"] for g in pm.top_apps(self.snapshot, "memory", 5, "3")], ["ollama"])
        for bad in ({"by": "disk"}, {"limit": 0}, {"limit": 51}, {"limit": True}):
            with self.assertRaises(ValueError):
                pm.top_apps(self.snapshot, **{"by": "memory", "limit": 5, **bad})

    def test_describe_is_short_plain_text(self):
        text = pm.describe(self.snapshot, "memory", 2)
        self.assertIn("4 processes running", text)
        self.assertIn("ollama | 1 | 40.0 | 3.0 GB", text)
        self.assertIn("chrome | 2 | 4.5 | 500 MB", text)
        self.assertIn("No matching apps.", pm.describe(self.snapshot, "memory", 2, "blender"))


class PsTests(unittest.TestCase):
    def test_parses_mac_ps_output_with_spaces_in_names(self):
        output = ("    1     0  1234   0:01.50 Thu Nov 26 06:18:15 2026 /sbin/launchd\n"
                  "   99     1  2048 1-02:03:04.50 Thu Nov 26 06:18:15 2026 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n"
                  "garbage\n")
        result = pm._read_ps(lambda: output)
        self.assertEqual(result[1]["name"], "launchd")
        self.assertEqual(result[99]["name"], "Google Chrome")
        self.assertEqual(result[99]["cpu_seconds"], 93784.5)
        self.assertEqual(result[1]["memory_bytes"], 1234 * 1024)
        self.assertIsNone(pm._ps_seconds("soon"))


class DeveloperToolTests(unittest.TestCase):
    def test_tool_is_read_only_and_offered_while_planning(self):
        names = [tool["function"]["name"] for tool in coding_agent._tools(planning=True)]
        self.assertIn("list_processes", names)
        text = coding_agent._execute_tool(None, "list_processes", {"sort_by": "cpu", "limit": 3}, None, None, None)
        self.assertIn("processes running", text)
        with self.assertRaises(ValueError):
            coding_agent._execute_tool(None, "list_processes", {"name": "x" * 97}, None, None, None)


@unittest.skipUnless(shutil.which("node"), "Node is needed only for the frontend test")
class TreemapTests(unittest.TestCase):
    def test_tiles_fill_the_map_without_overlap(self):
        script = (Path(__file__).parent / "webui" / "static" / "processes.js").read_text(encoding="utf-8")
        program = ("const document={readyState:'complete',getElementById(){return {addEventListener(){}}},addEventListener(){}};"
                   "const window={addEventListener(){}};" + script + r"""
const items=[50,30,10,5,3,1,1].map((value,i)=>({name:'a'+i,value}));
const tiles=window.processesui.squarify(items,0,0,400,300,[]);
const area=tiles.reduce((s,t)=>s+t.w*t.h,0);
if (tiles.length!==7 || Math.abs(area-120000)>1) throw new Error('area '+area);
for (const a of tiles) for (const b of tiles) if (a!==b && a.x<b.x+b.w-0.01 && b.x<a.x+a.w-0.01 && a.y<b.y+b.h-0.01 && b.y<a.y+a.h-0.01) throw new Error('overlap');
if (!/^rgb\(/.test(window.processesui.heat(12))) throw new Error('colour');
""")
        subprocess.run(["node", "-e", program], check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
