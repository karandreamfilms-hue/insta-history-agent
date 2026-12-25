"""Step 2: Hindi narration + Hinglish captions + 2D/Mix storyboard writer.

Uses 100% FREE tiers in priority order:
1. Google Gemini API Free Tier (gemini-2.5-flash)
2. Groq Free Tier (llama-3.3-70b-versatile)
3. Built-in Zero-Key Template fallback (works offline with zero API keys!)
"""

from __future__ import annotations

import json
import re
from typing import Any

import requests

from agent.models import ReelStoryboard, ResearchPacket, Scene, TimelinePoint
from config import AgentConfig

SYSTEM_PROMPT = """You are a viral Indian Instagram Reels scriptwriter & visual director for a History + Trending News channel.
Your audience speaks Hindi/Hinglish and loves crisp, high-retention 2D/3D explainer Reels (40-55 seconds, style like Dhruv Rathee / Nitish Rajput shorts).

CRITICAL LANGUAGE RULES:
1. `narration_hindi`: Natural, conversational SPOKEN HINDI written in **Devanagari script** (for Microsoft Edge Neural Hindi TTS). Use simple Hindi + common English nouns written naturally in Devanagari where Indians actually say them (e.g., न्यूज़, रॉकेट, मिशन, टाइमलाइन, सिस्टम). Keep punctuation clean for natural pauses.
2. `caption_hinglish`: Exact matching **Roman Hinglish** subtitle for on-screen display (e.g., "Kya aap jaante hain 1963 mein Bharat ka pehla rocket cycle par gaya tha?"). Keep it short, punchy, accurate, and easy to read on a phone! NO Devanagari inside `caption_hinglish`.
3. `headline` and `subtext`: Short crisp visual card text in **Roman Hinglish / English** (never Devanagari so bold Latin display fonts stay ultra-clean).
4. Strictly stick to the supplied facts — NEVER invent dates, numbers, or fake news.

VISUAL STORYBOARD RULES:
Create 7 scenes mixing these `scene_type` values:
- Scene 1: `hook` (shocking curiosity hook in first 3 seconds!)
- Scene 2: `news_card` (why this is trending / today's angle)
- Scene 3: `image` (historical origin with archival photo)
- Scene 4: `timeline` (chronological 3-4 milestones with `timeline_points`)
- Scene 5: `fact` (one unforgettable stat / key turning point with `stat_value` + `stat_label`)
- Scene 6: `image` (bigger impact / modern connection)
- Scene 7: `cta` (strong wrap-up + follow CTA in Hinglish)

Respond with VALID JSON ONLY matching this exact structure:
{
  "title": "Short Hinglish title",
  "hook_text": "Short hook line",
  "ig_caption": "Engaging 3-4 line Hinglish Instagram caption ending with a question for comments",
  "hashtags": ["#historyinhindi", "#trendingnews", "#itihas", "#india", "#factsinhindi", "#gk", "#reelsindia", "#knowledge"],
  "scenes": [
    {
      "scene_id": 1,
      "scene_type": "hook",
      "badge": "ITIHAS + NEWS",
      "headline": "3-6 WORD PUNCHY HEADLINE",
      "subtext": "Short supporting line (max 12 words)",
      "narration_hindi": "Devanagari Hindi voiceover (1-2 crisp sentences, ~14-24 words)",
      "caption_hinglish": "Matching Roman Hinglish subtitle (1-2 crisp sentences)",
      "image_query": "Wikimedia Commons search term in English",
      "stat_value": "",
      "stat_label": "",
      "year_tag": "1947",
      "accent": "crimson",
      "camera_motion": "zoom_in",
      "timeline_points": [{"year": "1947", "label": "Short milestone"}]
    }
  ]
}
"""


def _extract_json(text: str) -> dict[str, Any]:
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end != -1 and end > start:
        raw = raw[start:end + 1]
    return json.loads(raw)


