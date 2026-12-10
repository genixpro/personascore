/**
 * Vite and Vitest configuration for the web app. The app's entry (index.html, main.tsx) lives in this folder, while
 * its sources live in every personascore/<module>/frontend/ and the manifests at the repository root, so the root,
 * the environment folder, the `@` alias and the build output are all set explicitly here.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import react from "@vitejs/plugin-react";
import { parse as parseToml } from "smol-toml";
import { loadEnv } from "vite";
import { defineConfig } from "vitest/config";

/** The web app's entry folder (index.html, main.tsx); sources live in every personascore/<module>/frontend/. */
const here = import.meta.dirname;
const repoRoot = resolve(here, "../../..");

/** The ports the dev servers use when the environment names none: the API's and the web app's. */
const DEFAULT_PORTS = { api: 8470, web: 5470 };

/**
 * The test tags, read from test-tags.toml at the repository root: the one registry pytest uses too. Each becomes
 * a Vitest tag definition; a tag's `vitest_timeout_ms` becomes the timeout of every test carrying it (Vitest
 * applies a tag's test options to its tests).
 */
function testTags(): { name: string; description: string; timeout?: number }[] {
  const registry = parseToml(readFileSync(resolve(repoRoot, "test-tags.toml"), "utf8")) as {
    tags: Record<string, { description: string; vitest_timeout_ms?: number }>;
  };
  return Object.entries(registry.tags).map(([name, tag]) => {
    const definition: { name: string; description: string; timeout?: number } = { name, description: tag.description };
    // Only tags that set a timeout carry one; the rest keep Vitest's default.
    if (tag.vitest_timeout_ms !== undefined) definition.timeout = tag.vitest_timeout_ms;
    return definition;
  });
}

/**
 * The dev server's ports: PSCORE_WEB_PORT for the web app and PSCORE_API_PORT for the API its `/api` calls are
 * forwarded to. A variable set in the shell (by the dev CLI, for one) wins over the repository's .env, which wins
 * over the defaults. A value that is not a number falls back to the default rather than failing the start.
 */
function devPorts(mode: string): { api: number; web: number } {
  // The "PSCORE_" prefix: loadEnv returns only variables starting with it, from .env files and from process.env
  // (process.env taking precedence), so nothing else in the .env file is read here.
  const env = loadEnv(mode, repoRoot, "PSCORE_");
  return {
    api: Number(env.PSCORE_API_PORT) || DEFAULT_PORTS.api,
    web: Number(env.PSCORE_WEB_PORT) || DEFAULT_PORTS.web,
  };
}

export default defineConfig(({ command, mode }) => {
  // Only the dev server and the preview need real ports; tests and builds skip the lookup.
  const ports = command === "serve" && !process.env.VITEST ? devPorts(mode) : DEFAULT_PORTS;
  // The app calls a same-origin /api, so in dev (and in a local preview of a build) Vite forwards it to the API.
  const backend = { target: `http://127.0.0.1:${ports.api}`, changeOrigin: true };
  const proxy = {
    "/api": backend,
    "/developers": backend,
    "/.well-known/oauth-": backend,
    "/authorize": backend,
    "/token": backend,
    "/register": backend,
    "/revoke": backend,
  };
  return {
    root: here,
    envDir: repoRoot, // VITE_* variables are read from the repository's .env, not from this folder
    plugins: [react()],
    // `@/` is the personascore/ folder, so imports read by module: "@/general/frontend/ui/layout/Page".
    resolve: { alias: { "@": resolve(repoRoot, "personascore") } },
    server: {
      port: ports.web,
      proxy,
      // Sources live across personascore/*/frontend and node_modules at the root, outside `root`; let Vite serve them.
      fs: { allow: [repoRoot] },
    },
    preview: { port: ports.web, proxy },
    build: {
      license: { fileName: "third-party-licenses.md" },
      outDir: resolve(repoRoot, "dist"),
      emptyOutDir: true,
      sourcemap: false,
    },
    test: {
      environment: "node",
      // Tests live beside the code they test: <name>_test.ts next to <name>.ts, in any module.
      dir: resolve(repoRoot, "personascore"),
      include: ["**/frontend/**/*_test.{ts,tsx}"],
      // Tags come from test-tags.toml; strictTags (Vitest's default, stated here) fails a test whose tag the
      // registry does not define, as --strict-markers does for pytest. Read only under Vitest: a release image's
      // web build may copy personascore/ without the repository's root files.
      tags: process.env.VITEST ? testTags() : [],
      strictTags: true,
    },
  };
});
