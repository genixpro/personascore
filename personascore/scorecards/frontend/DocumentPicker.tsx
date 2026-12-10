import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, errorMessage } from "@/general/frontend/backend_api/client";
import { IconButton } from "@/general/frontend/ui/controls/IconButton";
import { FileDrop } from "@/general/frontend/ui/forms/DropZone";
import { Text } from "@/general/frontend/ui/layout/Text";
import { OpenEvidenceButton, useEvidencePdf } from "./evidencePdf";
import { uploadDocument } from "./documentTransfer";
import "./DocumentPicker.css";

interface Props {
  project: string;
  initial: string | null;
  reservation?: string | null;
  onReady: (id: string | null) => void;
}
const extensions = ".pdf,.docx,.pptx,.xlsx,.odt,.odp,.ods,.txt,.md,.png,.jpg,.jpeg";

/** A transfer stays separate from the chargeable scoring action. */
export function DocumentPicker({ project, initial, reservation, onReady }: Props) {
  const [id, setId] = useState(initial);
  const [name, setName] = useState("");
  const [size, setSize] = useState(0);
  const [percent, setPercent] = useState(0);
  const [error, setError] = useState("");
  const controller = useRef<AbortController | null>(null);
  // Cancelling the component also releases its in-flight upload.
  useEffect(() => () => controller.current?.abort(), []);
  const status = useQuery({
    queryKey: ["project", project, "document", id],
    enabled: Boolean(id),
    queryFn: () => api.documentStatus(project, id!),
    refetchInterval: (q) => (q.state.data?.state === "preparing" ? 1500 : false),
  });
  // Pricing starts only after the scanner and renderer have both released the document.
  const ready = status.data?.state === "ready" ? id : null;
  useEffect(() => {
    onReady(ready);
  }, [ready, onReady]);
  const pdf = useEvidencePdf(project, status.data?.evidence_id ?? null);
  const [cover, setCover] = useState("");
  useEffect(() => {
    if (!ready) return;
    let active = true;
    // Scope the blob URL to this selection so replacement releases the old cover.
    let objectUrl = "";
    void api
      .documentCover(project, ready)
      .then((blob) => {
        if (active) {
          objectUrl = URL.createObjectURL(blob);
          setCover(objectUrl);
        }
      })
      .catch(() => {});
    // A late response from the previous selection must never replace the current preview.
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [project, ready]);

  // Removing a draft also invalidates the scoring quote bound to its version.
  function reset() {
    controller.current?.abort();
    onReady(null);
    setId(null);
    setName("");
    setPercent(0);
    setError("");
    setCover("");
  }
  // Replacing a file clears the previous preview immediately.
  async function select(file?: File) {
    if (!file) return;
    reset();
    setName(file.name);
    setSize(file.size);
    // Each choice owns its transfer, including any late progress or error response.
    const current = new AbortController();
    controller.current = current;
    try {
      const result = await uploadDocument(project, file, current.signal, setPercent, reservation);
      if (!current.signal.aborted) setId(result.document_id);
      // An aborted upload belongs to a selection that has already been replaced.
    } catch (reason) {
      if (!current.signal.aborted) setError(errorMessage(reason));
    }
  }

  const problem = error || status.data?.detail || (status.error && errorMessage(status.error));
  return (
    <div className="document-picker">
      <FileDrop
        aria-label="Choose a document"
        chooseLabel={name || id ? "Replace file" : "Choose file"}
        allowsMultiple={false}
        accept={extensions.split(",")}
        onFiles={(files) => {
          if (files.length === 1) void select(files[0]);
          else {
            reset();
            setError("Choose one document per evaluation.");
          }
        }}
      >
        {ready && cover && <img src={cover} alt="" />}
        <strong>{status.data?.filename || name || "Drop your document here"}</strong>
        <span>
          {name && size
            ? `Original file · ${Math.ceil(size / 1024)} KiB`
            : id
              ? "Original file"
              : "PDF, Office, OpenDocument, text, Markdown, PNG or JPEG · 20 MiB · 12 pages"}
        </span>
      </FileDrop>
      {(name || id || problem) && (
        <div className="form-actions">
          {problem ? (
            <Text role="alert">{problem}</Text>
          ) : (
            <Text role="status">
              {ready
                ? `${status.data?.page_count} ${status.data?.page_count === 1 ? "page" : "pages"} ready`
                : status.data?.state === "waiting"
                  ? "Waiting for your file"
                  : id || percent === 100
                    ? "Preparing pages…"
                    : `Uploading · ${percent}%`}
            </Text>
          )}
          {ready && <OpenEvidenceButton label="Preview scored PDF" pdf={pdf} page={1} />}
          <IconButton glyph="close" label={ready || problem ? "Remove" : "Cancel"} onPress={reset} />
        </div>
      )}
    </div>
  );
}
