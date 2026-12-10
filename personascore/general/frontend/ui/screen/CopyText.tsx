import { useState } from "react";
import { Button } from "@/general/frontend/ui/controls/Button";
import "./CopyText.css";

/**
 * Copies text made from what is on screen, with its sources, for pasting into an email or a document. Says
 * whether it worked, since a blocked clipboard is common.
 */
export function CopyText({ text, label = "Copy with sources" }: { text: () => string; label?: string }) {
  const [copied, setCopied] = useState<"" | "ok" | "failed">("");
  const copy = async () => {
    // `text` is a function so the text is built only when the button is pressed, from what is on screen then.
    // writeText rejects when the page lacks clipboard permission or focus, or outside a secure context.
    try {
      await navigator.clipboard.writeText(text());
      setCopied("ok");
    } catch {
      setCopied("failed");
    }
    window.setTimeout(() => setCopied(""), 4000); // long enough to read, then the line clears
  };
  return (
    <div className="copy-text-action">
      <Button onPress={() => void copy()}>{label}</Button>
      {/* Always rendered (with a space when idle) so the live region exists before its text changes, which is
          what makes screen readers announce the change; it also keeps the layout from jumping. */}
      <p className="fine" role="status">
        {copied === "ok" ? "Copied." : copied === "failed" ? "Could not copy. Select the text instead." : " "}
      </p>
    </div>
  );
}
