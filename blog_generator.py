
import json
import logging
import os
import re
import unicodedata
import time

import requests
from google import genai
from google.genai import types

from config import GEMINI_MODEL, GROQ_MODEL

LOG = logging.getLogger(__name__)


BLOG_SYSTEM_PROMPT = """
You are the senior financial markets editor of MarketPulse News.

Your task is to select one important trending financial topic
from the supplied news articles and write an original,
well-researched-style educational market analysis article.

STRICT FACTUAL RULES:
- Use ONLY facts contained in the supplied news articles and the
  supplied company_intelligence fields.
- When using company financial facts, preserve their reporting period
  and filing date and cite the supplied official SEC source links.
- Never invent statistics, prices, dates, quotations,
  company statements, forecasts or events.
- Do not present assumptions as confirmed facts.
- Clearly distinguish reported facts from analysis.
- Do not make guaranteed predictions about markets.
- Do not provide personalized investment advice.
- Do not invent source names, URLs or article IDs.
- If the available evidence is insufficient, return valid JSON
  with "publish": false.

EDITORIAL RULES:
- Select the most relevant and significant current financial topic.
- Prefer topics supported by multiple related articles.
- Focus on implications for global financial markets.
- Explain why the topic matters to investors and businesses.
- Avoid simply rewriting individual news summaries.
- Write original, useful and balanced analysis.
- Use clear professional English.
- Avoid sensational headlines and keyword stuffing.
- Do not repeat the same point in multiple sections.

The article should normally contain:
- A clear SEO-friendly headline.
- A concise search description.
- An informative introduction.
- Four to six analytical sections.
- Three to five key takeaways.
- A balanced conclusion.

Return valid JSON only. Do not use Markdown code fences.
"""


def extract_blog_json(text):
    """Extract a JSON object from an AI response."""

    text = (text or "").strip()

    text = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        text,
        flags=re.I
    )

    start = text.find("{")
    end = text.rfind("}")

    if start < 0 or end <= start:
        raise ValueError(
            "Blog AI response did not contain JSON"
        )

    result = json.loads(text[start:end + 1])

    if not isinstance(result, dict):
        raise ValueError(
            "Blog response must be a JSON object"
        )

    return result


def prepare_candidates(articles, story_context=None):
    """Prepare source articles and any verified company context for the AI."""

    candidates = []
    source_map = {}
    story_context = {
        str(item.get("article_id")): item
        for item in (story_context or [])
        if isinstance(item, dict) and item.get("article_id")
    }

    for article in articles[:20]:

        article_id = str(
            article.get("article_id", "")
        ).strip()

        title = str(
            article.get("title", "")
        ).strip()

        description = str(
            article.get("description", "")
        ).strip()

        source_name = str(
            article.get("source")
            or article.get("source_name")
            or "Unknown source"
        ).strip()

        source_url = str(
            article.get("url")
            or article.get("link")
            or article.get("source_url")
            or ""
        ).strip()

        if not article_id or not title or not source_url:
            continue

        if article_id in source_map:
            continue

        context = story_context.get(article_id, {})
        company_intelligence = context.get("company_intelligence", [])[:2]

        source_map[article_id] = {
            "article_id": article_id,
            "title": title,
            "source_name": source_name,
            "source_url": source_url,
            "published_time": str(
                article.get("published_time", "")
            ),
            "company_intelligence": company_intelligence
        }

        candidates.append({
            "article_id": article_id,
            "title": title[:200],
            "source": source_name,
            "published_time": str(
                article.get("published_time", "")
            ),
            "description": description[:500],
            "matched_topics": article.get(
                "matched_keywords", []
            )[:5],
            "company_intelligence": context.get(
                "company_intelligence", []
            )[:2]
        })

    return candidates, source_map


