/** The module checklist shared by persona creation and the project profile's research settings. */
import type { ResearchSection } from "@/general/frontend/backend_api/types";
import { ChoiceList } from "@/general/frontend/ui/forms/ChoiceList";
import { RESEARCH_SECTIONS } from "./format";

const MODULES = RESEARCH_SECTIONS.map((section) => ({
  value: section.id,
  label: section.title,
  description: section.meaning,
  locked: section.id === "role" ? "Always researched" : undefined,
}));

interface Props {
  label: string;
  description: string;
  sections: ResearchSection[];
  onChange: (sections: ResearchSection[]) => void;
  isDisabled?: boolean;
}

/** Show every available module and keep the role enabled even while editing. */
export function ResearchModules({ label, description, sections, onChange, isDisabled }: Props) {
  return (
    <ChoiceList
      label={label}
      description={description}
      rows={MODULES}
      value={sections}
      onChange={(chosen) => onChange(chosen as ResearchSection[])}
      isDisabled={isDisabled}
      errorMessage={sections.length < 2 ? "Choose at least one section besides the role." : undefined}
    />
  );
}
