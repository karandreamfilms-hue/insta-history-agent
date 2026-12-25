"""Step 1: Free trending History + News discovery and deep Wikipedia/RSS research.

Zero paid APIs or keys required:
- Google Trends India RSS
- Google News India RSS
- Wikipedia On This Day API
- Wikipedia Search & Summary / Extract API
"""

from __future__ import annotations

import datetime as dt
import hashlib
import html
import json
import re
from typing import Any

import feedparser
import requests

from agent.models import ResearchPacket, TimelinePoint, TrendCandidate
from config import POSTED_TOPICS_FILE, USER_AGENT, AgentConfig

INDIA_KEYWORDS = {
    "india", "indian", "delhi", "mumbai", "isro", "rbi", "rupee", "parliament",
    "modi", "bharat", "bengal", "punjab", "kashmir", "gandhi", "nehru", "bose",
    "mughal", "maurya", "gupta", "british", "independence", "cricket", "chennai",
    "kolkata", "hyderabad", "bangalore", "jaipur", "varanasi", "tata", "space",
}

HISTORY_NEWS_BOOST = {
    "war", "treaty", "empire", "discovery", "invention", "launch", "mission",
    "space", "moon", "rocket", "economy", "crisis", "bank", "election", "law",
    "border", "summit", "heritage", "temple", "monument", "science", "nobel",
    "earthquake", "historic", "century", "first", "founded", "revolution",
    "aircraft", "train", "rail", "internet", "ai", "nuclear", "satellite",
    "dynasty", "king", "queen", "constitution", "budget", "trade", "oil",
    "gold", "currency", "china", "russia", "usa", "japan", "pakistan",
}

AVOID_KEYWORDS = {
    "coupon", "promo", "horoscope", "zodiac", "dream11", "fantasy", "betting",
    "lottery", "scorecard", "box office collection", "spoiler", "bigg boss",
    "celebrity outfit", "viral reel", "meme", "price in india today", "weather today",
}


def _slug_id(prefix: str, text: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48]
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]
    return f"{prefix}-{clean}-{digest}"


def _clean_text(raw: str) -> str:
    txt = html.unescape(raw or "")
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


