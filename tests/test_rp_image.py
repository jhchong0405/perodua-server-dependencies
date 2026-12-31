import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
REPOSITORY = "perodua-deploy.novutal.com/rp-service"
APP_FILES = ("beside.yml", "beside.conf.template", "bootstrap.sql")
DOCKERFILE = "FROM python:3.12-alpine AS base\nFROM base AS refresh\nFROM base AS application\n"
ADAPTER = "integrations/iss_oracle_adapter/iss_oracle_adapter"
DATASETS = """import hashlib


class RpCatalog:
    def __init__(self, link):
        self.link = link

    def sha256(self, name):
        return hashlib.sha256(f"SELECT {name}@{self.link}".encode()).hexdigest()
"""
NAMES = [f"rp_pos_demand_{kind}{channel}" for kind in ("", "centre_") for channel in ("norm", "stkmon", "camp")]
QUERIES = "RP_ORACLE_QUERIES=" + ",".join(f"{name}:" + hashlib.sha256(f"SELECT {name}@A_LINK".encode()).hexdigest() for name in NAMES) + "\n"
FAKE_DOCKER = r'''#!/usr/bin/env python3
import hashlib, json, os, sys
args = sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
manifest = lambda tag: "manifest of " + tag
if args[:2] == ["buildx", "build"]:
    context = args[-1]
    assert os.path.isdir(context), context
    sys.exit(1 if os.environ.get("FAKE_FAIL") == "build" else 0)
if args[:1] == ["push"]:
    if os.environ.get("FAKE_FAIL") == "push":
        sys.exit("unauthorized: authentication required")
    print("tag: digest: sha256:" + hashlib.sha256(manifest(args[1]).encode()).hexdigest() + " size: 1")
elif args[:4] == ["buildx", "imagetools", "inspect", "--raw"]:
    print(manifest(args[4]) + (" of another build" if os.environ.get("FAKE_FAIL") == "digest" else ""), end="")
elif args[:1] not in (["info"], ["run"]):
    sys.exit(f"fake docker: {args}")
'''