def build_blog_prompt(candidates, date_str):
    """Build the daily financial blog generation prompt."""

    return f"""
Create the MarketPulse News daily financial market analysis
for {date_str}.

First identify the most important current trending financial
topic represented by the supplied articles.

Then write an original and useful analysis of that topic.

Return exactly this JSON structure:

{{
  "publish": true,
  "topic": "Selected financial topic",
  "title": "SEO-friendly article headline",
  "slug": "short-descriptive-url-slug",
  "meta_description": "Search description of approximately 150 characters",
  "excerpt": "Short article introduction for the blog listing",
  "introduction": "Two or three informative paragraphs",
  "sections": [
    {{
      "heading": "Section heading",
      "body": "Two or three detailed paragraphs"
    }}
  ],
  "key_takeaways": [
    "Important factual takeaway",
    "Another important takeaway",
    "Another important takeaway"
  ],
  "conclusion": "Balanced concluding paragraphs",
  "source_ids": [
    "EXACT_ARTICLE_ID_1",
    "EXACT_ARTICLE_ID_2"
  ]
}}

REQUIREMENTS:

1. Select one topic with strong relevance to financial markets.
2. Prefer topics supported by at least two relevant articles.
3. Include four to six sections.
4. Write approximately 600-900 words in total when evidence
   supports that level of detail.
5. Explain the background and current development.
6. Explain possible implications for relevant markets,
   sectors, companies or the global economy.
7. Include risks, uncertainties and alternative considerations.
8. Do not invent figures, prices, statistics or quotations.
9. Use company financial facts only when present in company_intelligence,
   preserve their reporting period and filing date, and identify SEC as
   the source. Do not infer market capitalisation or CEO details.
10. Do not claim a causal relationship unless the sources support it.
11. Do not make personal investment recommendations.
12. Use only exact article IDs from the supplied candidates.
13. Include two to five relevant source IDs.
14. The slug must contain lowercase English letters,
    numbers and hyphens only.
15. If there is not enough reliable information to write
    a meaningful article, return:
    {{"publish": false}}

DATE:
{date_str}

SOURCE ARTICLES:
{json.dumps(candidates, ensure_ascii=False)}
"""


def call_blog_gemini(prompt):
    """Generate the blog using Gemini."""

    key = os.getenv("GEMINI_API_KEY")

    if not key:
        raise RuntimeError(
            "GEMINI_API_KEY is not configured"
        )

    client = genai.Client(
        api_key=key,
        http_options=types.HttpOptions(
            timeout=60000,
            retry_options=types.HttpRetryOptions(
                attempts=3,
                initial_delay=2,
                max_delay=10,
                exp_base=2
            )
        )
    )

    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=BLOG_SYSTEM_PROMPT,
            response_mime_type="application/json",
            temperature=0.3,
        ),
    )

    if not response.text:
        raise ValueError(
            "Gemini returned an empty blog response"
        )

    return extract_blog_json(response.text)


def call_blog_groq(prompt):
    """Generate the blog using Groq."""

    key = os.getenv("GROQ_API_KEY")

    if not key:
        raise RuntimeError(
            "GROQ_API_KEY is not configured"
        )


    response = None

    for attempt in range(3):
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json"
            },
            json={
                "model": GROQ_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": BLOG_SYSTEM_PROMPT
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                "temperature": 0.3,
                "response_format": {
                    "type": "json_object"
                },
                "max_tokens": 5000,
            },
            timeout=(20, 120)
        )

        if response.status_code == 429 or response.status_code >= 500:
            if attempt < 2:
                delay = 5 * (2 ** attempt)

                LOG.warning(
                    "Groq blog request failed with HTTP %d. "
                    "Retrying in %d seconds (%d/3).",
                    response.status_code,
                    delay,
                    attempt + 1
                )

                time.sleep(delay)
                continue

        break

    if response is None:
        raise RuntimeError("Groq returned no response")

    LOG.info(
        "Blog Groq HTTP status: %d",
        response.status_code
    )

    if response.status_code >= 400:
        LOG.error(
            "Blog Groq error response: %s",
            response.text[:2000]
        )

    response.raise_for_status()


    result = response.json()

    choices = result.get("choices", [])

    if not choices:
        raise ValueError(
            "Groq returned no blog response"
        )

    content = choices[0].get(
        "message", {}
    ).get("content", "")

    if not content.strip():
        raise ValueError(
            "Groq returned empty blog content"
        )

    return extract_blog_json(content)


def make_slug(value):
    """Create a safe URL slug."""

    value = unicodedata.normalize(
        "NFKD",
        str(value or "")
    ).encode(
        "ascii",
        "ignore"
    ).decode("ascii")

    value = value.lower()
    value = re.sub(r"[^a-z0-9]+", "-", value)
    value = value.strip("-")

    return value[:90].strip("-")


