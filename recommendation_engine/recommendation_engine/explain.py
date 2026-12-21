from typing import Any, Dict, List, Optional

from .i18n import tr
from .models import FEE_FREE, FEE_PAID, FEE_UNKNOWN, FEE_USUALLY_NONE, Place
from .taxonomy import Taxonomy


def _format_number(value: float) -> str:
    return f"{value:g}"


def fee_to_dict(place: Place, language: str) -> Dict[str, Any]:
    fee = place.entry_fee
    if fee.status == FEE_FREE:
        text = tr("fee_free", language)
    elif fee.status == FEE_USUALLY_NONE:
        text = tr("fee_usually_none", language)
    elif fee.status == FEE_PAID:
        text = tr("fee_paid", language, amount=_format_number(fee.amount_jd))
    else:
        text = tr("fee_unknown", language)
    return {"status": fee.status, "amount_jd": fee.amount_jd, "raw": fee.raw, "text": text}


def build_reasons(
    place: Place,
    details: Dict[str, Any],
    taxonomy: Taxonomy,
    language: str,
    radius_km: Optional[float],
) -> List[Dict[str, Any]]:
    reasons: List[Dict[str, Any]] = []

    matched = details.get("matched", [])
    if matched:
        for item in matched[:3]:
            via_label = (
                taxonomy.category_label(item["via_value"], language)
                if item["via_type"] == "category"
                else taxonomy.tag_label(item["via_value"], language)
            )
            code = "interest_match_category" if item["via_type"] == "category" else "interest_match_tag"
            reasons.append({
                "code": "interest_match",
                "text": tr(code, language, interest=taxonomy.label(item["interest"], language), via=via_label),
                "data": {
                    "interest": item["interest"],
                    "match": round(item["match"], 3),
                    "via_type": item["via_type"],
                    "via_value": item["via_value"],
                    "role": item["role"],
                },
            })
    elif details.get("cold_start"):
        reasons.append({"code": "cold_start", "text": tr("cold_start_reason", language), "data": {}})

    if place.rating is not None and place.review_count is not None:
        reasons.append({
            "code": "rating",
            "text": tr("rating", language, rating=_format_number(place.rating), reviews=f"{place.review_count:,}"),
            "data": {"rating": place.rating, "review_count": place.review_count},
        })
    elif place.rating is not None:
        reasons.append({
            "code": "rating",
            "text": tr("rating_no_reviews", language, rating=_format_number(place.rating)),
            "data": {"rating": place.rating, "review_count": None},
        })
    else:
        reasons.append({"code": "rating_missing", "text": tr("rating_missing", language), "data": {}})

    fee = fee_to_dict(place, language)
    reasons.append({"code": "entry_fee", "text": fee["text"], "data": {"status": fee["status"], "amount_jd": fee["amount_jd"]}})

    distance = details.get("distance_km")
    if distance is not None:
        if radius_km:
            text = tr("distance_in_radius", language, distance=f"{distance:.1f}", radius=_format_number(radius_km))
        else:
            text = tr("distance", language, distance=f"{distance:.1f}")
        reasons.append({"code": "distance", "text": text, "data": {"distance_km": round(distance, 3)}})

    open_status = details.get("open_status", "not_requested")
    if open_status is True:
        reasons.append({"code": "open", "text": tr("open_yes", language), "data": {"open": True}})
    elif open_status is None:
        reasons.append({"code": "open_unknown", "text": tr("open_unknown", language), "data": {"open": None}})

    if details.get("feedback_boost"):
        reasons.append({"code": "feedback_boost", "text": tr("feedback_boost", language), "data": {}})
    if details.get("feedback_penalty"):
        reasons.append({"code": "feedback_penalty", "text": tr("feedback_penalty", language), "data": {}})
    return reasons


def format_place(
    rank: int,
    place: Place,
    score: float,
    details: Dict[str, Any],
    taxonomy: Taxonomy,
    language: str,
    radius_km: Optional[float],
) -> Dict[str, Any]:
    reasons = build_reasons(place, details, taxonomy, language, radius_km)
    separator = "؛ " if language == "ar" else "; "
    data_gaps = []
    if place.rating is None:
        data_gaps.append("rating")
    if place.entry_fee.status == FEE_UNKNOWN:
        data_gaps.append("entry_fee")
    if not place.hours.any_known:
        data_gaps.append("hours")
    if not place.has_coordinates:
        data_gaps.append("coordinates")

    out: Dict[str, Any] = {
        "rank": rank,
        "place_id": place.place_id,
        "name": place.display_name(language),
        "name_ar": place.name_ar,
        "name_en": place.name_en,
        "categories": list(place.categories),
        "tags": list(place.tags),
        "score": round(score, 4),
        "score_breakdown": details.get("breakdown", {}),
        "matched_interests": [
            {
                "interest": m["interest"],
                "label": taxonomy.label(m["interest"], language),
                "match": round(m["match"], 3),
                "via": {"type": m["via_type"], "value": m["via_value"]},
                "role": m["role"],
            }
            for m in details.get("matched", [])
        ],
        "rating": place.rating,
        "review_count": place.review_count,
        "price_level": place.price_level,
        "entry_fee": fee_to_dict(place, language),
        "estimated_spend": place.estimated_spend,
        "address": place.address,
        "latitude": place.latitude,
        "longitude": place.longitude,
        "maps_url": place.maps_url,
        "phone": place.phone,
        "website": place.website,
        "distance_km": None if details.get("distance_km") is None else round(details["distance_km"], 3),
        "reasons": reasons,
        "explanation": separator.join(r["text"] for r in reasons),
        "data_gaps": data_gaps,
    }
    if "open_status" in details:
        out["open_at_requested_time"] = details["open_status"]
        out["hours_that_day"] = details.get("hours_raw")
    return out
