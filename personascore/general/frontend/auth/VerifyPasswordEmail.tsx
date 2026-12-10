/** Confirm mailbox ownership for password sign-in or from a signed-in account menu. */
import { useState } from "react";
import type { User } from "firebase/auth";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Drawer } from "@/general/frontend/ui/overlays/Drawer";
import { useTheme } from "@/general/frontend/ui/layout/theme";
import { emailActionSettings } from "./password";
import "./SignInPage.css";

/** Let the user recheck a link opened in another tab or device, or request a fresh link. */
export function VerifyPasswordEmail({
  user,
  onVerified,
  signOut,
  onClose,
}: {
  user: User;
  onVerified: () => void;
  signOut: () => Promise<void>;
  /** Opens verification over an existing workspace instead of gating sign-in. */
  onClose?: () => void;
}) {
  useTheme();
  const [pending, setPending] = useState<"check" | "resend" | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  // Refresh is explicit because the link may have been used on another device.
  async function act(action: "check" | "resend") {
    setPending(action);
    setNotice("");
    setError("");
    try {
      const { reload, sendEmailVerification } = await import("firebase/auth");
      // Sending is independent of reloading, so a delayed email never prevents a retry.
      if (action === "resend") {
        await sendEmailVerification(user, emailActionSettings());
        setNotice("Verification email sent.");
      } else {
        await reload(user);
        if (!user.emailVerified) {
          setNotice("Your email is still unverified. Open the link in your inbox, then try again.");
          return;
        }
        // The API reads the claim from the token, so a reloaded User alone is insufficient.
        await user.getIdToken(true);
        onVerified();
      }
    } catch {
      setError(
        action === "resend"
          ? "Could not resend the verification email. Try again later."
          : "Could not check verification. Try again.",
      );
    } finally {
      setPending(null);
    }
  }
  // The same email actions also help social users verify before adding a password.
  const panel = (
    <Panel
      as="section"
      padding="lg"
      className={onClose ? undefined : "signin-form"}
      aria-labelledby="verify-email-title"
    >
      <h1 id="verify-email-title">Verify your email</h1>
      <p>
        {onClose
          ? `Send a verification link to ${user.email}, then return here.`
          : `Open the verification link sent to ${user.email}, then return here.`}
      </p>
      {notice && <p role="status">{notice}</p>}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="signin-providers">
        <Button
          variant="pri"
          isPending={pending === "check"}
          isDisabled={pending === "resend"}
          onPress={() => void act("check")}
        >
          I&apos;ve verified my email
        </Button>
        <Button
          variant="sec"
          isPending={pending === "resend"}
          isDisabled={pending === "check"}
          onPress={() => void act("resend")}
        >
          {onClose ? "Send verification email" : "Resend verification email"}
        </Button>
        <Button variant="sec" isDisabled={pending !== null} onPress={onClose ?? (() => void signOut())}>
          {onClose ? "Close" : "Sign out"}
        </Button>
      </div>
    </Panel>
  );
  if (onClose) {
    return (
      <Drawer
        isOpen
        aria-label="Verify your email"
        onOpenChange={(open) => {
          if (!open && !pending) onClose();
        }}
      >
        {panel}
      </Drawer>
    );
  }
  return <main className="signin">{panel}</main>;
}