def load_posted_topics() -> list[dict[str, Any]]:
    if not POSTED_TOPICS_FILE.exists():
        return []
    try:
        data = json.loads(POSTED_TOPICS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_posted_topic(topic_id: str, title: str, media_id: str = "", max_items: int = 200) -> None:
    items = load_posted_topics()
    items.append({
        "topic_id": topic_id,
        "title": title,
        "media_id": media_id,
        "posted_at": dt.datetime.now(dt.timezone.utc).isoformat(),
    })
    items = items[-max_items:]
    POSTED_TOPICS_FILE.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def _score_topic(title: str, summary: str, category: str) -> float:
    blob = f"{title} {summary}".lower()
    if any(bad in blob for bad in AVOID_KEYWORDS):
        return -100.0
    score = 10.0
    words = set(re.findall(r"[a-z]+", blob))
    score += 4.5 * len(words & INDIA_KEYWORDS)
    score += 2.5 * len(words & HISTORY_NEWS_BOOST)
    if category == "history":
        score += 3.0
    elif category == "news_history":
        score += 5.0
    # Prefer concise, readable titles
    if 25 <= len(title) <= 110:
        score += 2.0
    return score


class TrendResearcher:
    """Discovers trending History + News topics and builds deep research packets."""

    def __init__(self, config: AgentConfig, timeout: int = 12) -> None:
        self.config = config
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT})

    # ------------------------------------------------------------------
    # Discovery feeds (all 100% free)
    # ------------------------------------------------------------------

    def fetch_wikipedia_on_this_day(self, date: dt.date | None = None) -> list[TrendCandidate]:
        target = date or dt.date.today()
        url = f"https://en.wikipedia.org/api/rest_v1/feed/onthisday/events/{target.month:02d}/{target.day:02d}"
        candidates: list[TrendCandidate] = []
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            events = resp.json().get("events", [])
            for ev in events:
                year = str(ev.get("year", ""))
                text = _clean_text(ev.get("text", ""))
                pages = ev.get("pages") or []
                if not text or not pages:
                    continue
                primary = pages[0]
                page_title = _clean_text(primary.get("titles", {}).get("normalized") or primary.get("title", ""))
                page_extract = _clean_text(primary.get("extract", ""))
                page_url = (
                    primary.get("content_urls", {}).get("desktop", {}).get("page", "")
                )
                title = f"{year}: {text[:88].rstrip('.')}"
                if len(text) > 88:
                    title += "..."
                score = _score_topic(title, f"{text} {page_extract}", "history")
                if score < 0:
                    continue
                candidates.append(
                    TrendCandidate(
                        topic_id=_slug_id("hist", f"{year}-{page_title}"),
                        title=title,
                        category="history",
                        summary=f"On {target.strftime('%d %B')} {year}: {text}",
                        source="Wikipedia On This Day",
                        url=page_url,
                        year=year,
                        score=score,
                        extra_context=[p.get("title", "") for p in pages[:4] if p.get("title")],
                    )
                )
        except Exception as exc:
            print(f"[researcher] Wikipedia On This Day unavailable: {exc}")
        return sorted(candidates, key=lambda c: c.score, reverse=True)[:15]

    def fetch_google_trends_india(self) -> list[TrendCandidate]:
        url = f"https://trends.google.com/trending/rss?geo={self.config.language_region}"
        candidates: list[TrendCandidate] = []
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
            for entry in feed.entries[:15]:
                title = _clean_text(entry.get("title", ""))
                summary = _clean_text(entry.get("summary", ""))
                # Extract linked news headline if available
                news_title = ""
                if hasattr(entry, "ht_news_item_title"):
                    news_title = _clean_text(entry.ht_news_item_title)
                full_summary = news_title or summary or title
                score = _score_topic(title, full_summary, "news")
                if score < 0 or not title:
                    continue
                candidates.append(
                    TrendCandidate(
                        topic_id=_slug_id("trend", title),
                        title=f"{title} — {news_title}" if news_title and news_title.lower() != title.lower() else title,
                        category="news",
                        summary=full_summary,
                        source="Google Trends India",
                        url=entry.get("link", ""),
                        score=score,
                    )
                )
        except Exception as exc:
            print(f"[researcher] Google Trends RSS unavailable: {exc}")
        return sorted(candidates, key=lambda c: c.score, reverse=True)[:10]

    def fetch_google_news_india(self) -> list[TrendCandidate]:
        url = (
            "https://news.google.com/rss/search?"
            "q=(India+OR+history+OR+ISRO+OR+science+OR+world+war+OR+economy+OR+heritage)"
            "&hl=en-IN&gl=IN&ceid=IN:en"
        )
        candidates: list[TrendCandidate] = []
        try:
            resp = self.session.get(url, timeout=self.timeout)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
            for entry in feed.entries[:20]:
                raw_title = _clean_text(entry.get("title", ""))
                if not raw_title:
                    continue
                parts = raw_title.rsplit(" - ", 1)
                headline = parts[0].strip()
                outlet = parts[1].strip() if len(parts) > 1 else "Google News India"
                summary = _clean_text(entry.get("summary", "")) or headline
                score = _score_topic(headline, summary, "news_history")
                if score < 0:
                    continue
                candidates.append(
                    TrendCandidate(
                        topic_id=_slug_id("news", headline),
                        title=headline,
                        category="news_history",
                        summary=summary,
                        source=outlet,
                        url=entry.get("link", ""),
                        score=score,
                    )
                )
        except Exception as exc:
            print(f"[researcher] Google News RSS unavailable: {exc}")
        return sorted(candidates, key=lambda c: c.score, reverse=True)[:12]

    def discover_trends(self, mode: str = "mix", limit: int = 12) -> list[TrendCandidate]:
        """Gather and rank fresh, non-repeated trending topics."""
        posted_ids = {item.get("topic_id") for item in load_posted_topics()}
        pool: list[TrendCandidate] = []

        if mode in {"history", "mix"}:
            pool.extend(self.fetch_wikipedia_on_this_day())
        if mode in {"news", "news_history", "mix"}:
            pool.extend(self.fetch_google_news_india())
            pool.extend(self.fetch_google_trends_india())

        # Deduplicate and exclude already posted
        seen: set[str] = set()
        fresh: list[TrendCandidate] = []
        for c in pool:
            if c.topic_id in posted_ids or c.topic_id in seen:
                continue
            seen.add(c.topic_id)
            fresh.append(c)

        fresh.sort(key=lambda c: c.score, reverse=True)

        # Offline safety fallback so tests work even without network access
        if not fresh:
            fresh = self._fallback_topics()

        return fresh[:limit]

    def _fallback_topics(self) -> list[TrendCandidate]:
        today = dt.date.today()
        return [
            TrendCandidate(
                topic_id=_slug_id("fallback", f"isro-history-{today.isoformat()}"),
                title="ISRO ki Shuruat: Cycle par Rocket se Chandrayaan-3 tak ka Safar",
                category="news_history",
                summary=(
                    "1963 mein Thumba se bicycle par rocket ke parts le jaakar shuru hui "
                    "Bharat ki space journey aaj Mars aur Moon ke South Pole tak pahunch chuki hai."
                ),
                source="Curated Offline Fallback",
                year="1963",
                score=50.0,
                extra_context=["ISRO", "Chandrayaan-3", "Vikram Sarabhai", "Thumba"],
            ),
            TrendCandidate(
                topic_id=_slug_id("fallback", f"nalanda-{today.isoformat()}"),
                title="Nalanda University: Duniya ki Sabse Purani Residential University ka Itihas",
                category="history",
                summary=(
                    "5th century mein Bihar mein bani Nalanda University mein 10,000 se zyada "
                    "students aur duniya bhar ke scholars padhte the."
                ),
                source="Curated Offline Fallback",
                year="427",
                score=45.0,
                extra_context=["Nalanda mahavihara", "Ancient India", "Bihar"],
            ),
        ]

    # ------------------------------------------------------------------
    # Deep research for the selected topic
    # ------------------------------------------------------------------

    def _wiki_search(self, query: str, limit: int = 3) -> list[dict[str, Any]]:
        url = "https://en.wikipedia.org/w/api.php"
        params = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": limit,
            "format": "json",
        }
        try:
            resp = self.session.get(url, params=params, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json().get("query", {}).get("search", [])
        except Exception:
            return []

    def _wiki_extract(self, page_title: str, chars: int = 2200) -> tuple[str, str]:
        url = "https://en.wikipedia.org/w/api.php"
        params = {
            "action": "query",
            "prop": "extracts|info",
            "inprop": "url",
            "explaintext": 1,
            "exchars": chars,
            "redirects": 1,
            "titles": page_title,
            "format": "json",
        }
        try:
            resp = self.session.get(url, params=params, timeout=self.timeout)
            resp.raise_for_status()
            pages = resp.json().get("query", {}).get("pages", {})
            for page in pages.values():
                if page.get("extract"):
                    return _clean_text(page["extract"]), page.get("fullurl", "")
        except Exception:
            pass
        return "", ""

    def _extract_timeline_points(self, text: str, fallback_year: str = "") -> list[TimelinePoint]:
        """Pull up to 4 crisp chronological milestones from research text."""
        sentences = re.split(r"(?<=[.!?])\s+", text)
        found: list[tuple[int, str]] = []
        seen_years: set[str] = set()
        for sent in sentences:
            match = re.search(r"\b(1[4-9]\d{2}|20[0-2]\d)\b", sent)
            if not match:
                continue
            yr = match.group(1)
            if yr in seen_years:
                continue
            seen_years.add(yr)
            label = sent.strip()
            if len(label) > 78:
                label = label[:75].rsplit(" ", 1)[0] + "..."
            found.append((int(yr), label))
            if len(found) >= 4:
                break

        found.sort(key=lambda item: item[0])
        points = [TimelinePoint(year=str(y), label=lbl) for y, lbl in found]
        if not points and fallback_year:
            points.append(TimelinePoint(year=fallback_year, label="Major turning point in this story"))
        return points

    def research_topic(self, candidate: TrendCandidate) -> ResearchPacket:
        """Build a verified, fact-rich ResearchPacket for script generation."""
        sources: list[str] = [candidate.source]
        extracts: list[str] = []
        image_queries: list[str] = []

        # Collect search queries from extra_context + title keywords
        search_terms: list[str] = []
        if candidate.extra_context:
            search_terms.extend(candidate.extra_context[:2])
        cleaned_title = re.sub(r"^\d{3,4}:\s*", "", candidate.title)
        cleaned_title = re.sub(r"[^\w\s]", " ", cleaned_title)
        search_terms.append(" ".join(cleaned_title.split()[:7]))

        seen_pages: set[str] = set()
        for term in search_terms[:2]:
            hits = self._wiki_search(term, limit=2)
            for hit in hits:
                page_title = hit.get("title", "")
                if not page_title or page_title in seen_pages:
                    continue
                seen_pages.add(page_title)
                extract, page_url = self._wiki_extract(page_title)
                if extract:
                    extracts.append(f"[{page_title}] {extract}")
                    image_queries.append(page_title)
                    if page_url and f"Wikipedia: {page_title}" not in sources:
                        sources.append(f"Wikipedia: {page_title}")
                if len(extracts) >= 2:
                    break
            if len(extracts) >= 2:
                break

        combined_text = " ".join(extracts) if extracts else candidate.summary

        # Split into crisp factual bullets
        raw_sents = [
            s.strip() for s in re.split(r"(?<=[.!?])\s+", combined_text)
            if 40 <= len(s.strip()) <= 260
        ]
        # Strip bracketed wiki prefixes for clean bullets
        key_facts = [re.sub(r"^\[[^\]]+\]\s*", "", s) for s in raw_sents[:6]]
        if not key_facts:
            key_facts = [candidate.summary]

        # Build timeline from research text
        timeline_points = self._extract_timeline_points(combined_text, candidate.year)
        if len(timeline_points) < 2 and candidate.year:
            today_year = str(dt.date.today().year)
            if today_year != candidate.year:
                timeline_points.append(
                    TimelinePoint(year=today_year, label="Aaj is itihas ka asar news mein zinda hai")
                )

        if not image_queries:
            image_queries = [
                " ".join(cleaned_title.split()[:4]),
                candidate.year or "history archive",
            ]

        historical_context = combined_text[:1500]
        news_angle = (
            candidate.summary
            if candidate.category in {"news", "news_history"}
            else f"Aaj ({dt.date.today().strftime('%d %B %Y')}) ke din itihas ka ye bada mod yaad kiya jaata hai."
        )

        return ResearchPacket(
            topic=candidate,
            key_facts=key_facts,
            historical_context=historical_context,
            news_angle=news_angle,
            timeline_points=timeline_points,
            image_queries=image_queries[:5],
            sources=sources[:4],
        )

    def research_custom_topic(self, query: str) -> ResearchPacket:
        """Research a user-specified topic directly via CLI."""
        candidate = TrendCandidate(
            topic_id=_slug_id("custom", query),
            title=query.strip(),
            category="news_history",
            summary=f"Deep explainer on {query.strip()} connecting news and history.",
            source="Custom Topic + Wikipedia",
            score=100.0,
            extra_context=[query.strip()],
        )
        return self.research_topic(candidate)