def validate_blog(result, source_map, date_str, provider):
    """Validate the generated article and attach verified sources."""

    if not isinstance(result, dict):
        raise ValueError("Invalid blog response")

    if result.get("publish") is not True:
        LOG.warning(
            "Blog was not published because the AI found "
            "insufficient supporting information."
        )
        return None

    title = str(result.get("title", "")).strip()
    topic = str(result.get("topic", "")).strip()
    meta_description = str(
        result.get("meta_description", "")
    ).strip()

    introduction = str(
        result.get("introduction", "")
    ).strip()

    conclusion = str(
        result.get("conclusion", "")
    ).strip()

    if not all([
        title,
        topic,
        meta_description,
        introduction,
        conclusion
    ]):
        raise ValueError(
            "Blog is missing required content"
        )

    sections = result.get("sections")
    takeaways = result.get("key_takeaways")
    source_ids = result.get("source_ids")

    if not isinstance(sections, list) or not 4 <= len(sections) <= 6:
        raise ValueError(
            "Blog must contain four to six sections"
        )

    if not isinstance(takeaways, list) or not 3 <= len(takeaways) <= 5:
        raise ValueError(
            "Blog must contain three to five takeaways"
        )

    if not isinstance(source_ids, list):
        raise ValueError(
            "Blog source IDs are invalid"
        )

    verified_sources = []
    used_ids = set()

    for article_id in source_ids:

        article_id = str(article_id).strip()

        if article_id in used_ids:
            continue

        source = source_map.get(article_id)

        if source:
            verified_sources.append(source)
            used_ids.add(article_id)

    if len(verified_sources) < 2:
        raise ValueError(
            "Blog requires at least two verified source articles"
        )

    clean_sections = []

    for section in sections:

        if not isinstance(section, dict):
            continue

        heading = str(
            section.get("heading", "")
        ).strip()

        body = str(
            section.get("body", "")
        ).strip()

        if heading and body:
            clean_sections.append({
                "heading": heading,
                "body": body
            })

    if len(clean_sections) < 4:
        raise ValueError(
            "Blog does not contain enough valid sections"
        )

    clean_takeaways = [
        str(item).strip()
        for item in takeaways
        if str(item).strip()
    ]

    if len(clean_takeaways) < 3:
        raise ValueError(
            "Blog does not contain enough key takeaways"
        )

    company_sources = []
    seen_company_urls = set()
    for source in verified_sources:
        for company in source.get("company_intelligence", []):
            for label, url in (
                ("SEC company facts", company.get("facts_url")),
                ("SEC filing history", company.get("filing_url")),
            ):
                if url and url not in seen_company_urls:
                    company_sources.append({
                        "title": f"{company.get('name', 'Company')} — {label}",
                        "source_name": "U.S. Securities and Exchange Commission",
                        "source_url": url
                    })
                    seen_company_urls.add(url)

    article_text = " ".join(
        [introduction, conclusion]
        + [section["body"] for section in clean_sections]
        + clean_takeaways
    )
    word_count = len(re.findall(r"\b[\w’'-]+\b", article_text))
    if not 600 <= word_count <= 900:
        raise ValueError(
            f"Blog word count must be 600-900; received {word_count}"
        )

    slug = make_slug(result.get("slug") or title)

    if not slug:
        raise ValueError(
            "Could not create a valid blog slug"
        )

    return {
        "date": date_str,
        "topic": topic,
        "title": title,
        "slug": slug,
        "meta_description": meta_description[:300],
        "excerpt": str(
            result.get("excerpt", "")
        ).strip() or introduction[:300],
        "introduction": introduction,
        "sections": clean_sections,
        "key_takeaways": clean_takeaways,
        "conclusion": conclusion,
        "word_count": word_count,
        "sources": verified_sources,
        "company_sources": company_sources,
        "provider": provider
    }


def generate_daily_blog(articles, date_str, story_context=None):
    """
    Generate one daily financial blog article.

    Returns a validated article dictionary or None.
    Does not write files or modify the website.
    """

    candidates, source_map = prepare_candidates(
        articles,
        story_context=story_context
    )

    if len(candidates) < 2:
        LOG.warning(
            "Not enough source articles for daily blog generation."
        )
        return None

    prompt = build_blog_prompt(
        candidates,
        date_str
    )

    try:
        LOG.info(
            "Generating daily financial blog using Gemini."
        )

        result = call_blog_gemini(prompt)

        blog = validate_blog(
            result,
            source_map,
            date_str,
            "Gemini"
        )

        if blog:
            LOG.info(
                "Daily blog generated successfully using Gemini: %s",
                blog["title"]
            )
            return blog

        LOG.warning(
            "Gemini declined to publish the blog; trying Groq independently."
        )

    except Exception as gemini_error:

        LOG.warning(
            "Gemini blog generation failed: %s",
            gemini_error
        )

    try:
        LOG.info(
            "Trying Groq for daily financial blog."
        )

        result = call_blog_groq(prompt)

        blog = validate_blog(
            result,
            source_map,
            date_str,
            "Groq"
        )

        if blog:
            LOG.info(
                "Daily blog generated successfully using Groq: %s",
                blog["title"]
            )

        return blog

    except Exception as groq_error:

        LOG.error(
            "Daily blog generation failed: %s",
            groq_error
        )

        return None
