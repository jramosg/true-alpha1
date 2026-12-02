"""Reproduce the whole DFA alpha1 study with one command:

    python3 -B research/dfa/run_all.py

Writes results/*.txt, results/artifacts_tuning.json, vectors/*.json and
runs tests/test_dfa.py. Fixed seeds everywhere; ~45 min on 10 cores
(study_ectopic.py and study_lowhr.py are the long ones: tuning + two
held-out stages each; study_softgap.py takes ~2 min).
"""
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STEPS = ["study_estimator.py", "study_artifacts.py",
         "study_ectopic.py", "study_lowhr.py",
         "study_transitional.py", "study_softgap.py",
         "study_softgap2.py", "study_f32.py",
         "make_vectors.py", os.path.join("tests", "test_dfa.py")]


def main():
    t0 = time.time()
    for s in STEPS:
        t = time.time()
        print(f"\n===== {s}", flush=True)
        r = subprocess.run([sys.executable, "-B", os.path.join(HERE, s)],
                           cwd=HERE)
        if r.returncode:
            print(f"step {s} failed ({r.returncode})")
            sys.exit(r.returncode)
        print(f"===== {s}: {time.time() - t:.0f} s", flush=True)
    print(f"\nall steps done in {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
