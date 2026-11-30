import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { api } from './api';
import type { Priority } from './model';

export interface HistoryPoint {
  t: number; // unix seconds, start of the minute
  depth_cm: number | null;
  rise_cm_per_min: number | null;
}

export interface HistoryNode {
  node_id: string;
  name: string;
  hotspot_id: string | null;
  hotspot_name: string | null;
  lat: number | null;
  lon: number | null;
  expected_interval_s: number;
  points: HistoryPoint[];
}

export interface HistorySpot {
  hotspot_id: string;
  name: string;
  lat: number;
  lon: number;
  priority: Priority | null;
  camera: { water_fraction: number; people_in_road_area: number | null; captured_at: string; origin: string } | null;
}

export interface HistoryResponse {
  server_now: string;
  since: string;
  step_s: number;
  nodes: HistoryNode[];
  hotspots: HistorySpot[];
  review_as_of: string | null;
  thresholds: { rule_key: string; label: string; threshold: number; severity: string; enabled: boolean }[];
}

export function useHistory(minutes: number) {
  return useQuery({
    queryKey: ['history', minutes],
    queryFn: () => api<HistoryResponse>(`/history?minutes=${minutes}`),
    refetchInterval: 30_000,
  });
}

/** Every minute that has a reading, oldest first. */
export function timeline(data: HistoryResponse | undefined): number[] {
  if (!data) return [];
  const all = new Set<number>();
  data.nodes.forEach((n) => n.points.forEach((p) => all.add(p.t)));
  return [...all].sort((a, b) => a - b);
}

/** The node's last reading at or before `t` (no reading yet = null). */
export function at(node: HistoryNode, t: number): HistoryPoint | null {
  let found: HistoryPoint | null = null;
  for (const p of node.points) {
    if (p.t > t) break;
    found = p;
  }
  return found;
}

/** A scrubber over a timeline: the chosen index follows "now" until the user moves it; Play steps it. */
export function useScrubber(times: number[], stepMs = 400) {
  const [index, setIndex] = useState<number | null>(null); // null = follow the newest
  const [playing, setPlaying] = useState(false);
  const last = times.length - 1;
  const current = index === null ? last : Math.min(index, last);
  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      setIndex((i) => {
        const next = (i ?? 0) + 1;
        if (next >= last) {
          setPlaying(false);
          return null;
        }
        return next;
      });
    }, stepMs);
    return () => window.clearInterval(id);
  }, [playing, last, stepMs]);
  return useMemo(
    () => ({
      index: current,
      time: times[current] ?? null,
      following: index === null,
      playing,
      set: (i: number) => {
        setPlaying(false);
        setIndex(i >= last ? null : i);
      },
      play: () => {
        if (index === null || current >= last) setIndex(0);
        setPlaying(true);
      },
      pause: () => setPlaying(false),
      live: () => {
        setPlaying(false);
        setIndex(null);
      },
    }),
    [current, times, index, playing, last],
  );
}
