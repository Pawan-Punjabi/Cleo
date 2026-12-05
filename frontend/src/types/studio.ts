export interface PaletteData {
  dominant_hex?: string;
  accent_hex?: string;
  background_gradient?: string[];
  recommended_text_color?: string;
  palette?: string[];
}

export interface ProductBbox {
  x?: number;
  y?: number;
  w?: number;
  h?: number;
  gaze_direction?: string;
}

export interface IngestData {
  product_name?: string;
  offer_objective?: string;
  product_description?: string;
  raw_image_path?: string | null;
  clean_image_path?: string | null;
  raw_image_paths?: string[];
  clean_image_paths?: string[];
  clean_image_url?: string;
  raw_image_urls?: string[];
  clean_image_urls?: string[];
  palette_data?: PaletteData;
  product_bbox?: ProductBbox;
}

export interface AdData {
  run_id?: string;
  image_prompt?: string;
  product_name?: string;
  active_variant?: string;
  is_approved?: boolean;
  raw_image_paths?: string[];
  clean_image_paths?: string[];
  palette_data?: PaletteData;
  product_bbox?: ProductBbox;
  rendered_images?: Record<string, string>;
  rendered_image_urls?: Record<string, string>;
}

export interface GenerateAdDirectInput {
  product_name?: string;
  offer_objective?: string;
  product_description?: string;
  staging_archetype?: string;
  image_model?: string;
  image_prompt?: string;
  raw_image_path?: string | null;
  clean_image_path?: string | null;
  raw_image_paths?: string[];
  clean_image_paths?: string[];
  poster_type?: string;
  design_style?: string;
  color_theme?: string;
  custom_hex?: string;
  copy_layout?: string;
  mood_tags?: string[];
  aspect_ratio?: string;
  palette_data?: PaletteData;
  product_bbox?: ProductBbox;
}

/** Resolves image path arrays with fallback from array -> single path across multiple sources. */
export function resolveImagePaths(
  sources: Array<{ paths?: string[]; single?: string | null } | undefined | null>
): string[] {
  for (const src of sources) {
    if (src?.paths && src.paths.length > 0) return src.paths;
  }
  for (const src of sources) {
    if (src?.single) return [src.single];
  }
  return [];
}
