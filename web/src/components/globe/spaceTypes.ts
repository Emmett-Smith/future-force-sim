/** Types for the read-only views API (sim/api/routes_views.py). */
import type { OMMJsonObject } from "satellite.js";

export type ConstellationRole = "isr_eo" | "isr_sar" | "satcom" | "pnt";

export interface ConstellationOut {
  id: string;
  name: string;
  side: string;
  role: ConstellationRole | string;
  color: string;
  altitude_km: number;
  sensor_half_angle_deg: number;
  min_elevation_deg: number;
  notional: boolean;
  satellites: OMMJsonObject[];
}

export interface ConstellationsOut {
  notional: boolean;
  epoch: string;
  pnt_uere_m: number;
  source: string;
  constellations: ConstellationOut[];
}

export interface TerrainProfileOut {
  length_m: number;
  cell_m: number;
  x: number[];
  y: number[];
  distance_m: number[];
  ground_m: (number | null)[];
  obstruction_m: number[];
  landcover: string[];
  water: boolean[];
  k_factor: number;
  earth_radius_m: number;
}
