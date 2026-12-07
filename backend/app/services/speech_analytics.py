import re
from typing import Any, Dict, List, Optional

FILLER_PATTERNS = (
    r"\bum+\b",
    r"\buh+\b",
    r"\berm?\b",
    r"\blike\b",
    r"\byou know\b",
    r"\bactually\b",
    r"\bbasically\b",
    r"\bsort of\b",
    r"\bkind of\b",
)


def compute_speech_metrics(
    transcript: str,
    recorded_duration_seconds: Optional[float] = None,
    segments: Optional[List[Dict[str, Any]]] = None,
    local_speaking_seconds: Optional[float] = None,
    structure_score: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Compute measured and approximate communication metrics from transcript,
    Whisper segment timestamps, and browser audio-activity measurements.
    Never claims clinical speech diagnosis or penalizes accents.
    """
    clean_text = (transcript or "").strip()
    words = re.findall(r"[A-Za-z0-9']+", clean_text)
    word_count = len(words)

    segs = [s for s in (segments or []) if isinstance(s, dict)]
    seg_duration = 0.0
    if segs:
        seg_duration = max(float(s.get("end", 0.0) or 0.0) for s in segs)

    total_duration = float(recorded_duration_seconds or 0.0)
    if total_duration <= 0 and seg_duration > 0:
        total_duration = seg_duration
    total_duration = round(max(total_duration, 0.0), 2)

    # Speaking duration & silence/pauses from segment timestamps or local audio meter
    extended_pauses_count = 0
    silence_duration = 0.0
    speaking_duration = 0.0
    timing_source = "unavailable"

    if segs:
        timing_source = "whisper_segments"
        active_seg_time = 0.0
        prev_end = 0.0
        for seg in sorted(segs, key=lambda x: float(x.get("start", 0.0) or 0.0)):
            start = max(float(seg.get("start", 0.0) or 0.0), 0.0)
            end = max(float(seg.get("end", start) or start), start)
            active_seg_time += max(end - start, 0.0)
            gap = start - prev_end
            if prev_end > 0 and gap >= 1.5:
                extended_pauses_count += 1
                silence_duration += gap
            prev_end = max(prev_end, end)
        speaking_duration = round(min(active_seg_time, total_duration or active_seg_time), 2)
        if total_duration > speaking_duration:
            silence_duration = round(max(total_duration - speaking_duration, silence_duration), 2)
        else:
            silence_duration = round(silence_duration, 2)
    elif local_speaking_seconds is not None and total_duration > 0:
        timing_source = "browser_audio_activity"
        speaking_duration = round(min(max(float(local_speaking_seconds), 0.0), total_duration), 2)
        silence_duration = round(max(total_duration - speaking_duration, 0.0), 2)
    elif total_duration > 0:
        timing_source = "recording_wall_clock"
        speaking_duration = total_duration

    effective_minutes = (speaking_duration if speaking_duration > 0 else total_duration) / 60.0
    words_per_minute = round(word_count / effective_minutes, 1) if effective_minutes > 0.03 and word_count > 0 else 0.0

    # Immediate word repetitions (e.g. "the the", "is is")
    repeated_words_count = 0
    lower_words = [w.lower() for w in words]
    for idx in range(1, len(lower_words)):
        if lower_words[idx] == lower_words[idx - 1] and len(lower_words[idx]) > 1:
            repeated_words_count += 1

    # Approximate filler words (Whisper may normalize some fillers out)
    lower_text = clean_text.lower()
    filler_words_count = 0
    for pattern in FILLER_PATTERNS:
        filler_words_count += len(re.findall(pattern, lower_text))

    # Incomplete sentences heuristic (fragments under 3 words or trailing ellipsis)
    sentences = [s.strip() for s in re.split(r"[.!?]+", clean_text) if s.strip()]
    incomplete_sentences_count = sum(1 for s in sentences if len(s.split()) < 3)
    if clean_text.endswith("..."):
        incomplete_sentences_count += 1

    # Constructive, non-diagnostic communication feedback
    feedback: List[str] = []
    if word_count < 12:
        feedback.append("Expand your answer into definition, core explanation, and a concrete example.")
    elif words_per_minute > 175:
        feedback.append("Consider speaking at a slightly steadier pace so technical details remain easy to follow.")
    elif 0 < words_per_minute < 95 and word_count >= 15:
        feedback.append("Practicing key explanations aloud can help build a more fluent, conversational pace.")
    elif words_per_minute >= 95:
        feedback.append("Your speaking pace is clear and well-suited for technical interviews.")

    if repeated_words_count >= 2:
        feedback.append("Reduce unnecessary repeated words by pausing briefly before starting a new point.")
    if filler_words_count >= 3:
        feedback.append("Replace filler phrases with a brief pause while organizing your next thought.")
    if structure_score is not None and structure_score < 65:
        feedback.append("Try organizing your answer into problem context, approach, and outcome.")
    if not feedback:
        feedback.append("Clear delivery; continue practicing concise technical examples.")

    limitations = (
        "Speech-to-text models may normalize fillers or hesitations; filler-word and pause counts "
        "are approximate indicators rather than clinical or diagnostic measurements."
    )

    return {
        "word_count": word_count,
        "total_duration_seconds": total_duration,
        "speaking_duration_seconds": speaking_duration,
        "silence_duration_seconds": silence_duration,
        "words_per_minute": words_per_minute,
        "extended_pauses_count": extended_pauses_count,
        "repeated_words_count": repeated_words_count,
        "filler_words_count": filler_words_count,
        "filler_words_approximate": True,
        "incomplete_sentences_count": incomplete_sentences_count,
        "timing_source": timing_source,
        "communication_feedback": feedback,
        "limitations": limitations,
    }
