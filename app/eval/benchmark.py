import json
import subprocess
import time
import requests

API_BASE = "http://127.0.0.1:8000"
REPO_ID = "tiangolo__fastapi"  # Replace with an indexed repo_id from /repos

TEST_CASES = [
    {"question": "How is the main application class initialized?", "expected_file": "applications.py"},
    {"question": "Where are HTTP exceptions defined and handled?", "expected_file": "exceptions.py"},
    {"question": "How does dependency injection resolve sub-dependencies?", "expected_file": "dependencies/utils.py"},
]


def get_vram_used_mb() -> float:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True,
        ).strip()
        return float(out.splitlines()[0])
    except Exception:
        return 0.0


def run_benchmark():
    results = []
    for case in TEST_CASES:
        q = case["question"]
        expected = case["expected_file"]

        # 1. Cold run (no cache)
        t0 = time.perf_counter()
        ttft = None
        citations = []
        with requests.post(
            f"{API_BASE}/query/stream",
            json={"repo_id": REPO_ID, "question": q, "top_k": 3, "use_cache": False},
            stream=True,
        ) as resp:
            for line in resp.iter_lines(decode_unicode=True):
                if not line:
                    continue
                ev = json.loads(line)
                if ev["type"] == "meta":
                    citations = ev["citations"]
                elif ev["type"] == "token" and ttft is None:
                    ttft = time.perf_counter() - t0
        total_cold = time.perf_counter() - t0

        # 2. Warm run (SQLite cache)
        t_cache_start = time.perf_counter()
        requests.post(
            f"{API_BASE}/query",
            json={"repo_id": REPO_ID, "question": q, "top_k": 3, "use_cache": True},
        )
        total_cached = (time.perf_counter() - t_cache_start) * 1000  # ms

        hit = any(expected in c["file_path"] for c in citations)
        results.append({
            "question": q,
            "hit_at_3": hit,
            "ttft_s": round(ttft or total_cold, 2),
            "cold_total_s": round(total_cold, 2),
            "cached_ms": round(total_cached, 1),
            "vram_mb": get_vram_used_mb(),
        })

    hit_rate = sum(r["hit_at_3"] for r in results) / len(results) * 100
    avg_ttft = sum(r["ttft_s"] for r in results) / len(results)
    avg_cold = sum(r["cold_total_s"] for r in results) / len(results)
    avg_cached = sum(r["cached_ms"] for r in results) / len(results)
    peak_vram = max(r["vram_mb"] for r in results)

    print(f"Hit@3 Accuracy : {hit_rate:.1f}%")
    print(f"Avg TTFT       : {avg_ttft:.2f} s")
    print(f"Avg Cold Query : {avg_cold:.2f} s")
    print(f"Avg Cached Hit : {avg_cached:.1f} ms")
    print(f"Peak GPU VRAM  : {peak_vram:.0f} MB")


if __name__ == "__main__":
    run_benchmark()