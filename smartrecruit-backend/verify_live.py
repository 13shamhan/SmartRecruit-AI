"""Starts temporary loopback Uvicorn, tests real Ollama, writes measured evidence."""
import asyncio
import json
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import perf_counter, sleep

import httpx

from app import MODEL, app, get_ollama

ROOT = Path(__file__).resolve().parent


async def verify_connection_refused():
    # Reserve an unused loopback port without listening; do not stop user's Ollama.
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
        async with httpx.AsyncClient(base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=10) as upstream:
            app.dependency_overrides[get_ollama] = lambda: upstream
            try:
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
                    health = await client.get("/health")
                    analysis = await client.post("/analyze", json={"text": "Синтетическое резюме."})
                    assert health.status_code == analysis.status_code == 503, {
                        "health": [health.status_code, health.json()],
                        "analyze": [analysis.status_code, analysis.json()],
                    }
                    return {"health_status": health.status_code, "analyze_status": analysis.status_code,
                            "method": "real connection refused on reserved non-listening loopback port"}
            finally:
                app.dependency_overrides.clear()


def main():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 8000))  # Refuse to test another process by mistake.
    process = subprocess.Popen([sys.executable, "run.py"], cwd=ROOT,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    report = {"model": MODEL, "tested_at": datetime.now(timezone(timedelta(hours=5))).isoformat(),
              "results": []}
    started = perf_counter()
    try:
        with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False, timeout=130) as client:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError("Uvicorn exited before startup")
                try:
                    response = client.get("/")
                    response.raise_for_status()
                    break
                except httpx.ConnectError:
                    sleep(0.1)
            else:
                raise RuntimeError("Uvicorn startup timed out")
            report["startup_seconds"] = round(perf_counter() - started, 3)
            report["results"].append({"test": "root", "status": response.status_code, "body": response.json()})
            health = client.get("/health")
            report["results"].append({"test": "health", "status": health.status_code, "body": health.json()})
            assert health.status_code == 200 and health.json()["model_available"]
            cases = [
                ("skills", "Кандидат 3 года работает с Python, знает SQL и автоматизирует отчёты."),
                ("no_skills", "Синтетический кандидат ищет работу. Профессиональные навыки и опыт работы не указаны."),
                ("empty", ""),
            ]
            for name, text in cases:
                timer = perf_counter()
                response = client.post("/analyze", json={"text": text})
                body = response.json()
                report["results"].append({"test": name, "status": response.status_code,
                                          "wall_seconds": round(perf_counter() - timer, 3), "body": body})
                assert response.status_code == (422 if name == "empty" else 200), body
                if name == "skills":
                    names = [s["name"].casefold() for s in body["skills"]]
                    assert all(any(tech in name for name in names) for tech in ("python", "sql")), body
                    assert any("3 года" in quote for quote in body["experience"]), body
                    assert any("отчёт" in s["name"].casefold() for s in body["skills"]), body
                elif name == "no_skills":
                    assert body["skills"] == body["experience"] == [], body
        report["connection_refused"] = asyncio.run(verify_connection_refused())
        report["passed"] = True
    except Exception as exc:
        report["passed"] = False
        report["error"] = repr(exc)
        raise
    finally:
        process.terminate()
        try:
            output, _ = process.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            output, _ = process.communicate()
        report["server_log"] = output.decode("utf-8", errors="replace")
        report["total_wall_seconds"] = round(perf_counter() - started, 3)
        (ROOT / "LIVE_TEST_RESULTS.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
