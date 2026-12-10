/** The sidebar's contents, shown by Shell as a fixed column on wide screens and in a drawer on narrow ones. */
import { BrandMark } from "@/general/frontend/ui/display/BrandMark";
import type { ReactNode } from "react";
import { useSession } from "@/general/frontend/auth/AuthProvider";
import { PRODUCT_NAME } from "@/general/frontend/product";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Menu, MenuItem } from "@/general/frontend/ui/overlays/Menu";
import type { Theme } from "./theme";
import "@/general/frontend/ui/display/Chips.css";

interface SideNavProps {
  theme: Theme;
  onToggleTheme: () => void;
  /** Given when the sidebar is shown in the drawer: adds a close button beside the product's name. */
  onClose?: () => void;
  /** The app's navigation links (see `Shell`'s `nav`). */
  children?: ReactNode;
}

/**
 * The sidebar's contents: the product's name (a link home), the app's navigation, and at the foot the signed-in
 * user with a menu holding the theme switch and the sign-out control.
 */
export function SideNav({ theme, onToggleTheme, onClose, children }: SideNavProps) {
  const session = useSession();
  const themeAction = theme === "dark" ? "Switch to light theme" : "Switch to dark theme";

  return (
    <div className="side-nav-body">
      {/* The product's name and the app-wide links sit together as one header block. */}
      <div className="side-head">
        <div className="side-brand-row">
          <Link href="/" className="brand side-brand" aria-label={`${PRODUCT_NAME}, home`}>
            <BrandMark height={32} />
            {PRODUCT_NAME}
          </Link>
          {onClose && (
            <Button size="sm" icon aria-label="Close menu" onPress={onClose}>
              <UiGlyph name="close" />
            </Button>
          )}
        </div>
        {children && (
          <nav className="side-nav" aria-label="Main">
            {children}
          </nav>
        )}
      </div>

      {/* One account row: who is signed in, and a menu with the theme switch and sign-out, so the foot reads as one
          block rather than three unrelated controls. */}
      <div className="side-foot">
        <span className="side-avatar" aria-hidden="true">
          {initial(session.email)}
        </span>
        <span className="user-email" title={session.email}>
          {session.email}
        </span>
        {!session.signOut && (
          // Dev mode (`auth_dev_user`): there is no session to end. The title is for mouse users; the hidden text
          // says the same to screen readers, which do not reliably read `title`.
          <span className="tag" title="The server is running with a fixed local user. No sign-in is needed.">
            Local
            <span className="visually-hidden">: the server runs with a fixed local user, so no sign-in is needed</span>
          </span>
        )}
        <Menu
          label="Account menu"
          placement="top end"
          triggerClassName="side-foot-menu"
          trigger={<UiGlyph name="more" />}
        >
          <MenuItem id="theme" textValue={themeAction} onAction={onToggleTheme}>
            <UiGlyph name={theme === "dark" ? "sun" : "moon"} />
            {themeAction}
          </MenuItem>
          <MenuItem id="cli-sessions" href="/account/terminals">
            Connected terminals
          </MenuItem>
          {session.openEmailVerification && (
            <MenuItem id="verify-email" onAction={session.openEmailVerification}>
              Verify email
            </MenuItem>
          )}
          {session.addPassword && (
            <MenuItem id="add-password" onAction={session.addPassword}>
              Add password
            </MenuItem>
          )}
          {session.signOut && (
            <MenuItem id="sign-out" onAction={() => void session.signOut?.()}>
              Sign out
            </MenuItem>
          )}
        </Menu>
      </div>
    </div>
  );
}

/** The account's monogram: the first letter or digit of the email, upper-cased; "?" when there is none. */
function initial(email: string): string {
  const match = /[\p{L}\p{N}]/u.exec(email);
  return match ? match[0].toUpperCase() : "?";
}
