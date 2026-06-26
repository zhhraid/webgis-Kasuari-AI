"""Mock endpoint analisis custom.

Endpoint ini menyiapkan kontrak `POST /api/analyze` sebelum integrasi GEE/model.
Untuk sementara response dibentuk dari file pre-computed di `data/`.
"""

from __future__ import annotations

import copy
import json
from typing import Annotated

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

from app.core.config import DATA_DIR, FILES

router = APIRouter()


class AnalyzeRequest(BaseModel):
    aoi: Annotated[
        list[float],
        Field(
            min_length=4,
            max_length=4,
            description="[lon_min, lat_min, lon_max, lat_max]",
        ),
    ]
    year_t1: int = Field(ge=2017, le=2026)
    year_t2: int = Field(ge=2017, le=2026)
    min_area_ha: float = Field(default=1.0, ge=0)

    @field_validator("year_t2")
    @classmethod
    def validate_period(cls, value: int, info):
        year_t1 = info.data.get("year_t1")
        if year_t1 is not None and value <= year_t1:
            raise ValueError("year_t2 harus lebih besar dari year_t1")
        return value

    @field_validator("aoi")
    @classmethod
    def validate_aoi(cls, value: list[float]):
        lon_min, lat_min, lon_max, lat_max = value
        if lon_min >= lon_max or lat_min >= lat_max:
            raise ValueError("aoi harus berurutan [lon_min, lat_min, lon_max, lat_max]")
        return value


def _read_json(file_key: str):
    path = DATA_DIR / FILES[file_key]
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"{FILES[file_key]} tidak ditemukan")
    return json.loads(path.read_text(encoding="utf-8"))


def _summarize_features(features: list[dict], year_t1: int, year_t2: int) -> dict:
    per_transition: dict[str, float] = {}
    per_province: dict[str, float] = {}
    total_area = 0.0

    for feature in features:
        props = feature.get("properties", {})
        area = float(props.get("area_ha", 0) or 0)
        transition = props.get("transition_type", "unknown")
        province = props.get("province") or "Tidak diketahui"

        total_area += area
        per_transition[transition] = per_transition.get(transition, 0.0) + area
        per_province[province] = per_province.get(province, 0.0) + area

    return {
        "period_from": year_t1,
        "period_to": year_t2,
        "total_deforestation_ha": round(total_area, 1),
        "n_hotspots": len(features),
        "per_transition_ha": {
            key: round(value, 1)
            for key, value in sorted(per_transition.items())
        },
        "per_province": [
            {"province": province, "deforestation_ha": round(area, 1)}
            for province, area in sorted(per_province.items(), key=lambda item: item[1], reverse=True)
        ],
    }


@router.post("/analyze")
def analyze(request: AnalyzeRequest):
    """Return mock analysis response with the final backend contract shape."""
    fc = _read_json("deforestation")
    legend = _read_json("legend")

    features = []
    for feature in fc.get("features", []):
        props = feature.get("properties", {})
        if float(props.get("area_ha", 0) or 0) < request.min_area_ha:
            continue

        next_feature = copy.deepcopy(feature)
        next_feature.setdefault("properties", {})
        next_feature["properties"]["period_from"] = request.year_t1
        next_feature["properties"]["period_to"] = request.year_t2
        next_feature["properties"]["analysis_mode"] = "mock"
        features.append(next_feature)

    deforestation = {
        "type": "FeatureCollection",
        "name": fc.get("name", "deforestation_mock"),
        "crs": fc.get("crs"),
        "features": features,
        "total": len(features),
    }

    return {
        "status": "mock",
        "message": "Response mock. Belum menjalankan GEE atau model.",
        "request": request.model_dump(),
        "deforestation": deforestation,
        "statistics": _summarize_features(features, request.year_t1, request.year_t2),
        "legend": legend,
    }