@unittest.skipUnless(shutil.which("git") and shutil.which("shasum"), "needs git and shasum (the Mac)")
class ImageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.kit = self.tmp / "kit"
        self.kit.mkdir()
        shutil.copy(SCRIPTS / "rp-image.sh", self.kit)
        shutil.copytree(SCRIPTS / "rp-service", self.kit / "rp-service", ignore=shutil.ignore_patterns("__pycache__"))
        self.log = self.tmp / "log"
        fakes = self.tmp / "bin"
        fakes.mkdir()
        (fakes / "docker").write_text(FAKE_DOCKER)
        (fakes / "docker").chmod(0o755)
        self.env = dict(os.environ, PATH=f"{fakes}:{os.environ['PATH']}", TMPDIR=str(self.tmp), FAKE_LOG=str(self.log), GIT_CONFIG_GLOBAL="/dev/null",
                        GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
        self.origin, self.repo = self.tmp / "origin", self.tmp / "app"
        self.git(self.tmp, "init", "-q", "-b", "master", str(self.origin))
        (self.origin / "rp").mkdir()
        for name in APP_FILES:
            shutil.copy(self.kit / "rp-service" / name, self.origin / "rp" / name)
        (self.origin / "rp" / "Dockerfile").write_text(DOCKERFILE)
        (self.origin / "rp" / "Dockerfile.dockerignore").write_text("**\n")
        (self.origin / "rp" / "migrations").mkdir()
        (self.origin / "rp" / "migrations" / "001_first.sql").write_text("SELECT 1;\n")
        (self.origin / ADAPTER).mkdir(parents=True)
        (self.origin / ADAPTER / "__init__.py").write_text("raise SystemExit('the package needs its own libraries')\n")
        (self.origin / ADAPTER / "db_config.py").write_text('DEFAULT_DB_LINK_EBS = "A_LINK"\n')
        (self.origin / ADAPTER / "rp_datasets.py").write_text(DATASETS)
        self.first = self.commit("first")
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.repo))

    def git(self, folder, *args):
        return subprocess.run(["git", "-C", str(folder), *args], env=self.env, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, message):
        self.git(self.origin, "add", "-A", "-f")
        self.git(self.origin, "commit", "-q", "--allow-empty", "-m", message)
        return self.git(self.origin, "rev-parse", "HEAD")

    def run_script(self, *args, fail=""):
        self.log.unlink(missing_ok=True)
        return subprocess.run(["bash", str(self.kit / "rp-image.sh"), *args, "--repo", str(self.repo)], env=dict(self.env, FAKE_FAIL=fail),
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)

    def ok(self, *args):
        result = self.run_script(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def refused(self, *args, **options):
        result = self.run_script(*args, **options)
        self.assertEqual(result.returncode, 1, result.stdout)
        return result.stderr

    def calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def digest(self, tag):
        return f"{tag}@sha256:" + hashlib.sha256(f"manifest of {tag}".encode()).hexdigest()

    def test_build_pushes_three_images_and_prints_the_release_file(self):
        self.commit("second")
        tag = f"{REPOSITORY}:{self.first[:12]}"
        self.assertEqual(self.ok("build", self.first),
                         f"RP_COMMIT={self.first}\nRP_SERVICE_IMAGE={self.digest(tag)}\nRP_REFRESH_IMAGE={self.digest(tag + '-refresh')}\n"
                         f"RP_DB_IMAGE={self.digest(tag + '-db')}\n{QUERIES}")
        builds = [call for call in self.calls() if call[:2] == ["buildx", "build"]]
        self.assertEqual([call[call.index("--tag") + 1] for call in builds], [tag, f"{tag}-refresh", f"{tag}-db"])
        self.assertEqual([call[call.index("--target") + 1] for call in builds if "--target" in call], ["application", "refresh"])
        for call in builds:
            self.assertEqual(call[call.index("--platform") + 1], "linux/amd64")
            self.assertIn("--provenance=false", call)
            self.assertIn(f"org.opencontainers.image.revision={self.first}", call)
        self.assertEqual([call[1] for call in self.calls() if call[0] == "push"], [tag, f"{tag}-refresh", f"{tag}-db"])

    def test_a_dry_run_builds_and_pushes_nothing(self):
        output = self.ok("build", self.first, "--dry-run")
        self.assertIn(f"{REPOSITORY}:{self.first[:12]}-refresh (rp/Dockerfile, stage refresh)", output)
        self.assertIn("Nothing was built or pushed.", output)
        self.assertEqual(self.calls(), [])

    def test_a_commit_that_is_not_on_master_is_refused(self):
        self.git(self.repo, "checkout", "-q", "-b", "other")
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "other")
        for commit in (self.git(self.repo, "rev-parse", "HEAD"), "other"):
            self.assertIn("is not on origin/master", self.refused("build", commit))
        self.assertIn("is not a commit", self.refused("build", "0" * 40))
        self.assertEqual(self.calls(), [])

    def branch(self, name, **files):
        self.git(self.origin, "checkout", "-q", "-b", name, "master")
        for file, text in files.items():
            target = self.origin / {"check": "rp/check.py", "table": "rp/migrations/002_table.sql", "attributes": ".gitattributes"}[file]
            target.write_text(text)
        commit = self.commit(name)
        self.git(self.origin, "checkout", "-q", "master")
        self.git(self.repo, "fetch", "-q", "origin")
        return commit

    def closed(self, message, *args):
        self.assertIn(message, self.refused("build", *args))
        self.assertEqual(self.calls(), [])

    def unpushed(self, branch):
        self.git(self.repo, "checkout", "-q", "--detach", f"refs/remotes/origin/{branch}")
        self.git(self.repo, "commit", "-q", "--allow-empty", "-m", "not pushed")
        return self.git(self.repo, "rev-parse", "HEAD")

    def test_a_tested_branch_without_a_migration_gives_a_release_before_its_merge(self):
        commit = self.branch("claude/tested", check="1")
        self.closed("is not on origin/master", commit)
        self.assertIn(commit, self.ok("build", commit, "--branch", "claude/tested", "--dry-run"))
        self.assertIn(f"RP_COMMIT={commit}", self.ok("build", commit, "--branch", "claude/tested"))
        self.closed("is not on origin/claude/tested", self.branch("claude/other", check="2"), "--branch", "claude/tested")
        self.closed("Cannot read origin/claude/absent", commit, "--branch", "claude/absent")
        self.assertEqual(self.run_script("build", commit, "--branch", "--force").returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_a_commit_that_is_not_pushed_is_refused_also_behind_a_tag_with_the_name_of_the_branch(self):
        self.branch("claude/tested", check="1")
        commit = self.unpushed("claude/tested")
        self.closed("is not on origin/claude/tested", commit, "--branch", "claude/tested")
        self.git(self.repo, "tag", "origin/claude/tested", commit)
        self.git(self.repo, "tag", "origin/master", commit)
        self.closed("is not on origin/claude/tested", commit, "--branch", "claude/tested")
        self.closed("is not on origin/master", commit)

    def test_a_branch_with_another_migration_waits_for_its_merge(self):
        for name, files in (("claude/table", {"table": "SELECT 2;\n"}), ("claude/bytes", {"attributes": "rp/migrations/001_first.sql text eol=crlf\n"})):
            with self.subTest(name):
                self.closed("has other migrations than origin/master", self.branch(name, **files), "--branch", name)

    def test_a_branch_behind_master_waits_for_its_merge(self):
        commit = self.branch("claude/behind", check="1")
        self.commit("second")
        self.closed("does not hold origin/master", commit, "--branch", "claude/behind")
        self.closed("does not hold origin/master", self.first, "--branch", "master")

    def test_a_commit_that_left_master_is_refused_in_a_clone_that_does_not_track_master(self):
        second = self.commit("second")
        self.git(self.repo, "fetch", "-q", "origin")
        self.git(self.repo, "config", "remote.origin.fetch", "+refs/heads/other:refs/remotes/origin/other")
        self.assertIn(second, self.ok("build", second, "--dry-run"))
        self.git(self.origin, "reset", "-q", "--hard", self.first)
        self.closed("is not on origin/master", second)

    def test_a_folder_below_the_root_of_the_clone_is_refused(self):
        commit = self.branch("claude/tested", check="1")
        self.repo = self.repo / "rp"
        self.closed("must be the root of the clone", commit, "--branch", "claude/tested")

    def test_a_new_commit_of_master_is_fetched(self):
        second = self.commit("second")
        self.assertIn(second, self.ok("build", second, "--dry-run"))

    def test_files_of_another_commit_are_refused_and_files_copies_them(self):
        with (self.origin / "rp" / "beside.yml").open("a") as file:
            file.write("x-new: true\n")
        second = self.commit("second")
        before = (self.kit / "rp-service" / "beside.yml").read_bytes()
        self.assertIn("beside.yml. Run: bash rp-image.sh files", self.refused("build", second))
        self.assertIn("change these files: beside.yml", self.ok("files", second, "--dry-run"))
        self.assertEqual((self.kit / "rp-service" / "beside.yml").read_bytes(), before)
        self.ok("files", second)
        folder = self.kit / "rp-service"
        self.assertEqual((folder / "beside.yml").read_bytes(), (self.origin / "rp" / "beside.yml").read_bytes())
        self.assertEqual((folder / "release.env").read_text(), f"RP_COMMIT={second}\nRP_SERVICE_IMAGE=\nRP_REFRESH_IMAGE=\nRP_DB_IMAGE=\n{QUERIES}")
        self.assertEqual((folder / "files.sha256").read_text(), "".join(
            f"{hashlib.sha256((folder / name).read_bytes()).hexdigest()}  {name}\n" for name in APP_FILES))
        self.assertIn("RP_SERVICE_IMAGE=", self.ok("build", second))

    def test_a_release_without_readable_queries_is_refused(self):
        (self.origin / ADAPTER / "rp_datasets.py").write_text(DATASETS.replace("def sha256", "def other"))
        second = self.commit("second")
        before = (self.kit / "rp-service" / "release.env").read_text()
        for command in ("files", "build"):
            self.assertIn(f"The demand queries of {second} cannot be read: AttributeError", self.refused(command, second))
        shutil.rmtree(self.origin / ADAPTER)
        third = self.commit("third")
        self.assertIn(f"The commit {third} has no Oracle adapter", self.refused("files", third))
        self.assertEqual((self.kit / "rp-service" / "release.env").read_text(), before)
        self.assertEqual([call for call in self.calls() if call[0] == "push"], [])

    def test_a_dockerfile_without_the_refresh_stage_is_refused(self):
        (self.origin / "rp" / "Dockerfile").write_text(DOCKERFILE.replace(" AS refresh", " AS other"))
        self.assertIn("has no stage refresh", self.refused("build", self.commit("second")))

    def test_a_failure_prints_no_release_file(self):
        for fail, message in (("build", "The build of"), ("push", "docker login perodua-deploy.novutal.com"), ("digest", "The registry gives")):
            with self.subTest(fail=fail):
                result = self.run_script("build", self.first, fail=fail)
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertIn(message, result.stderr)


if __name__ == "__main__":
    unittest.main()
