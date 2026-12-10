/**
 * The kit's form fields: Form, TextField, TextArea, SearchField, Select and Checkbox. Each wraps React Aria's field, which
 * links the label, description and error to the input for screen readers.
 */
import { useId, type ReactNode } from "react";
import {
  Button as AriaButton,
  CheckboxButton,
  CheckboxField,
  FieldError,
  Form as AriaForm,
  Input,
  Label,
  ListBox,
  ListBoxItem,
  Popover,
  SearchField as AriaSearchField,
  Select as AriaSelect,
  SelectValue,
  Text,
  TextArea as AriaTextArea,
  TextField as AriaTextField,
  type CheckboxFieldProps,
  type FormProps,
  type Key,
  type SearchFieldProps as AriaSearchFieldProps,
  type TextFieldProps as AriaTextFieldProps,
} from "react-aria-components";
import { cx, withClass } from "@/general/frontend/ui/classes";
import "./fields.css";

/** A form. Validation errors show beside each field once the person tries to submit. */
export function Form({ className, ...props }: FormProps) {
  return <AriaForm {...props} className={cx("form", className)} />;
}

interface FieldTextProps {
  label: ReactNode;
  /** Keep the label for screen readers only, when the context already names the field. */
  labelHidden?: boolean;
  description?: ReactNode;
}

/** The field's label; visually hidden (still read aloud) when `labelHidden`. */
function FieldLabel({ label, labelHidden }: FieldTextProps) {
  return <Label className={labelHidden ? "visually-hidden" : "field-label"}>{label}</Label>;
}

/** Help text under the field. slot="description" makes React Aria point the input's aria-describedby at it. */
function FieldDescription({ description }: { description?: ReactNode }) {
  return description ? (
    <Text slot="description" className="field-desc">
      {description}
    </Text>
  ) : null;
}

export interface TextFieldProps extends Omit<AriaTextFieldProps, "children">, FieldTextProps {
  placeholder?: string;
}

/** A labelled single-line text input; `isRequired` and other validation show their message under the field. */
export function TextField({ label, labelHidden, description, placeholder, className, ...props }: TextFieldProps) {
  return (
    <AriaTextField {...props} className={withClass("field", className)}>
      <FieldLabel label={label} labelHidden={labelHidden} />
      <Input placeholder={placeholder} />
      <FieldDescription description={description} />
      {/* Renders only while the field is invalid, so it takes no space otherwise. */}
      <FieldError className="field-error" />
    </AriaTextField>
  );
}

export interface TextAreaProps extends TextFieldProps {
  /** How many lines tall the box starts (3 by default); it scrolls once the text is longer. */
  rows?: number;
}

/**
 * A labelled multi-line text input, for a few sentences such as a brief. Enter starts a new line rather than
 * submitting the form. Validation shows its message under the field, as on TextField.
 */
export function TextArea({
  label,
  labelHidden,
  description,
  placeholder,
  rows = 3,
  className,
  ...props
}: TextAreaProps) {
  return (
    <AriaTextField {...props} className={withClass("field", className)}>
      <FieldLabel label={label} labelHidden={labelHidden} />
      <AriaTextArea placeholder={placeholder} rows={rows} />
      <FieldDescription description={description} />
      <FieldError className="field-error" />
    </AriaTextField>
  );
}

export interface SearchFieldProps extends Omit<AriaSearchFieldProps, "children">, FieldTextProps {
  placeholder?: string;
}

/** A search box. Escape clears it; the clear button appears once there is text. */
export function SearchField({ label, labelHidden, description, placeholder, className, ...props }: SearchFieldProps) {
  return (
    <AriaSearchField {...props} className={withClass("field field-search", className)}>
      <FieldLabel label={label} labelHidden={labelHidden} />
      <div className="field-box">
        <Input placeholder={placeholder} />
        <AriaButton className="field-clear" aria-label="Clear search">
          ×
        </AriaButton>
      </div>
      <FieldDescription description={description} />
    </AriaSearchField>
  );
}

