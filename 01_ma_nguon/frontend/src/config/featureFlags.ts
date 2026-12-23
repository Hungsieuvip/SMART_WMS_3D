/**
 * Centralized frontend feature flags for SmartWMS 3D.
 *
 * All optional ERP/BI/BPM and advanced flags default to `false` (practical WMS core).
 * Enable individually via Vite env variables `VITE_FEATURE_*=true` (e.g. in `.env` or shell).
 */

export type FeatureFlagKey =
  | "FEATURE_PROCUREMENT"
  | "FEATURE_SALES_ORDERS"
  | "FEATURE_WORKFLOWS"
  | "FEATURE_INTELLIGENCE"
  | "FEATURE_TWIN_PLAYBACK"
  | "FEATURE_TWIN_WHATIF"
  | "FEATURE_OPT_ADVANCED";

export type FeatureFlagsMap = Readonly<Record<FeatureFlagKey, boolean>>;

export const ALL_FEATURES_DISABLED: FeatureFlagsMap = Object.freeze({
  FEATURE_PROCUREMENT: false,
  FEATURE_SALES_ORDERS: false,
  FEATURE_WORKFLOWS: false,
  FEATURE_INTELLIGENCE: false,
  FEATURE_TWIN_PLAYBACK: false,
  FEATURE_TWIN_WHATIF: false,
  FEATURE_OPT_ADVANCED: false,
});

export const ALL_FEATURES_ENABLED: FeatureFlagsMap = Object.freeze({
  FEATURE_PROCUREMENT: true,
  FEATURE_SALES_ORDERS: true,
  FEATURE_WORKFLOWS: true,
  FEATURE_INTELLIGENCE: true,
  FEATURE_TWIN_PLAYBACK: true,
  FEATURE_TWIN_WHATIF: true,
  FEATURE_OPT_ADVANCED: true,
});

function parseFlag(raw: unknown): boolean {
  if (typeof raw === "boolean") return raw;
  if (typeof raw === "string") {
    const normalized = raw.trim().toLowerCase();
    return normalized === "true" || normalized === "1" || normalized === "yes";
  }
  return false;
}

export function readFeatureFlags(
  env: Record<string, unknown> = (import.meta.env ?? {}) as Record<string, unknown>,
): FeatureFlagsMap {
  return Object.freeze({
    FEATURE_PROCUREMENT: parseFlag(env.VITE_FEATURE_PROCUREMENT),
    FEATURE_SALES_ORDERS: parseFlag(env.VITE_FEATURE_SALES_ORDERS),
    FEATURE_WORKFLOWS: parseFlag(env.VITE_FEATURE_WORKFLOWS),
    FEATURE_INTELLIGENCE: parseFlag(env.VITE_FEATURE_INTELLIGENCE),
    FEATURE_TWIN_PLAYBACK: parseFlag(env.VITE_FEATURE_TWIN_PLAYBACK),
    FEATURE_TWIN_WHATIF: parseFlag(env.VITE_FEATURE_TWIN_WHATIF),
    FEATURE_OPT_ADVANCED: parseFlag(env.VITE_FEATURE_OPT_ADVANCED),
  });
}

export const FEATURE_FLAGS: FeatureFlagsMap = readFeatureFlags();

export function isFeatureEnabled(
  flag: FeatureFlagKey,
  flags: FeatureFlagsMap = FEATURE_FLAGS,
): boolean {
  return Boolean(flags[flag]);
}

