"""Compare installed route & interaction logic with the review patches, offline.

Runs all four fixed cases on both baseline and candidate staged copies:
  - 1285 end-loop checkpoint & replan (with rules_check route verification)
  - 5513 far-start two-stage approach & handoff guard
  - 482 quest-only HUD selection (target=482 / neighbor / 0) & menu verdicts
  - 1319 shop doorway control route (regression guard)
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[1]
DEFAULT_PATCHES = ROOT / "wowhelper_dev" / "codex_r8"


def run_tests(stage, variant, include_482=True, skip_482_bash=False):
    env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", NAVMENU_NO_POS_READ="1",
               WOWF_ROUTE_REPLAY_SOURCE=str(stage), WOWF_ROUTE_REPLAY_EXPECT=variant)
    subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "-s", "--tb=short", "-p",
                    "no:cacheprovider", str(TESTS / "test_route_case_replay.py")],
                   cwd=ROOT, env=env, check=True)
    if include_482:
        env_482 = dict(env, PYTHONPATH=str(stage) + os.pathsep + str(ROOT / "wowhelper"))
        cmd = [sys.executable, "-B", "-m", "pytest", "-q", "--tb=short", "-p",
               "no:cacheprovider", str(TESTS / "test_r8_quest_click.py")]
        if skip_482_bash:
            cmd.extend(["-k", "not test_quest_click_verdict_and_keep"])
        subprocess.run(cmd, cwd=ROOT, env=env_482, check=True)


def stage_sources(folder, installed, patches, variant):
    stage = folder / "wowhelper"
    stage.mkdir(parents=True)
    for name in ("navmenu.py", "navdrive.py", "routecorners.py"):
        if name != "routecorners.py" or (installed / name).exists():
            shutil.copyfile(installed / name, stage / name)
    env = dict(os.environ, GIT_CEILING_DIRECTORIES=str(folder.parent))
    included = ["--include=wowhelper/" + name for name in ("navmenu.py", "navdrive.py", "routecorners.py")]
    for patch in patches:
        git = ["git", "apply", *included]
        # A reviewed patch may already be installed. Reconstruct both sides
        # from this checkout; fail if neither its old nor its new hunks match.
        desired = ["--reverse"] if variant == "baseline" else []
        other = [] if desired else ["--reverse"]

        def can_apply(options):
            return subprocess.run([*git, "--check", *options, str(patch)], cwd=folder, env=env,
                                  capture_output=True).returncode == 0

        if can_apply(desired):
            subprocess.run([*git, *desired, str(patch)], cwd=folder, env=env, check=True)
        elif not can_apply(other):
            raise SystemExit("Patch does not match this checkout in either direction: " + str(patch))
    return stage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--route-patch", type=Path, default=DEFAULT_PATCHES / "walk/routecorners.patch")
    parser.add_argument("--mesh-patch", type=Path, default=DEFAULT_PATCHES / "mesh/mesh_approach.patch")
    parser.add_argument("--no-482", action="store_true", help="skip 482 quest-only replay tests")
    parser.add_argument("--skip-482-bash", action="store_true",
                        help="run only Python 482 menu checks (skip Git Bash HUD subtest)")
    args = parser.parse_args()
    patches = [args.route_patch.resolve(), args.mesh_patch.resolve()]
    for patch in patches:
        if not patch.is_file():
            parser.error("missing review patch: " + str(patch))
    with tempfile.TemporaryDirectory(prefix="wowf_route_replay_") as temp:
        for variant in ("baseline", "candidate"):
            stage = stage_sources(Path(temp) / variant, ROOT / "wowhelper", patches, variant)
            print("=== " + variant.capitalize() + " (temporary source copy) ===", flush=True)
            run_tests(stage, variant, include_482=not args.no_482, skip_482_bash=args.skip_482_bash)
    cases = "1285, 5513, 1319" if args.no_482 else ("1285, 5513, 482 (menu), 1319" if args.skip_482_bash
                                                     else "1285, 5513, 482 (HUD+menu), 1319")
    print("OK: baseline and candidate passed all fixed cases (%s)." % cases, flush=True)


if __name__ == "__main__":
    main()
