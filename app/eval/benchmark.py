import json
import subprocess
import time
import requests

API_BASE = "http://127.0.0.1:8000"
REPO_ID = ""  # Leave empty to auto-select the first indexed repository from /repos

TEST_CASES = [
    {"question": "How is the main application initialized?", "expected_file": "main.py"},
    {"question": "How does retrieval and ranking work?", "expected_file": "hybrid.py"},
    {"question": "How are prompts and citations formatted?", "expected_file": "rag_chain.py"},
]


def get_target_repo() -> dict:
    res = requests.get(f"{API_BASE}/repos", timeout=5)
    res.raise_for_status()
    repos = res.json().get("repositories", [])
    if not repos:
        raise RuntimeError("No repositories indexed yet. Index a repo in the UI first.")

    if REPO_ID:
        for r in repos:
            if r["repo_id"] == REPO_ID:
                return r
        available = [r["repo_id"] for r in repos]
        raise ValueError(f"REPO_ID '{REPO_ID}' not found. Available: {available}")

    return repos[0]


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
    repo = get_target_repo()
    target_repo_id = repo["repo_id"]
    print(f"Benchmarking repo: {target_repo_id} (commit {repo['commit_sha']})\n")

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
            json={"repo_id": target_repo_id, "question": q, "top_k": 3, "use_cache": False},
            stream=True,
            timeout=600,
        ) as resp:
            if resp.status_code != 200:
                raise RuntimeError(f"/query/stream failed ({resp.status_code}): {resp.text}")

            for line in resp.iter_lines(decode_unicode=True):
                if not line:
                    continue
                ev = json.loads(line)
                ev_type = ev.get("type")
                if ev_type == "meta":
                    citations = ev.get("citations", [])
                elif ev_type == "token" and ttft is None:
                    ttft = time.perf_counter() - t0
                elif ev_type == "error":
                    raise RuntimeError(f"Stream error: {ev.get('detail')}")

        total_cold = time.perf_counter() - t0

        # 2. Warm run (SQLite cache)
        t_cache_start = time.perf_counter()
        warm_resp = requests.post(
            f"{API_BASE}/query",
            json={"repo_id": target_repo_id, "question": q, "top_k": 3, "use_cache": True},
            timeout=60,
        )
        if warm_resp.status_code != 200:
            raise RuntimeError(f"/query failed ({warm_resp.status_code}): {warm_resp.text}")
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