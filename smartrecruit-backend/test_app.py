"""Deterministic API tests with local MockTransport; no Ollama required."""
import json
import unittest

import httpx

from app import MAX_TEXT_LENGTH, MODEL, app, get_ollama

TEXT = "Кандидат 3 года работает с Python, знает SQL и автоматизирует отчёты."
EXTRACT = {
    "skills": [{"name": "Python", "evidence": "работает с Python"},
               {"name": "SQL", "evidence": "знает SQL"}],
    "experience": ["3 года работает с Python"], "unknown": ["Образование"],
}


class ApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.payload = EXTRACT
        self.failure = None
        self.status = 200
        self.names = [MODEL]
        self.calls = []

        def handler(request):
            self.calls.append(request)
            if self.failure:
                raise self.failure("simulated", request=request)
            if request.url.path == "/api/tags":
                return httpx.Response(self.status, json={"models": [{"name": n} for n in self.names]})
            return httpx.Response(self.status, json={
                "model": MODEL, "done": True,
                "message": {"content": json.dumps(self.payload, ensure_ascii=False)},
            })

        self.ollama = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://127.0.0.1:11434")
        app.dependency_overrides[get_ollama] = lambda: self.ollama
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.ollama.aclose()
        app.dependency_overrides.clear()

    async def analyze(self, text=TEXT):
        return await self.client.post("/analyze", json={"text": text})

    async def test_root(self):
        self.assertEqual((await self.client.get("/")).json()["status"], "ok")

    async def test_health(self):
        self.assertEqual((await self.client.get("/health")).status_code, 200)

    async def test_health_model_missing(self):
        self.names = []
        response = await self.client.get("/health")
        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()["model_available"])

    async def test_health_unavailable(self):
        self.failure = httpx.ConnectError
        response = await self.client.get("/health")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["backend"], "ok")

    async def test_health_timeout(self):
        self.failure = httpx.ReadTimeout
        self.assertEqual((await self.client.get("/health")).status_code, 503)

    async def test_extract_and_local_request(self):
        response = await self.analyze()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["skills"], EXTRACT["skills"])
        self.assertEqual(response.json()["model"], MODEL)
        request = self.calls[-1]
        self.assertEqual(request.url.host, "127.0.0.1")
        body = json.loads(request.content)
        self.assertFalse(body["stream"])
        self.assertFalse(body["think"])
        self.assertIn("properties", body["format"])

    async def test_no_skills(self):
        self.payload = {"skills": [], "experience": [], "unknown": []}
        response = await self.analyze("Синтетический кандидат ищет работу.")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["skills"], [])
        self.assertIn("Навыки", response.json()["unknown"])
        self.assertIn("Опыт работы", response.json()["unknown"])

    async def test_invalid_input_never_calls_ollama(self):
        for payload in [{"text": ""}, {"text": " \n\t"}, {"text": "x" * (MAX_TEXT_LENGTH + 1)},
                        {}, {"text": None}, {"text": 123}, {"text": TEXT, "hire": True}]:
            with self.subTest(payload=str(payload)[:80]):
                self.assertEqual((await self.client.post("/analyze", json=payload)).status_code, 422)
        self.assertEqual(self.calls, [])

    async def test_length_boundary(self):
        self.payload = {"skills": [], "experience": [], "unknown": []}
        self.assertEqual((await self.analyze("x" * MAX_TEXT_LENGTH)).status_code, 200)

    async def test_analyze_unavailable(self):
        self.failure = httpx.ConnectError
        self.assertEqual((await self.analyze()).status_code, 503)

    async def test_analyze_timeout(self):
        self.failure = httpx.ReadTimeout
        self.assertEqual((await self.analyze()).status_code, 504)

    async def test_upstream_status(self):
        for upstream, expected in [(404, 503), (503, 503), (500, 502), (302, 502)]:
            with self.subTest(upstream=upstream):
                self.status = upstream
                self.assertEqual((await self.analyze()).status_code, expected)

    async def test_invalid_schema(self):
        self.payload = {"skills": "Python"}
        self.assertEqual((await self.analyze()).status_code, 502)

    async def test_unsupported_skill(self):
        self.payload = {"skills": [{"name": "Java", "evidence": "знает Java"}], "experience": [], "unknown": []}
        self.assertEqual((await self.analyze()).status_code, 502)

    async def test_unsupported_experience(self):
        self.payload = {"skills": [], "experience": ["10 лет"], "unknown": []}
        self.assertEqual((await self.analyze()).status_code, 502)

    async def test_unconfirmed_label_uses_source_quote(self):
        self.payload = {"skills": [{"name": "Java", "evidence": "работает с Python"}], "experience": [], "unknown": []}
        response = await self.analyze()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["skills"][0]["name"], "работает с Python")

    async def test_extra_hiring_decision_rejected(self):
        self.payload = {**EXTRACT, "hire": True}
        self.assertEqual((await self.analyze()).status_code, 502)


if __name__ == "__main__":
    unittest.main(verbosity=2)
