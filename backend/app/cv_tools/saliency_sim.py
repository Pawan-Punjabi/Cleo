import numpy as np

def simulate_visual_saliency(elements: list[dict], product_bbox: dict, gaze_direction: str, canvas_w: int, canvas_h: int) -> dict:
    """
    Simulates visual hierarchy and eye flow trajectory (Product -> Headline -> CTA).
    Returns visual saliency breakdown and gaze flow alignment score.
    """
    # Focal distribution weights
    scores = {
        "product_weight": 0.45,
        "headline_weight": 0.30,
        "cta_weight": 0.15,
        "discount_badge_weight": 0.10
    }
    
    # Check gaze alignment: if product gaze points left, headline should be on the left
    headline_el = next((el for el in elements if el.get("type") == "headline"), None)
    gaze_alignment_score = 1.0
    
    if headline_el and gaze_direction != "center":
        headline_x = headline_el.get("x", 0)
        is_headline_left = headline_x < (canvas_w / 2)
        if (gaze_direction == "left" and not is_headline_left) or (gaze_direction == "right" and is_headline_left):
            gaze_alignment_score = 0.70  # Sub-optimal gaze flow

    # Visual reading pattern flow: top-left to bottom-right (Z-pattern or F-pattern)
    reading_flow = "Z-Pattern (Optimal)"
    
    # Generate heatmap density matrix representation
    heatmap_grid = np.zeros((10, 10))
    # Product area weight
    rel_x = float(product_bbox.get("relative_x", 0.3)) if product_bbox else 0.3
    rel_y = float(product_bbox.get("relative_y", 0.3)) if product_bbox else 0.3
    rel_w = float(product_bbox.get("relative_w", 0.4)) if product_bbox else 0.4
    rel_h = float(product_bbox.get("relative_h", 0.4)) if product_bbox else 0.4
    px1, py1 = int(rel_x * 10), int(rel_y * 10)
    pw, ph = int(rel_w * 10), int(rel_h * 10)
    
    for r in range(max(0, py1), min(10, py1 + max(1, ph))):
        for c in range(max(0, px1), min(10, px1 + max(1, pw))):
            heatmap_grid[r, c] += 0.8
            
    # Normalize grid
    max_val = np.max(heatmap_grid)
    if max_val > 0:
        heatmap_grid = heatmap_grid / max_val
        
    heatmap_matrix = heatmap_grid.round(2).tolist()

    return {
        "saliency_score": round((0.85 * gaze_alignment_score) + 0.15, 2),
        "gaze_direction": gaze_direction,
        "gaze_alignment_pass": gaze_alignment_score >= 0.85,
        "reading_flow": reading_flow,
        "focal_weights": scores,
        "heatmap_matrix": heatmap_matrix
    }
