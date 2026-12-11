"""Checks the plugin packaging for both agents (plugin-packaging spec): catalogs, manifests, and what goes where."""
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
import unittest

from tests.meta.support import MANIFESTS, MARKETPLACE_NAME, MARKETPLACES, PLUGIN_NAME, load, pyproject, rel, unbounded
from tests.support import PLUGIN_ROOT, REPO_ROOT


class CatalogTests(unittest.TestCase):
    def test_both_catalogs_point_at_the_plugin_folder(self):
        for path in MARKETPLACES:
            (entry,) = load(path)["plugins"]
            self.assertEqual((entry["name"], entry["source"]), (PLUGIN_NAME, f"./plugins/{PLUGIN_NAME}"), rel(path))
            self.assertTrue((REPO_ROOT / entry["source"] / "plugin.json").is_file(), rel(path))
        self.assertTrue(load(MARKETPLACES[0])["owner"]["name"])

    def test_both_catalogs_are_named_for_development(self):
        for path in MARKETPLACES:
            self.assertEqual(load(path)["name"], MARKETPLACE_NAME, rel(path))
        self.assertEqual(load(MARKETPLACES[1])["interface"]["displayName"], MARKETPLACE_NAME)

    def test_descriptions_make_no_data_claim(self):
        for path in (*MARKETPLACES, *MANIFESTS):
            text = path.read_text(encoding="utf-8").lower()
            self.assertNotRegex(text, r"stays on|never leaves|only here", rel(path))

    def test_codex_entry_has_policy_and_category(self):
        (entry,) = load(MARKETPLACES[1])["plugins"]
        self.assertIn(entry["policy"]["installation"], ("AVAILABLE", "INSTALLED_BY_DEFAULT", "NOT_AVAILABLE"))
        self.assertTrue(entry["policy"]["authentication"])
        self.assertTrue(entry["category"])


class ManifestTests(unittest.TestCase):
    def test_every_manifest_has_the_package_name_and_version(self):
        version = pyproject()["project"]["version"]
        for path in MANIFESTS:
            manifest = load(path)
            self.assertEqual((manifest["name"], manifest["version"]), (PLUGIN_NAME, version), rel(path))
            self.assertTrue(manifest["description"].strip(), rel(path))

    def test_no_other_manifest_exists(self):
        self.assertFalse((PLUGIN_ROOT / ".codex-plugin").exists(), "the plugin's plugin.json is the only Codex manifest")
        for name in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin"):
            self.assertFalse((REPO_ROOT / name).exists(), f"{name} belongs in plugins/{PLUGIN_NAME}, not the root")

    def test_validator_accepts_the_plugin(self):
        claude = shutil.which("claude")
        if claude is None:
            self.skipTest("claude is not installed")
        for target in (REPO_ROOT, PLUGIN_ROOT):
            result = subprocess.run([claude, "plugin", "validate", str(target)], capture_output=True, text=True,
                                    timeout=300, check=False, env={**os.environ, "NO_COLOR": "1"})
            self.assertEqual(result.returncode, 0, f"{target}\n{result.stdout}{result.stderr}")


CONTRIBUTOR_ONLY = ("tests", "docs", "openspec", "review", ".claude", ".githooks", "tools", "AGENTS.md", "CLAUDE.md",
                    "ruff.toml", ".pylintrc", "pyrightconfig.json", "uv.lock")


