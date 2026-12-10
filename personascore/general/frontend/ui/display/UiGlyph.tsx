/** Small navigation and utility glyphs on a 16px monoline grid, named by what they draw, not by where they are used. */
import "./UiGlyph.css";

const paths = {
  back: "M13 8H3m4-4L3 8l4 4",
  forward: "M3 8h10M9 4l4 4-4 4",
  external: "M9 3h4v4m0-4L7.5 8.5M6.5 4.5H3V13h8.5V9.5",
  edit: "M2.5 13.5 3.3 10l7.2-7.2a1.4 1.4 0 0 1 2 0l.7.7a1.4 1.4 0 0 1 0 2L6 12.7ZM9.3 4l2.7 2.7",
  trash: "M2.5 4.5h11M6 4.5V2.8h4v1.7M4 4.5l.6 8.7h6.8l.6-8.7M6.7 7v3.7M9.3 7v3.7",
  briefcase: "M2 5h12v8H2zM6 5V3h4v2M2 8h12",
  overview: "M2 2h12v12H2zM2 6h12M7 6v8",
  search: "M10.5 10.5 14 14M12 7a5 5 0 1 1-10 0 5 5 0 0 1 10 0Z",
  improve: "M2 12l4-5 3 2 5-6m-4 0h4v4",
  chart: "M2 14h12M4 11V8m4 3V3m4 8V6",
  document: "M3 2h7l3 3v9H3zM10 2v4h3M6 9h4m-4 2.5h3",
  checklist: "M6 3H3v11h10V3h-3M6 2h4v3H6zM6 9l1 1 3-3",
  folder: "M2 4h5l2 2h5v7H2z",
  download: "M8 2v8m-3-3 3 3 3-3M2 10v4h12v-4",
  team: "M10 5a2 2 0 1 1-4 0 2 2 0 0 1 4 0ZM3 13a5 5 0 0 1 10 0",
  sun: "M11 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM8 1.5v1m0 11v1M1.5 8h1m11 0h1M3.4 3.4l.7.7m7.8 7.8.7.7m0-9.2-.7.7m-7.8 7.8-.7.7",
  moon: "M13.5 10A5.5 5.5 0 0 1 6 2.5a6 6 0 1 0 7.5 7.5Z",
  close: "m4 4 8 8m0-8-8 8",
  plus: "M8 3v10M3 8h10",
  check: "m3 8 3 3 7-7",
  heart: "M8 13.5 2.6 8.2a3.4 3.4 0 0 1 4.8-4.8l.6.6.6-.6a3.4 3.4 0 0 1 4.8 4.8Z",
  attention: "M8 2v7m0 4v0",
  grid: "M2 2h5v5H2zM9 2h5v5H9zM2 9h5v5H2zM9 9h5v5H9z",
  list: "M2 4h.01M5 4h9M2 8h.01M5 8h9M2 12h.01M5 12h9",
  pending: "M14 8a6 6 0 1 1-12 0 6 6 0 0 1 12 0ZM8 4v4l2 1",
  key: "M7.5 8.5a3 3 0 1 1-4-4 3 3 0 0 1 4 4Zm0 0L13 14m-2-2 1.5-1.5M9.5 10.5 11 9",
  more: "M3.5 8h0m4.5 0h0m4.5 0h0",
  "chevron-updown": "m5 6 3-3 3 3m-6 4 3 3 3-3",
  "chevron-down": "m4 6 4 4 4-4",
  menu: "M2 4h12M2 8h12M2 12h12",
  share: "M8 10V2M5 5l3-3 3 3M3 8v5.5h10V8",
} as const;

export type UiGlyphName = keyof typeof paths;

/** Draw a decorative glyph. The surrounding link, control or status supplies its meaning. */
export function UiGlyph({ name }: { name: UiGlyphName }) {
  return (
    <svg className="icon" data-glyph={name} width={16} height={16} viewBox="0 0 16 16" aria-hidden="true">
      <path d={paths[name]} />
    </svg>
  );
}
