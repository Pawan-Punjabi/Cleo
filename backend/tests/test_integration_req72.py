"""REQ-7.2 AC2: Integration test - ingest -> generate end to end."""
from __future__ import annotations

import io
import json
import os
import tempfile

from PIL import Image


def test_ingest_generate_end_to_end_creates_four_renders_and_compliance(client, renders_dir):
    # Create a simple test image
    im = Image.new("RGBA", (200, 200), (100, 100, 200, 255))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    buf.seek(0)
    files = {"files": ("test.png", buf, "image/png")}

    ingest_res = client.post(
        "/api/ingest-product",
        data={"product_name": "Test Product", "offer_objective": "Sale 20%"},
        files=files,
    )
    assert ingest_res.status_code == 200

    gen_res = client.post(
        "/api/generate-ad",
        json={
            "product_name": "Test Product",
            "offer_objective": "Sale 20%",
            "product_description": "A test product",
            "palette_data": ingest_res.json().get("palette_data", {}),
            "product_bbox": ingest_res.json().get("product_bbox", {}),
            "active_variant": "A",
        },
    )
    assert gen_res.status_code == 200
    body = gen_res.json()

    # REQ-7.2 AC2 assertions
    assert body["run_id"].startswith("run_")
    assert set(body["rendered_image_urls"].keys()) == {"1:1", "9:16", "16:9", "A4"}
    assert set(body["rendered_images"].keys()) == {"1:1", "9:16", "16:9", "A4"}

    assert "compliance_report" in body
    assert "overall_quality_score" in body
    assert "iteration_count" in body
    assert "is_approved" in body
    assert body["iteration_count"] >= 1
    assert body["iteration_count"] <= 3  # bounded loop
    assert "self_correction_logs" in body

    run_dir = renders_dir / body["run_id"]
    for ratio in ["1:1", "9:16", "16:9", "A4"]:
        stem = ratio.replace(":", "-")
        # D-7: renders are iteration-scoped (static/renders/{run_id}/iter{N}/).
        assert (run_dir / "iter1" / f"{stem}.png").is_file()

    manifest = json.loads((run_dir / "manifest.json").read_text("utf-8"))
    assert manifest["run_id"] == body["run_id"]
    assert "compliance_report" in manifest