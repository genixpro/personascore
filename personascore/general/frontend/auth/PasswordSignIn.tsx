/** Email sign-in, registration and recovery. Passwords go directly to Firebase through its SDK. */
import { useRef, useState } from "react";
import type { Auth, User } from "firebase/auth";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Form, TextField } from "@/general/frontend/ui/forms/fields";
import { emailActionSettings, hasMinimumPasswordLength } from "./password";

type Mode = "sign-in" | "register" | "reset";
const ACTION: Record<Mode, string> = {
  "sign-in": "Sign in",
  register: "Create account",
  reset: "Send reset link",
};
const RESET_MESSAGE = "If this address can receive a password reset, you'll get an email with a link.";

/** Collect only the credentials the selected Firebase operation needs. */
export function PasswordSignIn({
  auth,
  disabled,
  onBusy,
  onSignedIn,
}: {
  /** The same Firebase instance used by the Google and Microsoft buttons. */
  auth: Auth;
  disabled: boolean;
  onBusy: (busy: boolean) => void;
  onSignedIn: (user: User) => Promise<void>;
}) {
  const [mode, setMode] = useState<Mode>("sign-in");
  const [open, setOpen] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  // Keep feedback local so switching modes clears the password and the previous result.
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [pending, setPending] = useState(false);
  const running = useRef(false);

  function select(next: Mode) {
    setMode(next);
    setError("");
    setNotice("");
    setPassword("");
  }

  // Serialize password actions and keep the OAuth buttons disabled until the operation finishes.
  async function submit() {
    if (running.current || disabled) return;
    running.current = true;
    setPending(true);
    onBusy(true);
    setError("");
    setNotice("");
    // Use Firebase for all password and email operations, including signup and resend.
    try {
      const sdk = await import("firebase/auth");
      const address = email.trim();
      if (mode === "reset") {
        // Recovery starts an email action, with no change to the current session.
        await sdk.sendPasswordResetEmail(auth, address, emailActionSettings());
        setNotice(RESET_MESSAGE);
      } else if (mode === "register") {
        if (!hasMinimumPasswordLength(password)) {
          setError("Choose a password with at least 15 characters.");
          return;
        }
        const { user } = await sdk.createUserWithEmailAndPassword(auth, address, password);
        // The verification screen can resend if delivery fails after the account is created.
        await sdk.sendEmailVerification(user, emailActionSettings());
      } else {
        // Only a completed sign-in can finish an outstanding OAuth link.
        const { user } = await sdk.signInWithEmailAndPassword(auth, address, password);
        await onSignedIn(user);
      }
    } catch (err) {
      // Match reset responses for unknown, disabled, and social-only accounts.
      const code = typeof err === "object" && err !== null && "code" in err ? err.code : null;
      if (mode === "reset" && code !== "auth/network-request-failed" && code !== "auth/operation-not-allowed") {
        setNotice(RESET_MESSAGE);
      } else if (code === "auth/too-many-requests") {
        setError("Too many attempts. Wait a while and try again.");
      } else if (code === "auth/network-request-failed" || code === "auth/operation-not-allowed") {
        setError("Email sign-in is unavailable right now. Try again later.");
        // Credential errors share one message to avoid revealing which email addresses exist.
      } else if (mode === "sign-in") {
        setError("Email or password is incorrect.");
      } else if (mode === "register") {
        setError("Could not create the account. If you've signed in here before, use your existing sign-in method.");
      } else {
        setError("Could not request a reset link. Try again.");
      }
    } finally {
      // Release the sign-in choices when Firebase returns, even when the form has already closed.
      setPending(false);
      onBusy(false);
      running.current = false;
    }
  }

  if (!open) {
    return (
      <Button className="signin-btn" variant="sec" isDisabled={disabled} onPress={() => setOpen(true)}>
        Sign in with email
      </Button>
    );
  }
  return (
    <Form
      className="signin-email"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      {/* Focus returns to the email field when the button for the previous mode disappears. */}
      <TextField
        key={mode}
        label="Email"
        name="email"
        type="email"
        autoComplete="username"
        autoFocus
        value={email}
        onChange={setEmail}
        isRequired
        isDisabled={pending || disabled}
      />
      {mode !== "reset" && (
        <TextField
          label="Password"
          name="password"
          type="password"
          autoComplete={mode === "sign-in" ? "current-password" : "new-password"}
          description={mode === "register" ? "Use at least 15 characters." : undefined}
          value={password}
          onChange={setPassword}
          isRequired
          isDisabled={pending || disabled}
        />
      )}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      <Button type="submit" variant="pri" isPending={pending} isDisabled={disabled}>
        {ACTION[mode]}
      </Button>
      <div className="form-actions">
        {mode === "sign-in" ? (
          <>
            <Button variant="sec" isDisabled={pending || disabled} onPress={() => select("register")}>
              Create account
            </Button>
            <Button variant="sec" isDisabled={pending || disabled} onPress={() => select("reset")}>
              Forgot password
            </Button>
          </>
        ) : (
          <Button variant="sec" isDisabled={pending || disabled} onPress={() => select("sign-in")}>
            Back to sign in
          </Button>
        )}
      </div>
    </Form>
  );
}