/** One choice in a Select. */
export interface Option {
  id: Key;
  label: string;
}

export interface SelectProps extends FieldTextProps {
  options: Option[];
  value: Key | null;
  onChange: (value: Key) => void;
  placeholder?: string;
  className?: string;
  isDisabled?: boolean;
}

/** Choose one option from a list that opens below the field. Type a letter to jump to an option. */
export function Select({
  label,
  labelHidden,
  description,
  options,
  value,
  onChange,
  placeholder,
  className,
  isDisabled,
}: SelectProps) {
  return (
    <AriaSelect
      className={cx("field field-select", className)}
      value={value}
      // React Aria may report null (no selection); this Select's onChange takes a Key, so null is not passed on.
      onChange={(key) => {
        if (key !== null) onChange(key);
      }}
      placeholder={placeholder}
      isDisabled={isDisabled}
    >
      <FieldLabel label={label} labelHidden={labelHidden} />
      <AriaButton className="field-box select-button">
        <SelectValue className="select-value" />
        <span className="select-chevron" aria-hidden="true" />
      </AriaButton>
      <FieldDescription description={description} />
      <Popover className="popover select-popover" offset={4}>
        <ListBox className="select-list" items={options}>
          {(o) => (
            <ListBoxItem id={o.id} className="select-option" textValue={o.label}>
              {o.label}
            </ListBoxItem>
          )}
        </ListBox>
      </Popover>
    </AriaSelect>
  );
}

export interface CheckboxProps extends Omit<CheckboxFieldProps, "children" | "className"> {
  children: ReactNode;
  /**
   * A line under the label, inside the clickable area. The checkbox is still named by `children` alone and described
   * by this line, so a screen reader reads the short name first and the line after it.
   */
  description?: ReactNode;
  /**
   * Content drawn between the box and the label, inside the clickable area: a chip or a small picture that helps the
   * eye find the row. It is left out of the name, which stays `children`, so it must not repeat or replace the label,
   * and it must hold nothing interactive (it sits inside the label element).
   */
  leading?: ReactNode;
  className?: string;
}

/**
 * A checkbox with its label. The box is drawn so it follows the theme.
 *
 * Built from react-aria's CheckboxField (state, validation; a div laid out with `display: contents` so it adds no
 * box) and CheckboxButton (the clickable label, which carries the hover, selected and focus states the CSS styles),
 * which replace its deprecated single Checkbox.
 */
export function Checkbox({ children, description, leading, className, ...props }: CheckboxProps) {
  const labelId = useId();
  const descId = useId();
  // Without a description or leading content the label element names the input on its own, as before. With either,
  // the label wraps more than the name, so the name is pointed at the label text alone and the line becomes the
  // description; any describedby the caller passes (a locked row's reason) is kept after it.
  const structured = Boolean(description) || Boolean(leading);
  const describedBy = [description ? descId : "", props["aria-describedby"] ?? ""].filter(Boolean).join(" ");
  const naming = structured
    ? { "aria-labelledby": props["aria-labelledby"] ?? labelId, "aria-describedby": describedBy || undefined }
    : {};
  return (
    <CheckboxField {...props} {...naming} className="check-field">
      <CheckboxButton className={withClass(structured ? "check check-described" : "check", className)}>
        <span className="check-box" aria-hidden="true">
          <svg viewBox="0 0 16 16">
            <path d="M3.5 8.5 6.5 11.5 12.5 4.5" />
          </svg>
        </span>
        {leading && <span className="check-leading">{leading}</span>}
        {structured ? (
          <span className="check-text">
            <span id={labelId} className="check-label">
              {children}
            </span>
            {description && (
              <span id={descId} className="check-desc">
                {description}
              </span>
            )}
          </span>
        ) : (
          children
        )}
      </CheckboxButton>
    </CheckboxField>
  );
}
