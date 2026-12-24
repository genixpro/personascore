/** A person in a list: their initial in a disc. The name beside it says who they are, so the disc is decoration. */
import { cx } from "@/general/frontend/ui/classes";
import { initial } from "./format";
import "./Avatar.css";

export interface AvatarProps {
  /** The name or email whose first letter is drawn. */
  name: string;
  /** Someone who has not joined yet: a dashed outline without the fill. */
  pending?: boolean;
}

/** The disc that leads a person's row. */
export function Avatar({ name, pending }: AvatarProps) {
  return (
    <span className={cx("avatar", pending && "avatar-pending")} aria-hidden="true">
      {initial(name)}
    </span>
  );
}
