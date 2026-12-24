/**
 * Starting while the backend is asleep. The hosted app's pages come from a static host, so they open at once, while
 * the backend scales to zero and can take a minute to answer. This module waits through that, says what is happening,
 * and reads the public sign-in settings the static host publishes so that sign-in need not wait.
 */
import { useEffect, useState } from "react";
import { ApiError } from "@/general/frontend/backend_api/client";
import type { ConfigOut } from "@/general/frontend/backend_api/types";
import { PRODUCT_NAME } from "@/general/frontend/product";
import { BrandMark } from "@/general/frontend/ui/display/BrandMark";
import { Loading } from "@/general/frontend/ui/layout/States";
import { useTheme } from "@/general/frontend/ui/layout/theme";
import "./waking.css";

/** An ordinary start answers well inside this; only a longer one is worth explaining. */
const SLOW_MS = 1_500;
/** Longer than the slowest start seen in production, so giving up means something is wrong. */
const LIMIT_MS = 180_000;
const PAUSE_MS = 2_000;
/** What the host in front of a sleeping backend answers: too many requests queued, no instance yet, timed out. */
const ASLEEP = new Set([429, 502, 503, 504]);

/**
 * Ask again for as long as the backend is still starting. Any other failure is thrown at once, under the app's
 * ordinary retry rule. Past the limit it throws a 408, which that rule does not retry: the wait is already over.
 */
export async function whenAwake<T>(read: () => Promise<T>, deadline = Date.now() + LIMIT_MS): Promise<T> {
  try {
    return await read();
  } catch (error) {
    if (!(error instanceof ApiError && ASLEEP.has(error.status))) throw error;
    if (Date.now() >= deadline) {
      throw new ApiError(408, "The server is taking much longer than usual to wake up. Try again shortly.");
    }
  }
  await new Promise<void>((resolve) => {
    setTimeout(resolve, PAUSE_MS);
  });
  return whenAwake(read, deadline);
}

/**
 * The settings published in the page (`<script type="application/json" id="boot-config">`), or null when there are
 * none, as in development and self-hosting. Only Firebase sign-in can start from them. They cannot know whether this
 * browser holds a delegated session, so the app itself still waits for `/api/config`.
 */
export function publishedConfig(): ConfigOut | null {
  const text = document.querySelector("#boot-config")?.textContent;
  if (!text) return null;
  try {
    const config = JSON.parse(text) as Partial<ConfigOut> | null;
    return config?.auth_mode === "firebase" && config.firebase?.api_key ? (config as ConfigOut) : null;
  } catch {
    return null;
  }
}

/** True once `waiting` has lasted long enough to explain. */
export function useSlow(waiting: boolean): boolean {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(() => setSlow(true), SLOW_MS);
    return () => {
      clearTimeout(timer);
      setSlow(false);
    };
  }, [waiting]);
  return waiting && slow;
}

/** The page while the backend starts: a plain start at first, then what is taking so long. */
export function Starting({ slow }: { slow: boolean }) {
  // The Shell, which otherwise applies the remembered theme, is not mounted yet, and this can stay up for a minute.
  useTheme();
  if (!slow) {
    return (
      <div className="boot">
        <Loading compact label={`Starting ${PRODUCT_NAME}`} />
      </div>
    );
  }
  return (
    <main className="boot">
      <div className="waking">
        <BrandMark height={48} />
        <Loading compact label={`Waking up ${PRODUCT_NAME}`} />
        <p className="waking-note">
          It goes to sleep when nobody is using it. This usually takes under a minute, and the page will open by itself.
        </p>
      </div>
    </main>
  );
}
