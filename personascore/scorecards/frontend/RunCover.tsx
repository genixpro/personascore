import { useEffect, useRef, useState } from "react";
import { api } from "@/general/frontend/backend_api/client";
import "./RunCover.css";

/** Load private evidence only as its history row approaches the viewport. */
export function RunCover({ project, run }: { project: string; run: string }) {
  const frame = useRef<HTMLSpanElement>(null);
  const [src, setSrc] = useState<string>();
  useEffect(() => {
    let active = true;
    let url: string | undefined;
    // Object URLs stay local to this row and are released when it leaves History.
    const load = async () => {
      try {
        const blob = await api.runCover(project, run);
        if (active) {
          url = URL.createObjectURL(blob);
          setSrc(url);
        }
      } catch {
        // A preview failure should leave the evidence row and its navigation available.
      }
    };
    const observer =
      typeof IntersectionObserver === "undefined"
        ? undefined
        : new IntersectionObserver(
            (entries) => {
              if (entries.some((entry) => entry.isIntersecting)) {
                observer?.disconnect();
                void load();
              }
            },
            { rootMargin: "160px" },
          );
    // Test environments and older browsers can load immediately.
    if (observer && frame.current) observer.observe(frame.current);
    else void load();
    return () => {
      active = false;
      observer?.disconnect();
      if (url) URL.revokeObjectURL(url);
    };
  }, [project, run]);
  return (
    <span ref={frame} className="run-cover" aria-hidden="true">
      {src && <img src={src} alt="" />}
    </span>
  );
}