def _build_research_prompt(packet: ResearchPacket, channel_name: str) -> str:
    timeline_txt = "\n".join(f"- {p.year}: {p.label}" for p in packet.timeline_points) or "- Use verified dates from facts below."
    facts_txt = "\n".join(f"- {f}" for f in packet.key_facts)
    return (
        f"CHANNEL: {channel_name}\n"
        f"TOPIC: {packet.topic.title}\n"
        f"CATEGORY: {packet.topic.category}\n"
        f"YEAR: {packet.topic.year or 'Recent / Historical'}\n"
        f"TODAY/NEWS ANGLE: {packet.news_angle}\n\n"
        f"VERIFIED KEY FACTS:\n{facts_txt}\n\n"
        f"TIMELINE CANDIDATES:\n{timeline_txt}\n\n"
        f"IMAGE QUERY HINTS: {', '.join(packet.image_queries)}\n"
        f"SOURCES: {', '.join(packet.sources)}\n\n"
        f"DETAILED CONTEXT:\n{packet.historical_context[:1400]}\n\n"
        "Generate the 7-scene Instagram Reel storyboard JSON now."
    )


def _parse_storyboard_json(data: dict[str, Any], packet: ResearchPacket, generator: str) -> ReelStoryboard:
    valid_types = {"hook", "image", "timeline", "fact", "news_card", "cta"}
    valid_accents = {"gold", "crimson", "cyan"}
    valid_motions = {"zoom_in", "zoom_out", "pan_left", "pan_right", "tilt_up"}

    scenes: list[Scene] = []
    for idx, item in enumerate(data.get("scenes", [])[:8], start=1):
        stype = str(item.get("scene_type", "image")).lower().strip()
        if stype not in valid_types:
            stype = "image"
        accent = str(item.get("accent", "gold")).lower().strip()
        if accent not in valid_accents:
            accent = "gold"
        motion = str(item.get("camera_motion", "zoom_in")).lower().strip()
        if motion not in valid_motions:
            motion = "zoom_in"

        t_points = []
        for tp in item.get("timeline_points", [])[:4]:
            yr = str(tp.get("year", "")).strip()
            lbl = str(tp.get("label", "")).strip()
            if yr and lbl:
                t_points.append(TimelinePoint(year=yr, label=lbl[:70]))

        # Fill timeline points from research if LLM omitted them on a timeline scene
        if stype == "timeline" and not t_points:
            t_points = packet.timeline_points[:4]

        scenes.append(
            Scene(
                scene_id=idx,
                scene_type=stype,
                badge=str(item.get("badge") or "ITIHAS + NEWS")[:28].upper(),
                headline=str(item.get("headline") or packet.topic.title[:48])[:62],
                subtext=str(item.get("subtext") or "")[:110],
                narration_hindi=str(item.get("narration_hindi") or "").strip(),
                caption_hinglish=str(item.get("caption_hinglish") or "").strip(),
                image_query=str(item.get("image_query") or (packet.image_queries[0] if packet.image_queries else "")).strip(),
                stat_value=str(item.get("stat_value") or "")[:18],
                stat_label=str(item.get("stat_label") or "")[:42],
                year_tag=str(item.get("year_tag") or packet.topic.year or "")[:14],
                timeline_points=t_points,
                accent=accent,
                camera_motion=motion,
            )
        )

    if not scenes:
        raise ValueError("LLM returned empty scenes list")

    hashtags = [str(h).strip() for h in data.get("hashtags", []) if str(h).strip()]
    if not hashtags:
        hashtags = ["#itihas", "#historyinhindi", "#trendingnews", "#india", "#reelsindia", "#factsinhindi"]

    return ReelStoryboard(
        topic_id=packet.topic.topic_id,
        title=str(data.get("title") or packet.topic.title)[:90],
        category=packet.topic.category,
        hook_text=str(data.get("hook_text") or scenes[0].headline),
        scenes=scenes,
        ig_caption=str(data.get("ig_caption") or f"{packet.topic.title}\n\nIske baare mein aapka kya khayal hai? Comment mein batao!"),
        hashtags=hashtags[:12],
        sources=packet.sources,
        generator=generator,
    )


