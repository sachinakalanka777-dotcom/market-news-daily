import unittest
from unittest.mock import patch

import summarizer

from company_intelligence import _find_companies, _format_money, _latest_fact
from trend_engine import build_trend_report, enrich_with_trend_signals
from blog_generator import validate_blog


class TrendEngineTests(unittest.TestCase):
    def test_cross_source_coverage_is_counted(self):
        stories = [{
            "relevance_score": 20,
            "coverage_count": 3,
            "coverage_sources": ["Reuters", "CNBC", "BBC"],
            "matched_keywords": ["federal reserve"],
            "published_time": "2026-12-17T08:00:00+00:00",
        }]
        enrich_with_trend_signals(stories)
        report = build_trend_report(stories)
        self.assertEqual(report[0]["topic"], "federal reserve")
        self.assertEqual(report[0]["source_count"], 3)
        self.assertGreater(stories[0]["trend_score"], 20)


class CompanyIntelligenceTests(unittest.TestCase):
    def test_latest_quarterly_revenue(self):
        facts = {"facts": {"us-gaap": {"Revenues": {"units": {"USD": [
            {"val": 100, "start": "2026-01-01", "end": "2026-03-31",
             "filed": "2026-04-20", "form": "10-Q"},
            {"val": 250, "start": "2026-07-01", "end": "2026-09-30",
             "filed": "2026-10-20", "form": "10-Q"},
        ]}}}}}
        fact = _latest_fact(facts, ("Revenues",), duration_required=True)
        self.assertEqual(fact["value"], 250)
        self.assertEqual(fact["period_end"], "2026-09-30")

    def test_company_name_alias_match(self):
        companies = [{
            "name": "Apple Inc.",
            "ticker": "AAPL",
            "cik": "0000320193",
            "exchange": "NASDAQ",
        }]
        found = _find_companies("Apple reported quarterly results.", companies)
        self.assertEqual(found[0]["ticker"], "AAPL")

    def test_latest_instant_assets(self):
        facts = {"facts": {"us-gaap": {"Assets": {"units": {"USD": [
            {"val": 900, "end": "2026-06-30", "filed": "2026-08-01", "form": "10-Q"},
        ]}}}}}
        fact = _latest_fact(facts, ("Assets",), duration_required=False)
        self.assertEqual(fact["value"], 900)
        self.assertEqual(_format_money(fact)["display"], "USD 900")


class BlogQualityTests(unittest.TestCase):
    def setUp(self):
        body = " ".join(
            ["The company reported operating performance and market developments during the period."] * 13
        )
        self.result = {
            "publish": True,
            "topic": "Market developments",
            "title": "A Detailed Market Analysis",
            "slug": "market-analysis",
            "meta_description": "A balanced review of current market developments and risks.",
            "excerpt": "An overview of market developments.",
            "introduction": " ".join(
                ["Current market conditions reflect economic and corporate developments."] * 5
            ),
            "sections": [
                {"heading": f"Section {i}", "body": body}
                for i in range(1, 5)
            ],
            "key_takeaways": [
                "Markets remain sensitive to incoming data.",
                "Corporate results vary by sector.",
                "Risks remain elevated.",
            ],
            "conclusion": " ".join(
                ["Businesses should monitor verified developments and uncertainty."] * 5
            ),
            "source_ids": ["a1", "a2"],
        }
        self.source_map = {
            "a1": {"title": "Source one", "source_name": "Reuters",
                   "source_url": "https://example.com/1", "company_intelligence": []},
            "a2": {"title": "Source two", "source_name": "SEC",
                   "source_url": "https://example.com/2", "company_intelligence": []},
        }

    def test_600_to_900_word_article_passes(self):
        blog = validate_blog(self.result, self.source_map, "2026-12-17", "test")
        self.assertGreaterEqual(blog["word_count"], 600)
        self.assertLessEqual(blog["word_count"], 900)

    def test_short_article_is_rejected(self):
        short = dict(self.result)
        short["introduction"] = "Too short."
        short["sections"] = [
            {"heading": f"Section {i}", "body": "A very short paragraph."}
            for i in range(1, 5)
        ]
        short["conclusion"] = "Short ending."
        with self.assertRaises(ValueError):
            validate_blog(short, self.source_map, "2026-12-17", "test")


class ProviderFallbackTests(unittest.TestCase):
    def test_unusable_gemini_output_tries_groq(self):
        articles = [{
            "article_id": "a0",
            "title": "Federal Reserve announces policy decision",
            "description": "The central bank published a policy statement.",
            "source": "Federal Reserve",
            "link": "https://www.federalreserve.gov/example",
            "published_time": "2026-12-17T08:00:00+00:00",
        }]
        valid_groq = {
            "market_overview": "The Federal Reserve published a policy update.",
            "stories": [{
                "article_id": "a0",
                "headline": "Federal Reserve publishes policy update",
                "summary": "The central bank published a policy update.",
                "impact_type": "Neutral",
                "market_impact": "The implications depend on subsequent economic data.",
                "sectors_affected": ["Banking"],
                "category": "Federal Reserve",
                "image_keywords": "federal reserve building",
            }],
        }
        with patch.dict("os.environ", {"GEMINI_API_KEY": "test", "GROQ_API_KEY": "test"}):
            with patch.object(summarizer, "call_gemini", return_value={"stories": [{"article_id": "unknown"}]}):
                with patch.object(summarizer, "call_groq", return_value=valid_groq):
                    result = summarizer.summarize_articles(articles)
        self.assertEqual(result["ai_provider"], "Groq")
        self.assertEqual(result["stories"][0]["article_id"], "a0")


if __name__ == "__main__":
    unittest.main()
