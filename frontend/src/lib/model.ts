// Results from the AI team's model service, as the backend stores them (backend/app/api/model.py).
import { useQuery } from '@tanstack/react-query';
import { api } from './api';

export const PRIORITIES = ['water_evidence', 'model_watch', 'weather_watch', 'check_inputs', 'monitor'] as const;
export type Priority = (typeof PRIORITIES)[number];

export interface ReviewSite {
  rank: number;
  hotspot_id: string;
  site_id: string;
  name: string;
  known_hotspot: boolean;
  priority: Priority;
  action: string;
  reasons: string[];
  rain: {
    status: string;
    method: string;
    last_hour_rain_mm: number | null;
    estimated_last_hour_rain_mm: number | null;
    last_180m_rain_mm: number | null;
    estimated_last_180m_rain_mm: number | null;
    next_hour_rain_mm: number | null;
    model_score: number | null;
  };
  camera: {
    status: string;
    water_fraction: number | null;
    captured_at?: string;
    people_count?: number;
    people_in_road_area?: number;
  };
  flood_risk_model: {
    status: string;
    ranking_score: number | null;
    review_threshold?: number;
    site_effect?: 'learned_for_this_site' | 'global_fallback';
    missing_inputs?: string[];
  };
  forecast_error?: string | null;
}

export interface ModelReview {
  id: number;
  received_at: string;
  as_of: string;
  valid_through: string | null;
  trigger: 'schedule' | 'manual' | 'simulated';
  flood_model_status: string | null;
  flood_model_provenance: {
    trained_at?: string;
    training_rows?: number;
    training_flood_onsets?: number;
    training_events?: number;
    data_kind?: string;
  } | null;
  thresholds_note: string | null;
  priorities: ReviewSite[];
}

export interface ReviewResponse {
  server_now: string;
  configured: boolean;
  refresh_s: number;
  last_error: { at: string; code: string; message: string } | null;
  review: ModelReview | null;
}

export interface CameraCheck {
  id: number;
  received_at: string;
  hotspot_id: string | null;
  hotspot_name: string | null;
  source: 'camera' | 'upload';
  captured_at: string | null;
  road_percent: number;
  model_version: string;
  status: string;
  region: string;
  water_fraction: number;
  image_size: [number, number] | null;
  people: {
    status: string;
    model: string | null;
    count: number | null;
    count_low: number | null;
    count_high: number | null;
    in_road_area: number | null;
  };
  origin: string;
}

export interface CameraCheckResult {
  check: CameraCheck;
  overlay_jpeg_base64: string | null;
}

export function useModelReview() {
  return useQuery({
    queryKey: ['model-review'],
    queryFn: () => api<ReviewResponse>('/model/review'),
    refetchInterval: 60_000,
  });
}

export function useCameraChecks() {
  return useQuery({ queryKey: ['camera-checks'], queryFn: () => api<{ server_now: string; checks: CameraCheck[] }>('/camera-checks') });
}

/** The model's own label for its flood-risk model, shown next to every score (API_GUIDE "Rules for the dashboard"). */
export function modelLabelKey(status: string | null | undefined): string {
  switch (status) {
    case 'loaded_weak_label_demo_model':
      return 'model.kind.weak';
    case 'loaded_simulated_pipeline_model':
      return 'model.kind.simulated';
    case 'loaded_historical_model':
      return 'model.kind.historical';
    default:
      return 'model.kind.none';
  }
}

/** Last-hour rain: the gauge when there is one, else the weather model's estimate. */
export function lastHourRain(site: ReviewSite): { mm: number | null; gauge: boolean } {
  if (site.rain.last_hour_rain_mm !== null) return { mm: site.rain.last_hour_rain_mm, gauge: true };
  return { mm: site.rain.estimated_last_hour_rain_mm, gauge: false };
}