class ScriptWriter:
    """Generates Hindi voiceover + Hinglish caption Reel storyboards using free LLMs."""

    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    def write(self, packet: ResearchPacket) -> ReelStoryboard:
        prompt = _build_research_prompt(packet, self.config.channel_name)

        if self.config.has_gemini:
            try:
                return self._generate_with_gemini(prompt, packet)
            except Exception as exc:
                print(f"[scriptwriter] Gemini free API failed ({exc}), trying fallback...")

        if self.config.has_groq:
            try:
                return self._generate_with_groq(prompt, packet)
            except Exception as exc:
                print(f"[scriptwriter] Groq free API failed ({exc}), using template fallback...")

        print("[scriptwriter] No LLM API key set — using built-in zero-key template storyboard.")
        print("               (Tip: Add free GEMINI_API_KEY in .env for custom viral Hindi/Hinglish scripts!)")
        return self._generate_template(packet)

    def _generate_with_gemini(self, prompt: str, packet: ResearchPacket) -> ReelStoryboard:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.config.gemini_api_key)
        response = client.models.generate_content(
            model=self.config.gemini_model,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                response_mime_type="application/json",
                temperature=0.7,
            ),
        )
        data = _extract_json(response.text)
        return _parse_storyboard_json(data, packet, generator="gemini")

    def _generate_with_groq(self, prompt: str, packet: ResearchPacket) -> ReelStoryboard:
        resp = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {self.config.groq_api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": self.config.groq_model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.7,
                "response_format": {"type": "json_object"},
            },
            timeout=45,
        )
        resp.raise_for_status()
        content = resp.json()["choices"][0]["message"]["content"]
        data = _extract_json(content)
        return _parse_storyboard_json(data, packet, generator="groq")

    def _generate_template(self, packet: ResearchPacket) -> ReelStoryboard:
        """Zero-key fallback generating a complete Hindi narration + Hinglish caption Reel."""
        topic = packet.topic
        short_title = re.sub(r"^\d{3,4}:\s*", "", topic.title)
        short_title = (short_title[:50] + "...") if len(short_title) > 53 else short_title
        primary_query = packet.image_queries[0] if packet.image_queries else short_title
        secondary_query = packet.image_queries[1] if len(packet.image_queries) > 1 else primary_query
        year = topic.year or (packet.timeline_points[0].year if packet.timeline_points else "AAJ")

        # Keep template crisp, natural, and genuinely informative even offline
        if "isro" in topic.title.lower() or "chandrayaan" in topic.title.lower():
            scenes = [
                Scene(
                    scene_id=1,
                    scene_type="hook",
                    badge="ITIHAS + SPACE",
                    headline="CYCLE SE MOON TAK!",
                    subtext="Bharat ki sabse inspiring space story",
                    narration_hindi="क्या आप जानते हैं? भारत का पहला रॉकेट एक साइकिल पर रखकर लॉन्च पैड तक ले जाया गया था!",
                    caption_hinglish="Kya aap jaante hain? Bharat ka pehla rocket ek cycle par rakhkar launch pad tak le jaya gaya tha!",
                    image_query="ISRO launch rocket India",
                    year_tag="1963",
                    accent="crimson",
                    camera_motion="zoom_in",
                ),
                Scene(
                    scene_id=2,
                    scene_type="news_card",
                    badge="AAJ KI BADI BAAT",
                    headline="DUNIYAA KI TOP SPACE POWER",
                    subtext="Low budget, record-breaking missions",
                    narration_hindi="आज इसरो को दुनिया की सबसे भरोसेमंद और किफ़ायती स्पेस एजेंसी माना जाता है। लेकिन इसकी शुरुआत बेहद सादा थी।",
                    caption_hinglish="Aaj ISRO ko duniya ki sabse bharosemand aur affordable space agency maana jaata hai. Lekin shuruat behad saada thi.",
                    image_query="Indian Space Research Organisation",
                    year_tag="2026",
                    accent="cyan",
                    camera_motion="pan_right",
                ),
                Scene(
                    scene_id=3,
                    scene_type="image",
                    badge="1963 KI SHURUAT",
                    headline="THUMBA LAUNCH STATION",
                    subtext="Ek church bana tha pehla control room",
                    narration_hindi="उन्नीस सौ तिरसठ में केरल के थुंबा गांव में एक छोटे से चर्च को पहला कंट्रोल रूम बनाकर भारत का स्पेस सफ़र शुरू हुआ।",
                    caption_hinglish="1963 mein Kerala ke Thumba gaon mein ek chhote se church ko pehla control room banakar safar shuru hua.",
                    image_query="Vikram Sarabhai Thumba",
                    year_tag="1963",
                    accent="gold",
                    camera_motion="zoom_out",
                ),
                Scene(
                    scene_id=4,
                    scene_type="timeline",
                    badge="HISTORY TIMELINE",
                    headline="SAFAR KE BADE MILESTONES",
                    subtext="Aryabhata se Chandrayaan-3 tak",
                    narration_hindi="देखिए ये टाइमलाइन। उन्नीस सौ पचहत्तर में आर्यभट्ट, दो हज़ार आठ में चंद्रयान वन, और दो हज़ार तेईस में ऐतिहासिक चांद लैंडिंग!",
                    caption_hinglish="Dekhiye ye timeline. 1975 mein Aryabhata, 2008 mein Chandrayaan-1, aur 2023 mein historic Chand landing!",
                    timeline_points=[
                        TimelinePoint("1963", "Thumba se Bharat ka pehla rocket launch"),
                        TimelinePoint("1975", "Aryabhata — pehla Bharatiya satellite"),
                        TimelinePoint("2008", "Chandrayaan-1 ne Chand par paani khoja"),
                        TimelinePoint("2023", "Moon ke South Pole par soft landing!"),
                    ],
                    accent="gold",
                    camera_motion="zoom_in",
                ),
                Scene(
                    scene_id=5,
                    scene_type="fact",
                    badge="SHOCKING FACT",
                    headline="HOLLYWOOD SE BHI SASTA",
                    subtext="Record budget mein Mars aur Moon mission",
                    narration_hindi="चौंकने वाली बात ये है कि चंद्रयान तीन का पूरा बजट कई हॉलीवुड फिल्मों से भी कम था। सिर्फ़ छह सौ पंद्रह करोड़ रुपये!",
                    caption_hinglish="Chaunkne wali baat ye hai ki Chandrayaan-3 ka budget kai Hollywood filmon se bhi kam tha — sirf Rs 615 Crore!",
                    stat_value="Rs 615 Cr",
                    stat_label="CHANDRAYAAN-3 TOTAL BUDGET",
                    year_tag="2023",
                    accent="crimson",
                    camera_motion="zoom_in",
                ),
                Scene(
                    scene_id=6,
                    scene_type="image",
                    badge="GLOBAL RECORD",
                    headline="SOUTH POLE PAR PEHLA DESH",
                    subtext="Bharat ne rach diya naya itihas",
                    narration_hindi="और तेईस अगस्त दो हज़ार तेईस को भारत चांद के साउथ पोल के पास सुरक्षित उतरने वाला दुनिया का पहला देश बन गया।",
                    caption_hinglish="Aur 23 August 2023 ko Bharat Chand ke South Pole ke paas safe land karne wala duniya ka pehla desh bana!",
                    image_query="Chandrayaan-3 lander moon",
                    year_tag="2023",
                    accent="cyan",
                    camera_motion="pan_left",
                ),
                Scene(
                    scene_id=7,
                    scene_type="cta",
                    badge="ROZ NAYI KAHANI",
                    headline="FOLLOW FOR DAILY ITIHAS",
                    subtext="Trending News + History in 60 seconds",
                    narration_hindi="ऐसी ही रोज़ की ट्रेंडिंग न्यूज़ और इतिहास की सच्ची कहानियों के लिए अभी फॉलो करें और कमेंट में अपनी राय बताएं!",
                    caption_hinglish="Aisi hi roz ki trending news aur itihas ki sachchi kahaniyon ke liye abhi FOLLOW karein! Comment mein batao kaisa laga!",
                    accent="gold",
                    camera_motion="zoom_out",
                ),
            ]
        else:
            fact1 = packet.key_facts[0] if packet.key_facts else topic.summary
            fact2 = packet.key_facts[1] if len(packet.key_facts) > 1 else fact1
            t_points = packet.timeline_points[:4] or [
                TimelinePoint(year, short_title[:42]),
                TimelinePoint("TODAY", "Iska asar aaj bhi news mein dikhta hai"),
            ]
            scenes = [
                Scene(
                    scene_id=1,
                    scene_type="hook",
                    badge="ITIHAS + NEWS" if topic.category != "history" else "AAJ KA ITIHAS",
                    headline=short_title.upper()[:40],
                    subtext=f"{year} ki woh kahani jo sabko janni chahiye",
                    narration_hindi=f"क्या आप जानते हैं? आज हम बात कर रहे हैं एक ऐसे ऐतिहासिक और ट्रेंडिंग विषय के बारे में जिसने समय की दिशा बदल दी।",
                    caption_hinglish=f"Kya aap jaante hain? Aaj hum baat kar rahe hain '{short_title}' ki — ek aisi kahani jisne sab badal diya!",
                    image_query=primary_query,
                    year_tag=year,
                    accent="crimson",
                    camera_motion="zoom_in",
                ),
                Scene(
                    scene_id=2,
                    scene_type="news_card",
                    badge="KYU HAI TREND MEIN",
                    headline="AAJ KA SABSE BADA ANGLE",
                    subtext=fact1[:90],
                    narration_hindi="सबसे पहले समझिए कि ये कहानी आज की ख़बरों और इतिहास दोनों में इतनी महत्वपूर्ण क्यों मानी जाती है।",
                    caption_hinglish="Sabse pehle samajhiye ki ye kahani aaj ki khabron aur itihas dono mein itni zaroori kyu hai.",
                    image_query=primary_query,
                    year_tag=year,
                    accent="cyan",
                    camera_motion="pan_right",
                ),
                Scene(
                    scene_id=3,
                    scene_type="image",
                    badge="ASLI KAHANI",
                    headline=f"{year}: TURNING POINT",
                    subtext=fact1[:95],
                    narration_hindi="इतिहास के पन्नों को पलटें तो इस घटना की जड़ें गहरी थीं, और इसके पीछे कई अहम फैसले और बदलाव जुड़े हुए हैं।",
                    caption_hinglish=f"Itihas ke panne paltein: {fact1[:98]}",
                    image_query=primary_query,
                    year_tag=year,
                    accent="gold",
                    camera_motion="zoom_out",
                ),
                Scene(
                    scene_id=4,
                    scene_type="timeline",
                    badge="HISTORY TIMELINE",
                    headline="TIME KA SAFAR",
                    subtext="Key dates & turning points",
                    narration_hindi="चलिए एक नज़र इस पूरी घटना की टाइमलाइन पर डालते हैं कि साल दर साल ये कहानी कैसे आगे बढ़ी।",
                    caption_hinglish="Chaliye ek nazar is poori kahani ki timeline par daalte hain — saal dar saal ye kaise badli.",
                    timeline_points=t_points,
                    accent="gold",
                    camera_motion="zoom_in",
                ),
                Scene(
                    scene_id=5,
                    scene_type="fact",
                    badge="KEY HIGHLIGHT",
                    headline="EK YAADGAAR FACT",
                    subtext=fact2[:90],
                    narration_hindi="ये एक बात इस पूरी घटना को आज के दौर से सीधा जोड़ती है और बताती है कि इतिहास हमें क्यों पढ़ना चाहिए।",
                    caption_hinglish=f"Key Fact: {fact2[:100]}",
                    stat_value=year,
                    stat_label="TURNING POINT YEAR",
                    year_tag=year,
                    accent="crimson",
                    camera_motion="zoom_in",
                ),
                Scene(
                    scene_id=6,
                    scene_type="image",
                    badge="AAJ KA ASAR",
                    headline="MODERN CONNECTION",
                    subtext="Itihas sirf past nahi, future ki chaabi hai",
                    narration_hindi="इतिहास की ऐसी हर बड़ी घटना आज की राजनीति, तकनीक और समाज को समझने में हमारी मदद करती है।",
                    caption_hinglish="Itihas ki aisi har badi ghatna aaj ki duniya, samaj aur news ko samajhne mein madad karti hai.",
                    image_query=secondary_query,
                    year_tag="TODAY",
                    accent="cyan",
                    camera_motion="pan_left",
                ),
                Scene(
                    scene_id=7,
                    scene_type="cta",
                    badge="DAILY EXPLAINER",
                    headline="FOLLOW FOR MORE!",
                    subtext="Daily Hindi + Hinglish History Reels",
                    narration_hindi="अगर आपको यह कहानी पसंद आई हो तो लाइक करें, और रोज़ ऐसे इतिहास और न्यूज़ एक्सप्लेनर के लिए अभी फॉलो करें!",
                    caption_hinglish="Video pasand aayi toh LIKE karein aur roz aisi History + News Reels ke liye abhi FOLLOW karein!",
                    accent="gold",
                    camera_motion="zoom_out",
                ),
            ]

        return ReelStoryboard(
            topic_id=topic.topic_id,
            title=short_title,
            category=topic.category,
            hook_text=scenes[0].headline,
            scenes=scenes,
            ig_caption=(
                f"{topic.title}\n\n"
                f"{topic.summary}\n\n"
                "Aapko is topic ka next part chahiye? Comment mein 'YES' likho!"
            ),
            hashtags=[
                "#itihas", "#historyinhindi", "#trendingnews", "#india",
                "#factsinhindi", "#gk", "#reelsindia", "#knowledge",
            ],
            sources=packet.sources,
            generator="template",
        )
