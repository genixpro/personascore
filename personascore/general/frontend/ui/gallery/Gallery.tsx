import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { UNSAFE_PortalProvider } from "react-aria";
import type { Key } from "react-aria-components";
import { PRODUCT_NAME } from "@/general/frontend/product";
import { Segmented, ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { anchor, type ExampleSet } from "./examples";
import "./Gallery.css";

/** Every `<Name>.examples.tsx` in the kit, found at build time. */
const modules = import.meta.glob<{ default: ExampleSet }>("../**/*.examples.tsx", { eager: true });

// Kit folders in the order a reader meets them: the small parts first, whole screens last.
const GROUP_ORDER = ["controls", "forms", "collections", "overlays", "layout", "display", "paper", "screen"];

/** The example sets, ordered by kit folder, then by name. */
export function exampleSets(): ExampleSet[] {
  return Object.values(modules)
    .map((m) => m.default)
    .sort(
      (a, b) => GROUP_ORDER.indexOf(a.group) - GROUP_ORDER.indexOf(b.group) || a.component.localeCompare(b.component),
    );
}

type Width = "wide" | "phone";
type Themes = "both" | "light" | "dark";

/**
 * The UI kit's gallery (/__ui, development only): every kit component in each of its states, in the
 * light and dark themes, at full width or a phone's. Each example sits in a frame that is its own
 * `main` container, so the components' container queries respond to the frame's width.
 */
export function Gallery() {
  const sets = exampleSets();
  // ?width=phone and ?theme=light|dark open the gallery on that view (the screenshot checks use them).
  const [params] = useSearchParams();
  const [width, setWidth] = useState<Width>(params.get("width") === "phone" ? "phone" : "wide");
  // An initializer function, so the URL is read once on mount; after that the buttons own the view.
  const [themes, setThemes] = useState<Themes>(() => {
    const t = params.get("theme");
    return t === "light" || t === "dark" ? t : "both";
  });
  // Set here because the gallery has no ScreenHeader, which names every app page in the browser tab.
  useEffect(() => {
    document.title = `UI kit · ${PRODUCT_NAME}`;
  }, []);
  // The themes each example is drawn in, side by side when both are shown.
  const shown: ("light" | "dark")[] = themes === "both" ? ["light", "dark"] : [themes];
  const [lightOverlays, setLightOverlays] = useState<HTMLDivElement | null>(null);
  const [darkOverlays, setDarkOverlays] = useState<HTMLDivElement | null>(null);

  return (
    <div className="gallery" data-ps-theme="light">
      <a className="skip-link" href="#main">
        Skip to examples
      </a>
      <nav className="gallery-index" aria-label="Components">
        <Stack gap="md">
          <Heading level={1} size="lg">
            UI kit
          </Heading>
          {Object.entries(groupBy(sets)).map(([group, items]) => (
            <Stack key={group} gap="2xs">
              <Text size="xs" tone="muted" weight="semibold">
                {group}
              </Text>
              {items.map((s) => (
                <a key={s.component} href={`#${anchor(s)}`}>
                  {s.component}
                </a>
              ))}
            </Stack>
          ))}
        </Stack>
      </nav>
      <main className="gallery-main" id="main" tabIndex={-1}>
        <Stack gap="xl">
          <Inline gap="lg" className="gallery-controls">
            <Segmented aria-label="Width" value={width} onChange={(v: Key | null) => setWidth((v as Width) ?? "wide")}>
              <ToggleButton id="wide">Full width</ToggleButton>
              <ToggleButton id="phone">Phone (375px)</ToggleButton>
            </Segmented>
            <Segmented
              aria-label="Theme"
              value={themes}
              onChange={(v: Key | null) => setThemes((v as Themes) ?? "both")}
            >
              <ToggleButton id="both">Light and dark</ToggleButton>
              <ToggleButton id="light">Light</ToggleButton>
              <ToggleButton id="dark">Dark</ToggleButton>
            </Segmented>
            <Text size="xs" tone="muted">
              {sets.reduce((n, s) => n + s.examples.length, 0)} examples of {sets.length} components
            </Text>
          </Inline>
          {sets.map((set) => (
            <section key={set.component} id={anchor(set)} className="gallery-set" aria-labelledby={`${anchor(set)}-h`}>
              <Stack gap="md">
                <Stack gap="2xs">
                  <Heading level={2} size="xl" id={`${anchor(set)}-h`}>
                    {set.component}
                  </Heading>
                  <Text as="p" tone="muted">
                    {set.description} <Text size="xs">({set.group})</Text>
                  </Text>
                </Stack>
                {set.examples.map((ex) => (
                  <Section key={ex.name} title={ex.name} level={3} note={ex.note} gap="xs">
                    <div className="gallery-frames" data-themes={shown.length}>
                      {shown.map((theme) => (
                        <div
                          key={theme}
                          className="gallery-frame"
                          data-ps-theme={theme}
                          data-width={width}
                          data-example={`${set.component} / ${ex.name} / ${theme}`}
                        >
                          <UNSAFE_PortalProvider getContainer={() => (theme === "dark" ? darkOverlays : lightOverlays)}>
                            {ex.render()}
                          </UNSAFE_PortalProvider>
                        </div>
                      ))}
                    </div>
                  </Section>
                ))}
              </Stack>
            </section>
          ))}
        </Stack>
      </main>
      {/* Outside the preview containers, fixed overlays cover the window and inherit their example's tokens. */}
      <div className="gallery-overlays" data-ps-theme="light" ref={setLightOverlays} />
      <div className="gallery-overlays" data-ps-theme="dark" ref={setDarkOverlays} />
    </div>
  );
}

/** The sets by kit folder; insertion order keeps the sorted order of `sets` for the index. */
function groupBy(sets: ExampleSet[]): Record<string, ExampleSet[]> {
  const out: Record<string, ExampleSet[]> = {};
  for (const s of sets) (out[s.group] ??= []).push(s);
  return out;
}
