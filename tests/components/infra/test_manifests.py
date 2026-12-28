import json
import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]


def resources(path):
    return list(yaml.safe_load_all((ROOT / path).read_text(encoding="utf-8")))


class FirstDeploymentTests(unittest.TestCase):
    def test_api_volumes_exist_before_monitoring_is_installed(self):
        app = resources("infra/k8s/app.yaml")
        monitoring = resources("infra/monitoring/app.yaml")
        volumes = set()
        for doc in app + monitoring:
            if doc["kind"] == "PersistentVolumeClaim":
                name = doc["metadata"]["name"]
                self.assertNotIn(name, volumes)
                volumes.add(name)
            if doc["kind"] == "Deployment":
                spec = doc["spec"]["template"]["spec"]
                for volume in spec.get("volumes", []):
                    if "persistentVolumeClaim" in volume:
                        self.assertIn(
                            volume["persistentVolumeClaim"]["claimName"], volumes
                        )
        self.assertIn("llm-traces", volumes)

    def test_frontend_gets_only_the_api_url(self):
        frontend = next(
            item
            for item in resources("infra/k8s/app.yaml")
            if item["kind"] == "Deployment" and item["metadata"]["name"] == "frontend"
        )
        container = frontend["spec"]["template"]["spec"]["containers"][0]
        self.assertNotIn("envFrom", container)
        self.assertEqual([item["name"] for item in container["env"]], ["DEID_API_URL"])

    def test_dashboard_and_latency_alerts_agree(self):
        monitoring = resources("infra/monitoring/app.yaml")
        rules = yaml.safe_load(monitoring[0]["data"]["rules.yaml"])["groups"][0][
            "rules"
        ]
        dashboard = json.loads((ROOT / "infra/monitoring/dashboard.json").read_text())
        self.assertEqual(dashboard, json.loads(monitoring[1]["data"]["dashboard.json"]))
        for mode, limit in (("text", 3), ("tesseract|ppocr", 30), ("vlm|glm", 120)):
            rule = next(r for r in rules if f'mode=~"{mode}"' in r["expr"])
            self.assertTrue(rule["expr"].endswith(f"> {limit}"))
            self.assertIn("by(le,mode)", rule["expr"])


class DocumentationTests(unittest.TestCase):
    def test_relative_links_resolve(self):
        paths = [
            ROOT / "README.md",
            ROOT / "CONTRIBUTING.md",
            *ROOT.glob("docs/*.md"),
            *ROOT.glob("docs/diagrams/*.md"),
        ]
        for path in paths:
            if path.name in {"AGENTS.md", "architecture.md", "checklist.md"}:
                continue
            for link in re.findall(r"\]\(([^)#\s]+)", path.read_text(encoding="utf-8")):
                if "://" not in link:
                    with self.subTest(page=path.name, link=link):
                        self.assertTrue((path.parent / link).exists())

    def test_mermaid_blocks_match_sources(self):
        from infra.sync_diagrams import pages

        rendered = dict(pages())
        self.assertEqual(len(rendered), 9)
        for path, expected in rendered.items():
            with self.subTest(page=path.name):
                self.assertEqual(path.read_text(encoding="utf-8"), expected)
