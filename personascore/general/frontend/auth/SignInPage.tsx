/**
 * The page shown to someone not signed in: one heading, a button per sign-in provider and one line on who checks
 * the password.
 *
 * Minimal on purpose: a returning user came to do one thing, so the page carries no product pitch, and polish comes
 * from space, type and one soft fade-in rather than from more parts. The fade is switched off under
 * prefers-reduced-motion.
 */
import { BrandMark } from "@/general/frontend/ui/display/BrandMark";
import { useEffect, type ReactNode } from "react";
import { PRODUCT_NAME } from "@/general/frontend/product";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { useTheme } from "@/general/frontend/ui/layout/theme";
import "./SignInPage.css";

/** The identity providers a person can sign in with. Firebase runs each; the app never handles a password. */
export type SignInProvider = "google" | "microsoft";

/** Each provider's name as people know it, for the buttons, the waiting state and error messages. */
export const PROVIDER_NAME: Record<SignInProvider, string> = { google: "Google", microsoft: "Microsoft" };

/** Sign-in state is owned by AuthProvider; this page only shows it and reports which button was pressed. */
interface Props {
  /** The providers to offer, in order. */
  providers: readonly SignInProvider[];
  onSignIn: (provider: SignInProvider) => void;
  /** The provider whose sign-in window is open, or null. */
  busy: SignInProvider | null;
  error: string | null;
  emailBusy?: boolean;
  children?: ReactNode;
}

/** The sign-in page. Rendered outside the app's Shell, so it sets its own document title and theme. */
export function SignInPage({ providers, onSignIn, busy, error, emailBusy = false, children }: Props) {
  // The remembered theme is applied here too, because the Shell that otherwise applies it is not mounted yet.
  useTheme();
  useEffect(() => {
    document.title = `Sign in · ${PRODUCT_NAME}`;
  }, []);

  return (
    <main className="signin">
      <Panel as="section" featured padding="lg" className="signin-form" aria-labelledby="signin-title">
        <BrandMark height={48} />
        <h1 id="signin-title">Sign in to {PRODUCT_NAME}</h1>
        <div className="signin-providers">
          {providers.map((p) => (
            <Button
              key={p}
              // One provider is the page's single action, so it takes the primary style. Two are a choice between
              // equals, so both are secondary: a primary button would push people towards one provider.
              variant={providers.length === 1 ? "pri" : "sec"}
              className="signin-btn"
              onPress={() => onSignIn(p)}
              isPending={busy === p}
              // While one window is open the other button waits too, so two pop-ups cannot race.
              isDisabled={emailBusy || (busy !== null && busy !== p)}
            >
              <span className="signin-logo" aria-hidden="true">
                {p === "google" ? <GoogleMark /> : <MicrosoftMark />}
              </span>
              {busy === p ? `Waiting for ${PROVIDER_NAME[p]}…` : `Continue with ${PROVIDER_NAME[p]}`}
            </Button>
          ))}
          {children}
        </div>
        {error && (
          <p className="form-error" role="alert">
            {error}
          </p>
        )}
        {providers.length > 0 && (
          <p className="signin-secure">
            <LockGlyph />
            Sign-in is secured by Firebase.
          </p>
        )}
      </Panel>
    </main>
  );
}

/** A padlock in the brand's icon style: monoline 1.75px on a 16px grid, round caps and joins, currentColor. */
function LockGlyph() {
  return (
    <svg className="signin-lock" viewBox="0 0 16 16" width={14} height={14} aria-hidden="true">
      <rect x="3" y="7" width="10" height="7" rx="1" />
      <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" />
    </svg>
  );
}

/**
 * Google's "G" mark, in Google's own colours as its sign-in branding guidelines require; it is their mark, so it
 * keeps its colours rather than taking the brand palette.
 */
function GoogleMark() {
  return (
    <svg viewBox="0 0 48 48" width={16} height={16}>
      <path
        fill="#EA4335"
        d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"
      />
      <path
        fill="#4285F4"
        d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"
      />
      <path
        fill="#FBBC05"
        d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"
      />
      <path
        fill="#34A853"
        d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"
      />
    </svg>
  );
}

/**
 * Microsoft's four-square mark, in Microsoft's own colours as its sign-in branding guidelines require, beside the
 * words "Continue with Microsoft".
 */
function MicrosoftMark() {
  return (
    <svg viewBox="0 0 21 21" width={16} height={16}>
      <rect x="1" y="1" width="9" height="9" fill="#F25022" />
      <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
      <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
      <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
    </svg>
  );
}