class PluginFolderTests(unittest.TestCase):
    """The plugin folder is complete on its own and holds nothing that belongs to contributors."""

    def test_plugin_holds_what_an_install_builds_from(self):
        for name in ("pyproject.toml", ".python-version", "LICENSE", "README.md", "src/dmem/__init__.py",
                     "src/dmem/cli/main.py"):
            self.assertTrue((PLUGIN_ROOT / name).is_file(), f"plugins/{PLUGIN_NAME}/{name} is missing")

    def test_license_copy_matches_the_repository_license(self):
        self.assertEqual((PLUGIN_ROOT / "LICENSE").read_bytes(), (REPO_ROOT / "LICENSE").read_bytes())

    def test_plugin_holds_no_contributor_files(self):
        for name in CONTRIBUTOR_ONLY:
            self.assertFalse((PLUGIN_ROOT / name).exists(), f"plugins/{PLUGIN_NAME}/{name} must stay at the repository root")

    def test_repository_root_holds_no_plugin_files(self):
        for name in ("skills", "src", "setup", "hooks"):
            self.assertFalse((REPO_ROOT / name).exists(), f"{name} belongs in plugins/{PLUGIN_NAME}")

    def test_root_is_a_workspace_around_the_plugin(self):
        root = pyproject(REPO_ROOT)
        self.assertEqual(root["tool"]["uv"]["workspace"]["members"], [f"plugins/{PLUGIN_NAME}"])
        self.assertNotIn("scripts", root["project"], "the command belongs to the plugin's own pyproject.toml")
        self.assertTrue((REPO_ROOT / "uv.lock").is_file())

    def test_uv_minimum_is_the_same_at_the_root_and_in_the_plugin(self):
        self.assertEqual(pyproject(REPO_ROOT)["tool"]["uv"]["required-version"],
                         pyproject()["tool"]["uv"]["required-version"])

    def test_python_pin_is_the_same_at_the_root_and_in_the_plugin(self):
        root = (REPO_ROOT / ".python-version").read_text(encoding="utf-8").strip()
        plugin = (PLUGIN_ROOT / ".python-version").read_text(encoding="utf-8").strip()
        self.assertEqual(root, plugin)

    def test_runtime_dependencies_have_both_bounds(self):
        self.assertEqual(unbounded(pyproject()["project"]["dependencies"]), [],
                         "give every runtime dependency a lower and an upper bound")

    def test_a_missing_upper_bound_is_caught(self):
        self.assertEqual(unbounded(["web-a>=1.2,<2", "web-b>=0.5", "web-c<3"]), ["web-b>=0.5", "web-c<3"])

    def test_pyright_config_points_at_the_package(self):
        config = load(REPO_ROOT / "pyrightconfig.json")
        self.assertEqual((config["venvPath"], config["venv"], config["include"]),
                         (".", ".venv", [f"plugins/{PLUGIN_NAME}/src/dmem"]))


WEB_MODULES = "starlette", "uvicorn"
PROBE = """
import sys
from dmem.cli import main
main.main(["init", "--cwd", sys.argv[1]])
for argv in (["recall", "--cwd", sys.argv[1]], ["status"]):
    main.main(argv)
try:
    main.main(["--help"])
except SystemExit:
    pass
print(sorted(m for m in sys.modules if m.split(".")[0] in ("starlette", "uvicorn")))
"""


class DependencyLoadingTests(unittest.TestCase):
    def test_other_commands_never_import_the_web_server(self):
        with tempfile.TemporaryDirectory() as home:
            env = {**os.environ, "DMEM_HOME": home}
            result = subprocess.run([sys.executable, "-c", PROBE, home], capture_output=True, text=True, env=env,
                                    check=True, timeout=120)
        self.assertEqual(result.stdout.strip().splitlines()[-1], "[]", "a command other than ui imported " + str(WEB_MODULES))


class WheelTests(unittest.TestCase):
    def test_wheel_holds_the_page_files(self):
        uv = shutil.which("uv")
        if uv is None:
            self.skipTest("uv is not installed")
        with tempfile.TemporaryDirectory() as out:
            subprocess.run([uv, "build", "--wheel", "--out-dir", out, str(PLUGIN_ROOT)], capture_output=True, check=True,
                           timeout=300)
            (wheel,) = [e for e in os.scandir(out) if e.name.endswith(".whl")]
            names = set(zipfile.ZipFile(wheel.path).namelist())
        for name in ("index.html", "app.js", "app.css"):
            self.assertIn(f"dmem/ui/static/{name}", names)
