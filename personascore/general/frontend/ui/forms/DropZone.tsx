/** The kit's FileDrop: where files are uploaded, by drag and drop, paste or a file chooser. */
import type { ReactNode } from "react";
import { DropZone as AriaDropZone, FileTrigger, type DropItem } from "react-aria-components";
import { Button } from "@/general/frontend/ui/controls/Button";
import "./DropZone.css";

/** Reads the files out of a drop; folders and text drags are left out. */
function droppedFiles(items: DropItem[]): Promise<File[]> {
  // Read together; Promise.all keeps drop order. Directory items (kind "directory") and text drags are skipped.
  return Promise.all(items.flatMap((item) => (item.kind === "file" ? [item.getFile()] : [])));
}

export interface FileDropProps {
  /** Called with the files dropped or chosen. */
  onFiles: (files: File[]) => void;
  /** File types the chooser offers, such as `.pdf`. Drops are not filtered. */
  accept?: string[];
  isDisabled?: boolean;
  allowsMultiple?: boolean;
  /** The label of the button that opens the file chooser. */
  chooseLabel: string;
  /** Names the drop target for screen readers. */
  "aria-label": string;
  children: ReactNode;
}

/**
 * A drop target with a "choose files" button. Both mouse and keyboard users can add files; the
 * zone itself takes focus and accepts a paste.
 */
export function FileDrop({
  onFiles,
  accept,
  isDisabled,
  allowsMultiple = true,
  chooseLabel,
  children,
  ...rest
}: FileDropProps) {
  return (
    <AriaDropZone
      className="dropzone"
      aria-label={rest["aria-label"]}
      isDisabled={isDisabled}
      onDrop={(e) => {
        void droppedFiles(e.items).then((files) => {
          // A drop of only folders or text yields nothing; don't call onFiles with an empty list.
          if (files.length) onFiles(files);
        });
      }}
    >
      <div>{children}</div>
      <FileTrigger
        allowsMultiple={allowsMultiple}
        acceptedFileTypes={accept}
        onSelect={(list) => {
          // `list` is a FileList (or null when the chooser is cancelled); copy it to a plain array.
          if (list?.length) onFiles([...list]);
        }}
      >
        <Button variant="sec" isDisabled={isDisabled}>
          {chooseLabel}
        </Button>
      </FileTrigger>
    </AriaDropZone>
  );
}
